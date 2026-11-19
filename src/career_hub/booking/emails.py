"""The two emails sent for each booking.

- To the booker: a confirmation with how to reach the owner (the phone number,
  or the address to send a Google Meet or Teams invite to) and a calendar file.
  This is the only place the phone number and invite address are ever sent.
- To the owner: a notification with the booker's details.
"""

from datetime import timedelta

from flask import current_app
from sqlalchemy import select
from sqlalchemy.orm import Session

from career_hub.accounts.models import User
from career_hub.booking.formatting import METHOD_LABELS, in_london, length_label
from career_hub.booking.ics import calendar_event
from career_hub.booking.models import Booking, CallMethod
from career_hub.config import Settings
from career_hub.mail import Attachment, Email, Mailer

OWNER_NAME = "Walid Ibrahim"


def _when(booking: Booking) -> str:
    """ "Tuesday 24 November at 14:30 (London time)" """
    start = in_london(booking.starts_at)
    return f"{start:%A} {start.day} {start:%B} at {start:%H:%M} (London time)"


def _short_when(booking: Booking) -> str:
    """ "Tue 24 Nov, 14:30" for subject lines."""
    start = in_london(booking.starts_at)
    return f"{start:%a} {start.day} {start:%b}, {start:%H:%M}"


def _length(booking: Booking) -> timedelta:
    """How long the call is."""
    return booking.ends_at - booking.starts_at


def call_instructions(booking: Booking, settings: Settings) -> str:
    """How the booker reaches the owner, depending on the chosen method."""
    if booking.method is CallMethod.PHONE:
        return f"Please call me on {settings.owner_phone} at the time above."
    platform = METHOD_LABELS[booking.method]  # "Google Meet" or "Microsoft Teams"
    return (
        f"Please send a {platform} invite for this time to {settings.invite_email}, "
        "so the meeting is in your calendar and you're its organiser."
    )


def booker_confirmation(booking: Booking, settings: Settings, *, reply_to: str | None) -> Email:
    """The booker's confirmation, with a calendar file attached."""
    instructions = call_instructions(booking, settings)
    text = f"""Hello {booking.name},

Your call with {OWNER_NAME} is booked.

When:   {_when(booking)}
Length: {length_label(_length(booking))}
How:    {METHOD_LABELS[booking.method]}

{instructions}

The attached calendar file adds the call to your calendar.

Need to change or cancel? Reply to this email.

{OWNER_NAME}
"""
    ics = calendar_event(
        uid=f"booking-{booking.id}@career-hub",
        starts_at=booking.starts_at,
        ends_at=booking.ends_at,
        summary=f"Call with {OWNER_NAME} ({METHOD_LABELS[booking.method]})",
        description=instructions,
        created=booking.created_at,
    )
    return Email(
        to=booking.email or "",
        subject=f"Your call with {OWNER_NAME}: {_short_when(booking)} (London time)",
        text=text,
        reply_to=reply_to,
        attachments=(Attachment("call.ics", ics, ("text", "calendar")),),
    )


def owner_notification(booking: Booking, *, to: str) -> Email:
    """The owner's notice of a new booking. Replying goes straight to the booker."""
    # `or "-"`: show a dash for details the booker left out.
    text = f"""New call booked.

When:    {_when(booking)}
Length:  {length_label(_length(booking))}
How:     {METHOD_LABELS[booking.method]}

Name:    {booking.name}
Email:   {booking.email}
Company: {booking.company}
Role:    {booking.hiring_role or "-"}

Message:
{booking.message or "-"}

These details are removed 30 minutes after the call ends. Save anything you
want to keep before then.
"""
    return Email(
        to=to,
        subject=f"New call booked: {booking.name} ({booking.company}), {_short_when(booking)}",
        text=text,
        reply_to=booking.email,
    )


def owner_email(session: Session) -> str | None:
    """The owner account's email address, or None if no owner exists yet."""
    return session.scalar(select(User.email).limit(1))


def send_booking_emails(
    session: Session, mailer: Mailer, booking: Booking, settings: Settings
) -> bool:
    """Send the confirmation and the owner's notification. True if both went out.

    The booking is already saved, so a mail failure must not undo it: errors
    are logged and reported as False instead of raised.
    """
    owner = owner_email(session)
    emails = [booker_confirmation(booking, settings, reply_to=owner)]
    if owner:
        emails.append(owner_notification(booking, to=owner))
    all_sent = True
    for email in emails:
        try:
            mailer.send(email)
        # Catch any error (connection refused, timeout, rejected address …):
        # log it and carry on, so one failure doesn't stop the other email.
        except Exception:
            current_app.logger.exception("Could not send booking email: %s", email.subject)
            all_sent = False
    return all_sent
