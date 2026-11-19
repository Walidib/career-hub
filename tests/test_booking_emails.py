"""Booking emails: the calendar file, both messages, sending, and the booking flow."""

from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from career_hub.accounts.models import User
from career_hub.booking import public_views
from career_hub.booking.emails import (
    Change,
    booker_email,
    call_instructions,
    owner_email,
    send_booking_emails,
)
from career_hub.booking.ics import calendar_event
from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy
from career_hub.config import Settings
from career_hub.mail import Attachment, Email, MemoryMailer, SmtpMailer, to_message
from tests.conftest import csrf_token

START = datetime(2031, 7, 1, 13, 30, tzinfo=UTC)  # 14:30 London (BST)
LINK = "https://walid.example/book/manage/token"
NOW = datetime(2031, 6, 28, 9, tzinfo=UTC)


def make_booking(method: CallMethod = CallMethod.PHONE, **fields: str | None) -> Booking:
    """An unsaved booking with an id and creation time, as after it's been saved."""
    booking = Booking(
        id=42,
        method=method,
        status=BookingStatus.CONFIRMED,
        reschedule_count=0,  # the database default only applies when a row is saved
        name="Ada Example",
        email="ada@example.com",
        company="Example Ltd",
        hiring_role="Backend engineer",
        message="Looking forward to it.",
        created_at=NOW,
    )
    booking.set_time(START, START + timedelta(minutes=45))
    for name, value in fields.items():
        setattr(booking, name, value)
    return booking


# --- the calendar file ------------------------------------------------------------------


def _ics(**overrides: str) -> str:
    """A calendar file as text, with optional summary/description."""
    return calendar_event(
        uid="booking-42@career-hub",
        starts_at=START,
        ends_at=START + timedelta(minutes=45),
        summary=overrides.get("summary", "Call with Walid Ibrahim"),
        description=overrides.get("description", "Please call me."),
        created=NOW,
    ).decode()


def test_calendar_file_has_the_event_in_utc() -> None:
    """Times are written in UTC (the Z suffix), so every calendar app agrees."""
    text = _ics()

    assert text.startswith("BEGIN:VCALENDAR\r\n")
    assert "METHOD:PUBLISH\r\n" in text
    assert "DTSTART:20310701T133000Z\r\n" in text
    assert "DTEND:20310701T141500Z\r\n" in text
    assert "UID:booking-42@career-hub\r\n" in text
    assert text.endswith("END:VCALENDAR\r\n")


def test_calendar_text_is_escaped() -> None:
    """Commas, semicolons, backslashes and newlines are escaped in text values."""
    text = _ics(description="a, b; c \\ d\nnext line")

    assert "DESCRIPTION:a\\, b\\; c \\\\ d\\nnext line" in text


def test_long_lines_are_folded_at_75_bytes() -> None:
    """Long lines continue on the next line, which starts with a space."""
    text = _ics(description="é" * 100)  # é is 2 bytes in UTF-8

    lines = text.split("\r\n")
    assert all(len(line.encode()) <= 75 for line in lines)
    assert any(line.startswith(" ") for line in lines)
    # Unfolding (removing CRLF + space) gives back the original value.
    assert "DESCRIPTION:" + "é" * 100 in text.replace("\r\n ", "")


# --- the two emails ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "expected"),
    [
        (CallMethod.PHONE, "Please call me on +44 7700 900123"),
        (CallMethod.GOOGLE_MEET, "send a Google Meet invite for this time to invites@example.com"),
        (CallMethod.TEAMS, "send a Microsoft Teams invite for this time to invites@example.com"),
    ],
)
def test_instructions_follow_the_method(
    settings: Settings, method: CallMethod, expected: str
) -> None:
    """Phone gives the number; Meet and Teams ask the booker to send the invite."""
    assert expected in call_instructions(make_booking(method), settings)


def test_booker_confirmation(settings: Settings) -> None:
    """To the booker, with the time, the instructions and a calendar file."""
    email = booker_email(
        make_booking(), settings, Change.BOOKED, reply_to="owner@example.com", link=LINK
    )

    assert email.to == "ada@example.com"
    assert email.subject == "Your call with Walid Ibrahim: Tue 1 Jul, 14:30 (London time)"
    assert "Tuesday 1 July at 14:30 (London time)" in email.text
    assert "45 minutes" in email.text
    assert "Please call me on +44 7700 900123" in email.text
    assert email.reply_to == "owner@example.com"
    (attachment,) = email.attachments  # exactly one attachment
    assert attachment.filename == "call.ics"
    assert attachment.mime_type == ("text", "calendar")
    assert b"DTSTART:20310701T133000Z" in attachment.content
    assert f"Reschedule (up to 15 minutes before the call) or\ncancel here:\n{LINK}" in email.text


