"""Managing a booking: signed links, cancelling, rescheduling, and their pages."""

import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from flask.testing import FlaskClient
from itsdangerous import URLSafeSerializer
from sqlalchemy.orm import Session

from career_hub.accounts.models import User
from career_hub.booking import public_views
from career_hub.booking.links import SALT, booking_id_from, manage_token
from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy
from career_hub.booking.service import (
    AlreadyCancelledError,
    BookingRequest,
    CallStartedError,
    RescheduleClosedError,
    RescheduleLimitError,
    SlotUnavailableError,
    cancel_booking,
    create_booking,
    reschedule_booking,
)
from career_hub.mail import MemoryMailer
from tests.conftest import csrf_token

MIN = timedelta(minutes=1)
TUESDAY_TEN = datetime(2031, 7, 1, 9, tzinfo=UTC)  # 10:00 London (BST)
WEDNESDAY_TEN = TUESDAY_TEN + timedelta(days=1)
NOW = datetime(2031, 6, 28, 9, tzinfo=UTC)


def book(
    session: Session, starts_at: datetime = TUESDAY_TEN, email: str = "ada@example.com"
) -> Booking:
    """A real 30-minute booking, made through the booking service."""
    return create_booking(
        session,
        BookingRequest(
            starts_at=starts_at,
            length=30 * MIN,
            method=CallMethod.PHONE,
            name="Ada Example",
            email=email,
            company="Example Ltd",
        ),
        now=NOW,
    )


# --- signed links -----------------------------------------------------------------------


def test_token_round_trip(app: Flask) -> None:
    """A token gives back the booking id it was made for."""
    with app.app_context():
        assert booking_id_from(manage_token(42)) == 42


@pytest.mark.parametrize(
    "tamper",
    [
        lambda t: t[:-1] + ("A" if t[-1] != "A" else "B"),  # signature edited
        lambda t: "Mjc" + t[2:],  # the id part edited
        lambda _: "not-a-token",
        lambda _: "",
    ],
)
def test_tampered_tokens_are_rejected(app: Flask, tamper: Callable[[str], str]) -> None:
    """Any edit to a token breaks its signature."""
    with app.app_context():
        assert booking_id_from(tamper(manage_token(42))) is None


def test_tokens_signed_differently_are_rejected(app: Flask) -> None:
    """Tokens signed with another key or for another purpose don't work."""
    with app.app_context():
        other_key = URLSafeSerializer("another-secret", salt=SALT).dumps(42)
        other_purpose = URLSafeSerializer("test-secret", salt="something-else").dumps(42)
        not_an_id = URLSafeSerializer("test-secret", salt=SALT).dumps("42")

        assert booking_id_from(other_key) is None
        assert booking_id_from(other_purpose) is None
        assert booking_id_from(not_an_id) is None


# --- cancelling (service) ---------------------------------------------------------------


def test_booker_cancels_a_minute_before_the_call(db_session: Session) -> None:
    """The booker can cancel right up until the call starts."""
    booking = book(db_session)

    cancel_booking(db_session, booking, by=CancelledBy.BOOKER, now=TUESDAY_TEN - MIN)

    assert booking.status is BookingStatus.CANCELLED
    assert booking.cancelled_by is CancelledBy.BOOKER


def test_booker_cant_cancel_once_the_call_has_started(db_session: Session) -> None:
    """At the start time, the call can no longer be cancelled by the booker."""
    booking = book(db_session)

    with pytest.raises(CallStartedError):
        cancel_booking(db_session, booking, by=CancelledBy.BOOKER, now=TUESDAY_TEN)


def test_owner_can_cancel_with_a_reason(db_session: Session) -> None:
    """The owner can cancel any time, with a reason kept for the email."""
    booking = book(db_session)

    cancel_booking(db_session, booking, by=CancelledBy.OWNER, now=TUESDAY_TEN + MIN, reason=" Ill ")

    assert booking.cancelled_by is CancelledBy.OWNER
    assert booking.cancel_reason == "Ill"


