"""The owner's bookings pages: the lists, one call's page, and cancelling with a reason."""

from datetime import UTC, datetime, timedelta

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from career_hub.booking import public_views
from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy
from career_hub.booking.service import (
    BookingRequest,
    CallEndedError,
    cancel_booking,
    create_booking,
)
from career_hub.mail import Email, MemoryMailer
from tests.conftest import csrf_token

MIN = timedelta(minutes=1)
TUESDAY_TEN = datetime(2031, 7, 1, 9, tzinfo=UTC)  # 10:00 London (BST)
DAY = timedelta(days=1)
NOW = datetime(2031, 6, 28, 9, tzinfo=UTC)


def book(
    session: Session,
    starts_at: datetime = TUESDAY_TEN,
    name: str = "Ada Example",
    method: CallMethod = CallMethod.TEAMS,
) -> Booking:
    """A real 30-minute booking, made through the booking service."""
    return create_booking(
        session,
        BookingRequest(
            starts_at=starts_at,
            length=30 * MIN,
            method=method,
            name=name,
            # A different email per name, so the 3-per-email rule never interferes.
            email=f"{name.split()[0].lower()}@example.com",
            company="Example Ltd",
            message="First line\nSecond line",
        ),
        now=NOW,
    )


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """A clock the pages read; tests change clock[0] to move time."""
    now = [NOW]
    monkeypatch.setattr(public_views, "utc_now", lambda: now[0])
    return now


def page(client: FlaskClient, path: str) -> tuple[int, str]:
    """GET a page: (status code, HTML)."""
    response = client.get(path)
    return response.status_code, response.get_data(as_text=True)


def cancel(client: FlaskClient, booking: Booking, reason: str = "") -> str:
    """Submit the owner's Cancel form; returns the redirect's Location."""
    path = f"/owner/bookings/{booking.id}"
    data = {"csrf_token": csrf_token(client, path), "reason": reason}
    response = client.post(f"{path}/cancel", data=data)
    return response.headers.get("Location", "")


# --- access -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/owner/bookings/"),
        ("get", "/owner/bookings/1"),
        ("post", "/owner/bookings/1/cancel"),
    ],
)
def test_visitors_are_sent_to_sign_in(client: FlaskClient, method: str, path: str) -> None:
    """Only the owner can see or cancel bookings."""
    # getattr(client, "get") is client.get: call the method named by the string.
    response = getattr(client, method)(path)

    assert response.status_code == 302
    assert response.headers["Location"].startswith("/sign-in")


def test_dashboard_links_to_bookings(owner_client: FlaskClient) -> None:
    """The owner's dashboard has a Bookings link."""
    assert 'href="/owner/bookings/"' in page(owner_client, "/owner/")[1]


# --- the list ---------------------------------------------------------------------------


def test_list_shows_upcoming_calls_with_method_and_status(
    owner_client: FlaskClient, db_session: Session, clock: list[datetime]
) -> None:
    """Each call shows its time, length, method, booker and status; who cancelled is a role."""
    book(db_session, name="Ada Example")
    by_booker = book(db_session, TUESDAY_TEN + DAY, name="Grace Hopper", method=CallMethod.PHONE)
    by_owner = book(db_session, TUESDAY_TEN + 2 * DAY, name="Alan Turing")
    cancel_booking(db_session, by_booker, by=CancelledBy.BOOKER, now=NOW)
    cancel_booking(db_session, by_owner, by=CancelledBy.OWNER, now=NOW)

    status, html = page(owner_client, "/owner/bookings/")

    assert status == 200
    assert "Tue 1 Jul 2031, 10:00" in html
    assert "30 minutes" in html
    assert "Microsoft Teams" in html
    assert "Phone call" in html
    assert "Ada Example" in html
    assert "Confirmed" in html
    assert "Cancelled by the recruiter or hiring manager" in html
    assert "Cancelled by you" in html
    assert "No past calls yet." in html
    assert "no-store" in owner_client.get("/owner/bookings/").headers["Cache-Control"]


def test_list_splits_upcoming_and_past(
    owner_client: FlaskClient, db_session: Session, clock: list[datetime]
) -> None:
    """Ended calls move to Past (newest first); a call in progress stays upcoming."""
    book(db_session, TUESDAY_TEN, name="Ada Example")
    book(db_session, TUESDAY_TEN + DAY, name="Grace Hopper")
    book(db_session, TUESDAY_TEN + 2 * DAY, name="Alan Turing")
    clock[0] = TUESDAY_TEN + 2 * DAY + MIN  # Alan's call has just started

    html = page(owner_client, "/owner/bookings/")[1]
    upcoming, past = html.split('id="past-heading"')

    assert "Alan Turing" in upcoming
    assert ">Now</span>" in upcoming
    # .index() finds where each name appears: Grace (later call) comes first in Past.
    assert past.index("Grace Hopper") < past.index("Ada Example")
    assert "No upcoming calls." not in upcoming


def test_past_calls_without_details_say_so(
    owner_client: FlaskClient, db_session: Session, clock: list[datetime]
) -> None:
    """Once personal data is removed, the list shows "Details removed" instead of a name."""
    booking = book(db_session)
    booking.anonymised_at = TUESDAY_TEN + 60 * MIN
    booking.name = booking.email = booking.company = booking.message = None
    db_session.commit()
    clock[0] = TUESDAY_TEN + DAY

    html = page(owner_client, "/owner/bookings/")[1]

    assert "Details removed" in html
    assert "No upcoming calls." in html


# --- one call's page --------------------------------------------------------------------


