"""The emails sent when a call is booked, moved or cancelled.

- To the booker: what happened, the call's details, how to reach the owner
  (the phone number, or the address to send a Google Meet or Teams invite to),
  a calendar file, and the link to reschedule or cancel. These emails are the
  only place the phone number and invite address are ever sent.
- To the owner: what happened, with the booker's details.
"""

from datetime import datetime, timedelta
from enum import StrEnum

from flask import current_app, url_for
from sqlalchemy import select
from sqlalchemy.orm import Session

from career_hub.accounts.models import User
from career_hub.booking.formatting import METHOD_LABELS, in_london, length_label
from career_hub.booking.ics import calendar_event
from career_hub.booking.links import manage_token
from career_hub.booking.models import Booking, CallMethod, CancelledBy
from career_hub.booking.rules import RESCHEDULE_CUTOFF
from career_hub.config import Settings
from career_hub.mail import Attachment, Email, Mailer
from career_hub.pages import absolute_url

OWNER_NAME = "Walid Ibrahim"


class Change(StrEnum):
    """What happened to a booking, which decides each email's wording."""

    BOOKED = "booked"
    MOVED = "moved"
    CANCELLED = "cancelled"


def _when(moment: datetime) -> str:
    """ "Tuesday 24 November at 14:30 (London time)" """
    start = in_london(moment)
    return f"{start:%A} {start.day} {start:%B} at {start:%H:%M} (London time)"


def _short_when(moment: datetime) -> str:
    """ "Tue 24 Nov, 14:30" for subject lines."""
    start = in_london(moment)
    return f"{start:%a} {start.day} {start:%b}, {start:%H:%M}"


def _length(booking: Booking) -> timedelta:
    """How long the call is."""
    return booking.ends_at - booking.starts_at


def manage_url(booking: Booking) -> str:
    """The full address of the booking's manage page, for emails."""
    return absolute_url(url_for("manage.page", token=manage_token(booking.id)))


def call_instructions(booking: Booking, settings: Settings) -> str:
    """How the booker reaches the owner, depending on the chosen method."""
    if booking.method is CallMethod.PHONE:
        return f"Please call me on {settings.owner_phone} at the time above."
    platform = METHOD_LABELS[booking.method]  # "Google Meet" or "Microsoft Teams"
    return (
        f"Please send a {platform} invite for this time to {settings.invite_email}, "
        "so the meeting is in your calendar and you're its organiser."
    )


def _calendar_file(booking: Booking, instructions: str, *, cancelled: bool = False) -> Attachment:
    """The .ics attachment. The same UID every time, so calendars update one entry."""
    content = calendar_event(
        uid=f"booking-{booking.id}@career-hub",
        starts_at=booking.starts_at,
        ends_at=booking.ends_at,
        summary=f"Call with {OWNER_NAME} ({METHOD_LABELS[booking.method]})",
        description=instructions,
        created=booking.created_at,
        # A cancellation must outrank the last update, so add one more.
        sequence=booking.reschedule_count + (1 if cancelled else 0),
        cancelled=cancelled,
    )
    return Attachment("call.ics", content, ("text", "calendar"))


def booker_email(
    booking: Booking,
    settings: Settings,
    change: Change,
    *,
    reply_to: str | None,
    link: str,
    previous_start: datetime | None = None,
) -> Email:
    """The booker's email for a booking, a move or a cancellation."""
    details = f"""When:   {_when(booking.starts_at)}
Length: {length_label(_length(booking))}
How:    {METHOD_LABELS[booking.method]}"""
    cutoff = int(RESCHEDULE_CUTOFF.total_seconds()) // 60

    if change is Change.CANCELLED:
        subject = f"Your call with {OWNER_NAME} is cancelled: {_short_when(booking.starts_at)}"
        if booking.cancelled_by is CancelledBy.OWNER:
            opening = "I'm sorry, but I've had to cancel our call."
            # The owner's reason, if they gave one, on its own lines.
            if booking.cancel_reason:
                opening += f"\n\nReason: {booking.cancel_reason}"
        else:
            opening = f"Your call with {OWNER_NAME} is cancelled."
        body = f"""{opening}

{details}

The attached calendar file removes it from your calendar. You're welcome to
book another time on the site whenever it suits you."""
        attachment = _calendar_file(booking, "Cancelled", cancelled=True)
    else:
        instructions = call_instructions(booking, settings)
        if change is Change.MOVED and previous_start:
            subject = f"Your call with {OWNER_NAME} has moved: {_short_when(booking.starts_at)}"
            opening = f"Your call with {OWNER_NAME} has moved from {_when(previous_start)}."
        else:
            subject = f"Your call with {OWNER_NAME}: {_short_when(booking.starts_at)} (London time)"
            opening = f"Your call with {OWNER_NAME} is booked."
        body = f"""{opening}

{details}

{instructions}

The attached calendar file adds the call to your calendar (or updates it).

Need to change it? Reschedule (up to {cutoff} minutes before the call) or
cancel here:
{link}"""
        attachment = _calendar_file(booking, instructions)

    return Email(
        to=booking.email or "",
        subject=subject,
        text=f"Hello {booking.name},\n\n{body}\n\n{OWNER_NAME}\n",
        reply_to=reply_to,
        attachments=(attachment,),
    )


def owner_email(
    booking: Booking, change: Change, *, to: str, previous_start: datetime | None = None
) -> Email:
    """The owner's notice of a booking, a move or a cancellation."""
    if change is Change.CANCELLED:
        # Who cancelled is shown as a role, never a name (docs/booking.md).
        if booking.cancelled_by is CancelledBy.OWNER:
            who = "you"
        else:
            who = "the recruiter or hiring manager"
        headline, subject_start = f"Call cancelled by {who}.", "Call cancelled"
        if booking.cancel_reason:
            headline += f"\nReason: {booking.cancel_reason}"
    elif change is Change.MOVED and previous_start:
        headline = f"Call moved from {_when(previous_start)}."
        subject_start = "Call moved"
    else:
        headline, subject_start = "New call booked.", "New call booked"

    # `or "-"`: show a dash for details the booker left out.
    text = f"""{headline}

When:    {_when(booking.starts_at)}
Length:  {length_label(_length(booking))}
How:     {METHOD_LABELS[booking.method]}

Name:    {booking.name}
Email:   {booking.email}
Company: {booking.company}
Role:    {booking.hiring_role or "-"}

Message:
{booking.message or "-"}

These details are removed 30 minutes after the call ends (or straight away
when it's cancelled). Save anything you want to keep before then.
"""
    return Email(
        to=to,
        subject=f"{subject_start}: {booking.name} ({booking.company}), "
        f"{_short_when(booking.starts_at)}",
        text=text,
        reply_to=booking.email,
    )


def owner_address(session: Session) -> str | None:
    """The owner account's email address, or None if no owner exists yet."""
    return session.scalar(select(User.email).limit(1))


def send_booking_emails(
    session: Session,
    mailer: Mailer,
    booking: Booking,
    settings: Settings,
    change: Change = Change.BOOKED,
    *,
    previous_start: datetime | None = None,
) -> bool:
    """Email the booker and the owner about a change. True if every email went out.

    The change is already saved, so a mail failure must not undo it: errors
    are logged and reported as False instead of raised.
    """
    owner = owner_address(session)
    emails = [
        booker_email(
            booking,
            settings,
            change,
            reply_to=owner,
            link=manage_url(booking),
            previous_start=previous_start,
        )
    ]
    if owner:
        emails.append(owner_email(booking, change, to=owner, previous_start=previous_start))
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