def test_cancelling_twice_is_refused(db_session: Session) -> None:
    """A cancelled call can't be cancelled again."""
    booking = book(db_session)
    cancel_booking(db_session, booking, by=CancelledBy.BOOKER, now=NOW)

    with pytest.raises(AlreadyCancelledError):
        cancel_booking(db_session, booking, by=CancelledBy.BOOKER, now=NOW)


def test_cancelled_time_is_free_again(db_session: Session) -> None:
    """After cancelling, someone else can book the same time."""
    booking = book(db_session)
    cancel_booking(db_session, booking, by=CancelledBy.BOOKER, now=NOW)

    assert book(db_session, email="other@example.com").starts_at == TUESDAY_TEN


# --- rescheduling (service) -------------------------------------------------------------


def test_reschedule_moves_the_same_booking(db_session: Session) -> None:
    """The booking keeps its id and length; the count goes up by one."""
    booking = book(db_session)
    original_id = booking.id

    reschedule_booking(db_session, booking, WEDNESDAY_TEN, now=NOW)

    assert booking.id == original_id
    assert booking.starts_at == WEDNESDAY_TEN
    assert booking.ends_at - booking.starts_at == 30 * MIN
    assert booking.reschedule_count == 1


def test_a_call_can_move_onto_its_own_time(db_session: Session) -> None:
    """Moving 15 minutes later overlaps the old slot: allowed, as the old one is replaced."""
    booking = book(db_session)

    reschedule_booking(db_session, booking, TUESDAY_TEN + 15 * MIN, now=NOW)

    assert booking.starts_at == TUESDAY_TEN + 15 * MIN


def test_the_new_time_follows_every_rule(db_session: Session) -> None:
    """A Saturday, or another booker's time, is refused."""
    booking = book(db_session)
    book(db_session, WEDNESDAY_TEN, email="other@example.com")

    with pytest.raises(SlotUnavailableError):
        reschedule_booking(db_session, booking, TUESDAY_TEN + timedelta(days=4), now=NOW)
    with pytest.raises(SlotUnavailableError):
        reschedule_booking(db_session, booking, WEDNESDAY_TEN, now=NOW)


def test_reschedule_up_to_15_minutes_before(db_session: Session) -> None:
    """Exactly 15 minutes before is allowed; 14 minutes before isn't."""
    first = book(db_session)
    second = book(db_session, WEDNESDAY_TEN, email="b@example.com")

    with pytest.raises(RescheduleClosedError, match="up to 15 minutes before"):
        reschedule_booking(db_session, first, WEDNESDAY_TEN + 120 * MIN, now=TUESDAY_TEN - 14 * MIN)

    # 15 minutes before Wednesday's call; the new time is still 2 hours away.
    reschedule_booking(db_session, second, WEDNESDAY_TEN + 150 * MIN, now=WEDNESDAY_TEN - 15 * MIN)


def test_at_most_two_reschedules(db_session: Session) -> None:
    """A third move is refused with the limit and the alternative."""
    booking = book(db_session)
    reschedule_booking(db_session, booking, TUESDAY_TEN + 60 * MIN, now=NOW)
    reschedule_booking(db_session, booking, TUESDAY_TEN + 120 * MIN, now=NOW)

    with pytest.raises(RescheduleLimitError, match="already been moved 2 times"):
        reschedule_booking(db_session, booking, TUESDAY_TEN + 180 * MIN, now=NOW)


def test_a_cancelled_call_cant_be_moved(db_session: Session) -> None:
    """Cancelled is final."""
    booking = book(db_session)
    cancel_booking(db_session, booking, by=CancelledBy.BOOKER, now=NOW)

    with pytest.raises(AlreadyCancelledError):
        reschedule_booking(db_session, booking, WEDNESDAY_TEN, now=NOW)