def test_detail_shows_the_booker_and_the_cancel_form(
    owner_client: FlaskClient, db_session: Session, clock: list[datetime]
) -> None:
    """The call's page has the booker's details and a Cancel form with a reason box."""
    booking = book(db_session)

    status, html = page(owner_client, f"/owner/bookings/{booking.id}")

    assert status == 200
    assert "Tuesday 1 July 2031 at 10:00" in html
    assert "ada@example.com" in html
    assert "First line\nSecond line" in html
    assert 'name="reason"' in html
    assert ">Cancel this call</button>" in html


def test_detail_of_a_missing_booking_is_not_found(owner_client: FlaskClient) -> None:
    """An unknown id shows the 404 page."""
    assert owner_client.get("/owner/bookings/999999").status_code == 404


# --- cancelling -------------------------------------------------------------------------


def test_owner_cancels_and_the_booker_gets_the_reason(
    owner_client: FlaskClient,
    db_session: Session,
    clock: list[datetime],
    mailer: MemoryMailer,
) -> None:
    """The done-when check: the owner cancels with a reason, and the booker receives it."""
    booking = book(db_session)

    location = cancel(owner_client, booking, reason="  Something urgent came up.  ")

    assert location == f"/owner/bookings/{booking.id}"
    db_session.refresh(booking)
    assert booking.status is BookingStatus.CANCELLED
    assert booking.cancelled_by is CancelledBy.OWNER
    assert booking.cancel_reason == "Something urgent came up."

    to_booker, to_owner = mailer.sent
    assert to_booker.to == "ada@example.com"
    assert "I'm sorry, but I've had to cancel our call." in to_booker.text
    assert "Reason: Something urgent came up." in to_booker.text
    assert b"METHOD:CANCEL" in to_booker.attachments[0].content
    assert to_owner.text.startswith("Call cancelled by you.\nReason: Something urgent came up.")

    html = page(owner_client, location)[1]
    assert "The recruiter or hiring manager has been emailed." in html
    assert "Cancelled by you" in html
    assert "Something urgent came up." in html  # the owner's reason is kept
    assert "Details removed when the call was cancelled." in html
    assert ">Cancel this call</button>" not in html


def test_cancel_without_a_reason(
    owner_client: FlaskClient,
    db_session: Session,
    clock: list[datetime],
    mailer: MemoryMailer,
) -> None:
    """The reason is optional: without one, the email has no Reason line."""
    booking = book(db_session)

    cancel(owner_client, booking)

    db_session.refresh(booking)
    assert booking.cancel_reason is None
    assert "Reason:" not in mailer.sent[0].text


def test_owner_can_cancel_a_call_in_progress_but_not_an_ended_one(
    owner_client: FlaskClient, db_session: Session, clock: list[datetime]
) -> None:
    """Unlike the booker, the owner can cancel after the start, until the call ends."""
    in_progress = book(db_session, TUESDAY_TEN)
    ended = book(db_session, TUESDAY_TEN - DAY, name="Grace Hopper")
    clock[0] = TUESDAY_TEN + MIN

    cancel(owner_client, in_progress)
    assert ">Cancel this call</button>" not in page(owner_client, f"/owner/bookings/{ended.id}")[1]
    location = cancel(owner_client, ended)

    db_session.refresh(in_progress)
    db_session.refresh(ended)
    assert in_progress.status is BookingStatus.CANCELLED
    assert ended.status is BookingStatus.CONFIRMED
    assert "already ended, so it can&#39;t be cancelled" in page(owner_client, location)[1]


def test_service_refuses_to_cancel_an_ended_call(db_session: Session) -> None:
    """The rule lives in the service, not only on the page."""
    booking = book(db_session)

    with pytest.raises(CallEndedError):
        cancel_booking(db_session, booking, by=CancelledBy.OWNER, now=booking.ends_at)


def test_cancel_needs_a_csrf_token(
    owner_client: FlaskClient, db_session: Session, clock: list[datetime]
) -> None:
    """A forged form (as from another site) cancels nothing."""
    booking = book(db_session)

    owner_client.post(f"/owner/bookings/{booking.id}/cancel", data={"csrf_token": "forged"})

    db_session.refresh(booking)
    assert booking.status is BookingStatus.CONFIRMED


def test_a_too_long_reason_is_refused(
    owner_client: FlaskClient, db_session: Session, clock: list[datetime], mailer: MemoryMailer
) -> None:
    """A reason over 1,000 characters shows an error and cancels nothing."""
    booking = book(db_session)
    path = f"/owner/bookings/{booking.id}"

    response = owner_client.post(
        f"{path}/cancel", data={"csrf_token": csrf_token(owner_client, path), "reason": "x" * 1001}
    )

    assert response.status_code == 200
    assert "Field cannot be longer than 1000 characters." in response.get_data(as_text=True)
    db_session.refresh(booking)
    assert booking.status is BookingStatus.CONFIRMED
    assert mailer.sent == []


def test_cancel_survives_a_mail_failure(
    owner_client: FlaskClient,
    db_session: Session,
    clock: list[datetime],
    mailer: MemoryMailer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If email fails, the call is still cancelled and the owner is told to follow up."""

    def fail(email: Email) -> None:
        """Simulate the mail server being down."""
        msg = "mail server down"
        raise ConnectionRefusedError(msg)

    booking = book(db_session)
    monkeypatch.setattr(mailer, "send", fail)

    location = cancel(owner_client, booking, reason="Ill")

    db_session.refresh(booking)
    assert booking.status is BookingStatus.CANCELLED
    # The address is in the message, since the booking's details are now removed.
    html = page(owner_client, location)[1]
    assert "the email to ada@example.com couldn&#39;t be sent" in html
    assert booking.email is None