def test_video_confirmation_never_includes_the_phone_number(settings: Settings) -> None:
    """Only bookers who chose phone receive the number."""
    email = booker_email(
        make_booking(CallMethod.TEAMS), settings, Change.BOOKED, reply_to=None, link=LINK
    )

    assert "7700 900123" not in email.text
    assert b"7700 900123" not in email.attachments[0].content


def test_owner_notification() -> None:
    """To the owner, with the booker's details; replying goes to the booker."""
    email = owner_email(make_booking(), Change.BOOKED, to="owner@example.com")

    assert email.to == "owner@example.com"
    assert email.subject == "New call booked: Ada Example (Example Ltd), Tue 1 Jul, 14:30"
    for detail in ("Ada Example", "ada@example.com", "Backend engineer", "Looking forward to it."):
        assert detail in email.text
    assert email.reply_to == "ada@example.com"
    assert "removed 30 minutes after the call ends" in email.text
    assert email.subject.startswith("New call booked:")


def test_owner_notification_shows_a_dash_for_missing_details() -> None:
    """The optional role and message show "-" when left out."""
    email = owner_email(
        make_booking(hiring_role=None, message=None), Change.BOOKED, to="o@example.com"
    )

    assert "Role:    -" in email.text
    assert "Message:\n-" in email.text


# --- sending ----------------------------------------------------------------------------


def test_both_emails_are_sent_when_an_owner_exists(
    app: Flask, db_session: Session, owner: User, settings: Settings
) -> None:
    """The booker and the owner each get one email."""
    mailer = MemoryMailer()
    with app.test_request_context():
        assert send_booking_emails(db_session, mailer, make_booking(), settings) is True

    assert [e.to for e in mailer.sent] == ["ada@example.com", owner.email]
    assert mailer.sent[0].reply_to == owner.email


def test_without_an_owner_only_the_booker_is_emailed(
    app: Flask, db_session: Session, settings: Settings
) -> None:
    """Before the owner account exists there's nobody to notify."""
    mailer = MemoryMailer()
    with app.test_request_context():
        send_booking_emails(db_session, mailer, make_booking(), settings)

    assert [e.to for e in mailer.sent] == ["ada@example.com"]


class FailingFirstMailer(MemoryMailer):
    """Fails the first email, then works: shows one failure doesn't stop the rest."""

    def send(self, email: Email) -> None:
        """Raise for the first email only."""
        if not hasattr(self, "failed"):
            self.failed = True
            msg = "connection refused"
            raise ConnectionRefusedError(msg)
        super().send(email)