# --- the pages --------------------------------------------------------------------------


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """A clock the pages read; tests change clock[0] to move time."""
    now = [NOW]
    monkeypatch.setattr(public_views, "utc_now", lambda: now[0])
    return now


@pytest.fixture
def link(app: Flask, db_session: Session) -> str:
    """The manage page address of a fresh booking."""
    booking = book(db_session)
    with app.app_context():
        return f"/book/manage/{manage_token(booking.id)}"


def page(client: FlaskClient, path: str) -> tuple[int, str]:
    """GET a page: (status code, HTML)."""
    response = client.get(path)
    return response.status_code, response.get_data(as_text=True)


def test_valid_link_shows_the_call_and_both_actions(
    client: FlaskClient, link: str, clock: list[datetime]
) -> None:
    """The done-when check: a valid link opens the booking with Move and Cancel."""
    status, html = page(client, link)

    assert status == 200
    assert "30 minutes by Phone call on" in html
    assert "Tuesday 1 July at 10:00" in html
    assert "you can move it 2 more times" in html
    assert ">Cancel this call</button>" in html
    assert "no-store" in client.get(link).headers["Cache-Control"]


@pytest.mark.parametrize("token", ["not-a-token", "abc.def"])
def test_tampered_link_is_not_found(client: FlaskClient, token: str) -> None:
    """The done-when check: an edited or made-up link shows the 404 page."""
    status, html = page(client, f"/book/manage/{token}")

    assert status == 404
    assert "Page not found" in html


def test_link_for_a_missing_or_anonymised_booking_is_not_found(
    app: Flask, client: FlaskClient, db_session: Session, link: str
) -> None:
    """Deleted bookings and bookings whose details were removed look the same: not found."""
    with app.app_context():
        assert client.get(f"/book/manage/{manage_token(999_999)}").status_code == 404
    booking = db_session.query(Booking).one()
    booking.anonymised_at = NOW
    booking.name = booking.email = booking.company = None
    db_session.commit()

    assert client.get(link).status_code == 404


def test_link_stops_working_when_the_call_starts(
    client: FlaskClient, link: str, clock: list[datetime]
) -> None:
    """The done-when check (expired): from the start time, nothing can be changed."""
    clock[0] = TUESDAY_TEN

    status, html = page(client, link)

    assert status == 200
    assert "already started, so it can no longer be changed" in html
    assert "Cancel this call" not in html
    assert client.get(f"{link}/reschedule").headers["Location"] == link


def test_cancel_from_the_page(
    client: FlaskClient,
    link: str,
    clock: list[datetime],
    db_session: Session,
    owner: User,
    mailer: MemoryMailer,
) -> None:
    """Cancelling marks the call cancelled, emails both sides, then removes the details.

    The link stops working with the details, so the booker lands on the
    start of booking, with the confirmation message.
    """
    clock[0] = TUESDAY_TEN - MIN  # one minute before the call

    response = client.post(f"{link}/cancel", data={"csrf_token": csrf_token(client, link)})

    assert response.headers["Location"] == "/book/"
    booking = db_session.query(Booking).one()
    db_session.refresh(booking)
    assert booking.status is BookingStatus.CANCELLED
    assert booking.cancelled_by is CancelledBy.BOOKER
    assert booking.email is None
    assert booking.anonymised_at == TUESDAY_TEN - MIN
    to_booker, to_owner = mailer.sent
    assert to_booker.to == "ada@example.com"  # sent before the details went
    assert b"METHOD:CANCEL" in to_booker.attachments[0].content
    assert to_owner.text.startswith("Call cancelled by the recruiter or hiring manager.")
    assert "Your call is cancelled." in page(client, "/book/")[1]
    assert client.get(link).status_code == 404


def test_cancel_needs_a_csrf_token(
    client: FlaskClient, link: str, clock: list[datetime], db_session: Session
) -> None:
    """Without the token (as from another site), nothing is cancelled."""
    client.post(f"{link}/cancel", data={"csrf_token": "forged"})

    assert db_session.query(Booking).one().status is BookingStatus.CONFIRMED


