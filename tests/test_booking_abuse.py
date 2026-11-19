"""Abuse protection on the booking form: rate limits, the honeypot, email checks,
and the three-upcoming-calls rule."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from flask.testing import FlaskClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from career_hub.booking import public_views
from career_hub.booking.models import Booking
from career_hub.mail import MemoryMailer
from tests.conftest import csrf_token

NOW = datetime(2031, 6, 28, 9, tzinfo=UTC)  # Saturday morning
TUESDAY_TEN = datetime(2031, 7, 1, 9, tzinfo=UTC)  # 10:00 London (BST)
HOUR = timedelta(hours=1)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make "now" a fixed moment, so the open times are predictable."""
    monkeypatch.setattr(public_views, "utc_now", lambda: NOW)


def details_path(start: datetime) -> str:
    """The details page for a 30-minute call at `start`."""
    # In a query string "+" means a space, so it's written as %2B.
    return f"/book/details?length=30&start={start.isoformat().replace('+', '%2B')}"


def submit(client: FlaskClient, start: datetime = TUESDAY_TEN, **overrides: str) -> tuple[int, str]:
    """Submit a complete, valid booking form; returns (status code, Location or HTML)."""
    data = {
        "csrf_token": csrf_token(client, details_path(start)),
        "start": start.isoformat(),
        "length": "30",
        "method": "teams",
        "name": "Ada Example",
        "email": "ada@example.com",
        "company": "Example Ltd",
        "website": "",
    }
    data.update(overrides)
    response = client.post("/book/details", data=data)
    body = response.headers.get("Location") or response.get_data(as_text=True)
    return response.status_code, body


def booking_count(session: Session) -> int:
    """How many bookings exist."""
    return session.scalar(select(func.count()).select_from(Booking)) or 0


# --- the honeypot -----------------------------------------------------------------------


def test_honeypot_is_hidden_from_people(client: FlaskClient) -> None:
    """The field is in the form but off-screen, skipped by keyboards and screen readers."""
    html = client.get(details_path(TUESDAY_TEN)).get_data(as_text=True)

    assert '<div class="honeypot" aria-hidden="true">' in html
    assert 'name="website"' in html
    assert 'tabindex="-1"' in html
    assert 'autocomplete="off"' in html


def test_a_filled_honeypot_books_nothing(
    client: FlaskClient,
    db_session: Session,
    mailer: MemoryMailer,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A bot that fills in every field gets a neutral message; nothing is booked or sent."""
    # caplog collects log messages, so the test can check what was logged.
    with caplog.at_level(logging.WARNING):
        status, html = submit(client, website="https://spam.example")

    assert status == 400
    assert "Your booking couldn&#39;t be sent. Please try again." in html
    assert "spam.example" not in html  # the value isn't sent back
    assert booking_count(db_session) == 0
    assert mailer.sent == []
    assert "honeypot" in caplog.text


# --- rate limits ------------------------------------------------------------------------


def test_repeated_submissions_are_blocked(client: FlaskClient, db_session: Session) -> None:
    """The done-when check: after 20 submissions in an hour, the 21st gets 429."""
    # An invalid email: each submission is refused, but still counts.
    statuses = [submit(client, email="nope")[0] for _ in range(20)]
    status, html = submit(client)

    assert statuses == [200] * 20
    assert status == 429
    assert "Too many attempts" in html
    assert booking_count(db_session) == 0


def test_blocked_response_says_when_to_retry(client: FlaskClient) -> None:
    """The 429 response carries a Retry-After header."""
    for _ in range(20):
        submit(client, email="nope")

    path = details_path(TUESDAY_TEN)
    response = client.post("/book/details", data={"csrf_token": csrf_token(client, path)})

    assert response.status_code == 429
    assert "Retry-After" in response.headers


def test_viewing_the_form_is_not_counted(client: FlaskClient) -> None:
    """Only submissions count: loading the details page many times is fine."""
    for _ in range(30):
        assert client.get(details_path(TUESDAY_TEN)).status_code == 200


def test_at_most_four_bookings_a_day_from_one_visitor(
    client: FlaskClient, db_session: Session
) -> None:
    """Four bookings (with different emails) go through; the fifth is blocked."""
    for number in range(4):
        status, location = submit(client, TUESDAY_TEN + number * HOUR, email=f"r{number}@ex.com")
        assert (status, location) == (302, "/book/confirmed")

    status, html = submit(client, TUESDAY_TEN + 4 * HOUR, email="r4@ex.com")

    assert status == 429
    assert "Too many attempts" in html
    assert booking_count(db_session) == 4


def test_a_fourth_upcoming_booking_for_one_email_gets_the_clear_message(
    client: FlaskClient, db_session: Session
) -> None:
    """The done-when check: the 4th upcoming call for an email is refused, with the reason.

    The visitor limit allows 4 bookings, so this message is reached first.
    """
    for number in range(3):
        assert submit(client, TUESDAY_TEN + number * HOUR)[0] == 302

    status, html = submit(client, TUESDAY_TEN + 3 * HOUR)

    assert status == 200
    assert "You already have 3 upcoming calls booked with this email address." in html
    assert "Cancel or wait for one of them before booking another." in html
    assert booking_count(db_session) == 3


# --- email validation -------------------------------------------------------------------


@pytest.mark.parametrize(
    "email",
    ["nope", "ada@", "@example.com", "ada@example", "ada example@example.com", "ada@@example.com"],
)
def test_malformed_emails_are_refused(client: FlaskClient, db_session: Session, email: str) -> None:
    """Addresses that can't be real are explained and nothing is booked."""
    status, html = submit(client, email=email)

    assert status == 200
    assert "Enter a valid email address." in html
    assert booking_count(db_session) == 0


def test_email_is_stored_normalised(client: FlaskClient, db_session: Session) -> None:
    """Spaces and the domain's capitals don't create a "different" address for the limit."""
    submit(client, email="  ada@EXAMPLE.com ")

    assert db_session.scalars(select(Booking.email)).one() == "ada@example.com"