def test_a_failed_email_is_logged_and_the_other_still_sent(
    app: Flask,
    db_session: Session,
    owner: User,
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A mail failure is reported as False and logged, not raised."""
    mailer = FailingFirstMailer()
    with app.test_request_context():
        assert send_booking_emails(db_session, mailer, make_booking(), settings) is False

    assert [e.to for e in mailer.sent] == [owner.email]
    assert "Could not send booking email" in caplog.text


def test_smtp_mailer_uses_tls_and_login_when_configured() -> None:
    """With TLS and credentials, it upgrades the connection and logs in before sending."""
    mailer = SmtpMailer(
        host="smtp.example.com",
        port=587,
        sender="Bookings <bookings@example.com>",
        use_tls=True,
        username="apikey",
        password="secret-value",
    )
    # patch replaces smtplib.SMTP with a mock for this block; the mock records calls.
    with patch("career_hub.mail.smtplib.SMTP") as smtp_class:
        mailer.send(Email(to="a@example.com", subject="Hi", text="Hello"))

    smtp_class.assert_called_once_with("smtp.example.com", 587, timeout=10.0)
    smtp: MagicMock = smtp_class.return_value.__enter__.return_value
    smtp.starttls.assert_called_once_with()
    smtp.login.assert_called_once_with("apikey", "secret-value")
    sent: EmailMessage = smtp.send_message.call_args.args[0]
    assert sent["From"] == "Bookings <bookings@example.com>"


def test_smtp_mailer_for_mailpit_skips_tls_and_login() -> None:
    """Mailpit needs neither encryption nor a login."""
    with patch("career_hub.mail.smtplib.SMTP") as smtp_class:
        SmtpMailer(host="localhost", port=1025, sender="x@example.com").send(
            Email(to="a@example.com", subject="Hi", text="Hello")
        )

    smtp = smtp_class.return_value.__enter__.return_value
    smtp.starttls.assert_not_called()
    smtp.login.assert_not_called()
    smtp.send_message.assert_called_once()


def test_message_headers_and_attachment() -> None:
    """to_message builds the headers and attaches files with their type."""
    message = to_message(
        Email(
            to="a@example.com",
            subject="Hi",
            text="Hello",
            reply_to="r@example.com",
            attachments=(Attachment("call.ics", b"BEGIN:VCALENDAR", ("text", "calendar")),),
        ),
        "Bookings <bookings@example.com>",
    )

    assert message["Reply-To"] == "r@example.com"
    (attachment,) = list(message.iter_attachments())
    assert attachment.get_filename() == "call.ics"
    assert attachment.get_content_type() == "text/calendar"


# --- the booking flow -------------------------------------------------------------------


@pytest.fixture
def booked_page(client: FlaskClient, owner: User, monkeypatch: pytest.MonkeyPatch) -> str:
    """Book 14:30 London on Tuesday 1 July by phone, and return the confirmation page."""
    monkeypatch.setattr(public_views, "utc_now", lambda: NOW)
    start = START.isoformat().replace("+", "%2B")
    data = {
        "csrf_token": csrf_token(client, f"/book/details?length=45&start={start}"),
        "start": START.isoformat(),
        "length": "45",
        "method": "phone",
        "name": "Ada Example",
        "email": "ada@example.com",
        "company": "Example Ltd",
    }
    assert client.post("/book/details", data=data).status_code == 302
    return client.get("/book/confirmed").get_data(as_text=True)


def test_booking_sends_both_emails(booked_page: str, mailer: MemoryMailer, owner: User) -> None:
    """The done-when check (with a fake mailer): one email each, with the right content."""
    to_booker, to_owner = mailer.sent

    assert to_booker.to == "ada@example.com"
    assert "Please call me on +44 7700 900123" in to_booker.text
    assert to_owner.to == owner.email
    assert "A confirmation email is on its way" in booked_page
    assert "7700 900123" not in booked_page  # still never on a page


def test_booking_survives_a_mail_failure(
    client: FlaskClient,
    db_session: Session,
    owner: User,
    mailer: MemoryMailer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If email fails, the booking stands and the page says the email couldn't be sent."""

    def fail(email: Email) -> None:
        """Simulate the mail server being down."""
        msg = "mail server down"
        raise ConnectionRefusedError(msg)

    monkeypatch.setattr(mailer, "send", fail)
    monkeypatch.setattr(public_views, "utc_now", lambda: NOW)
    start = START.isoformat().replace("+", "%2B")
    data = {
        "csrf_token": csrf_token(client, f"/book/details?length=45&start={start}"),
        "start": START.isoformat(),
        "length": "45",
        "method": "teams",
        "name": "Ada Example",
        "email": "ada@example.com",
        "company": "Example Ltd",
    }

    client.post("/book/details", data=data)
    page = client.get("/book/confirmed").get_data(as_text=True)

    assert db_session.scalars(select(Booking)).one().starts_at == START
    assert "confirmation email to <strong>ada@example.com</strong>" in page
    assert "couldn't be sent" in page


# --- moved and cancelled ----------------------------------------------------------------


def test_moved_email_says_where_from_and_updates_the_calendar(settings: Settings) -> None:
    """A move names the old time and sends a calendar file with a higher SEQUENCE."""
    booking = make_booking(CallMethod.TEAMS)
    booking.reschedule_count = 1
    old_start = START - timedelta(days=1)

    email = booker_email(
        booking, settings, Change.MOVED, reply_to=None, link=LINK, previous_start=old_start
    )

    assert email.subject.startswith("Your call with Walid Ibrahim has moved:")
    assert "has moved from Monday 30 June at 14:30 (London time)" in email.text
    assert b"SEQUENCE:1" in email.attachments[0].content
    assert b"METHOD:PUBLISH" in email.attachments[0].content


def test_cancelled_email_removes_the_calendar_entry(settings: Settings) -> None:
    """A cancellation sends METHOD:CANCEL with a higher SEQUENCE, and no instructions."""
    email = booker_email(make_booking(), settings, Change.CANCELLED, reply_to=None, link=LINK)

    content = email.attachments[0].content
    assert email.subject.startswith("Your call with Walid Ibrahim is cancelled:")
    assert b"METHOD:CANCEL" in content
    assert b"STATUS:CANCELLED" in content
    assert b"SEQUENCE:1" in content  # one above the booking's last update (0)
    assert "7700 900123" not in email.text
    assert LINK not in email.text


@pytest.mark.parametrize(
    ("cancelled_by", "who"),
    [("booker", "the recruiter or hiring manager"), ("owner", "you")],
)
def test_owner_is_told_who_cancelled_without_a_name(cancelled_by: str, who: str) -> None:
    """The owner's notice says "the recruiter or hiring manager" or "you", never a name."""
    booking = make_booking()
    booking.status = BookingStatus.CANCELLED
    booking.cancelled_by = CancelledBy(cancelled_by)

    email = owner_email(booking, Change.CANCELLED, to="o@example.com")

    assert email.text.startswith(f"Call cancelled by {who}.")
    assert email.subject.startswith("Call cancelled:")