def test_reschedule_from_the_page(
    client: FlaskClient,
    link: str,
    clock: list[datetime],
    db_session: Session,
    owner: User,
    mailer: MemoryMailer,
) -> None:
    """Choose a day on the calendar and a time from the radio buttons; the call moves."""
    calendar = page(client, f"{link}/reschedule")[1]
    assert 'aria-label="Wednesday 2 July, free times"' in calendar
    times = page(client, f"{link}/reschedule?date=2031-07-02")[1]
    new_start = WEDNESDAY_TEN.isoformat()
    assert f'<input type="radio" name="start" value="{new_start}" required>' in times

    response = client.post(
        f"{link}/reschedule",
        data={
            "csrf_token": csrf_token(client, f"{link}/reschedule?date=2031-07-02"),
            "date": "2031-07-02",
            "start": new_start,
        },
    )

    assert response.headers["Location"] == link
    booking = db_session.query(Booking).one()
    db_session.refresh(booking)
    assert booking.starts_at == WEDNESDAY_TEN
    to_booker, to_owner = mailer.sent
    assert "has moved from Tuesday 1 July at 10:00" in to_booker.text
    assert to_owner.text.startswith("Call moved from Tuesday 1 July at 10:00")
    assert "Your call has moved to Wednesday 2 July at 10:00." in page(client, link)[1]


def test_reschedule_page_closes_15_minutes_before(
    client: FlaskClient, link: str, clock: list[datetime]
) -> None:
    """Within 15 minutes of the call, the page explains and offers cancelling instead."""
    clock[0] = TUESDAY_TEN - 14 * MIN

    response = client.get(f"{link}/reschedule")
    html = page(client, link)[1]

    assert response.headers["Location"] == link
    assert "Calls can be moved up to 15 minutes before they start." in html
    assert "Cancel this call" in html


def test_after_two_moves_the_page_offers_only_cancelling(
    client: FlaskClient, link: str, clock: list[datetime], db_session: Session
) -> None:
    """The two-reschedule limit is shown on the page."""
    booking = db_session.query(Booking).one()
    reschedule_booking(db_session, booking, TUESDAY_TEN + 60 * MIN, now=NOW)
    reschedule_booking(db_session, booking, TUESDAY_TEN + 120 * MIN, now=NOW)

    html = page(client, link)[1]

    assert "already been moved 2 times" in html
    assert "Choose a new time" not in html


def test_reschedule_without_a_time_asks_again(
    client: FlaskClient, link: str, clock: list[datetime]
) -> None:
    """Pressing Move without choosing a time returns to that day with a message."""
    response = client.post(
        f"{link}/reschedule",
        data={
            "csrf_token": csrf_token(client, f"{link}/reschedule?date=2031-07-02"),
            "date": "2031-07-02",
        },
    )

    assert response.headers["Location"] == f"{link}/reschedule?date=2031-07-02"


# --- the link in the emails and on the confirmation page --------------------------------


def test_confirmation_email_and_page_link_to_a_working_manage_page(
    client: FlaskClient, clock: list[datetime], owner: User, mailer: MemoryMailer
) -> None:
    """Book through the site; the link in the email (and on the page) opens the booking."""
    start = TUESDAY_TEN.isoformat()
    details = f"/book/details?length=30&start={start.replace('+', '%2B')}"
    client.post(
        "/book/details",
        data={
            "csrf_token": csrf_token(client, details),
            "start": start,
            "length": "30",
            "method": "teams",
            "name": "Ada Example",
            "email": "ada@example.com",
            "company": "Example Ltd",
        },
    )

    match = re.search(r"http://localhost(/book/manage/\S+)", mailer.sent[0].text)
    assert match
    assert page(client, match.group(1))[0] == 200
    assert f'href="{match.group(1)}">Reschedule or cancel</a>' in page(client, "/book/confirmed")[1]
