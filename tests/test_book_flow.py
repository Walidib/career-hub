"""The public "Book a call" flow, from choosing a length to the confirmation page."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from career_hub import create_app
from career_hub.booking import public_views
from career_hub.booking.models import Booking, CallMethod
from career_hub.booking.service import BookingRequest, create_booking
from career_hub.config import Environment, Settings
from career_hub.db import Database
from tests.conftest import csrf_token

NOW = datetime(2031, 6, 28, 9, tzinfo=UTC)  # Saturday morning
TUESDAY_TEN = datetime(2031, 7, 1, 9, tzinfo=UTC)  # 10:00 London (BST)
START = TUESDAY_TEN.isoformat()  # "2031-07-01T09:00:00+00:00"
# In a query string "+" means a space, so it's written as %2B, as url_for does.
DETAILS = f"/book/details?length=30&start={START.replace('+', '%2B')}"


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make "now" a fixed moment, so the open days and times are predictable.

    autouse=True applies this fixture to every test in this file.
    """
    monkeypatch.setattr(public_views, "utc_now", lambda: NOW)


def html(client: FlaskClient, path: str) -> str:
    """GET a page, check it returned 200, and return its HTML."""
    response = client.get(path)
    assert response.status_code == 200, (path, response.status_code)
    return response.get_data(as_text=True)


def details_form(client: FlaskClient, **overrides: str) -> dict[str, str]:
    """A complete, valid details form for 10:00 London on Tuesday, with a CSRF token."""
    data = {
        "csrf_token": csrf_token(client, DETAILS),
        "start": START,
        "length": "30",
        "method": "teams",
        "name": "Ada Example",
        "email": "ada@example.com",
        "company": "Example Ltd",
        "hiring_role": "Backend engineer",
        "message": "Looking forward to it.",
    }
    data.update(overrides)
    return data


def booking_count(session: Session) -> int:
    """How many bookings exist."""
    return session.scalar(select(func.count()).select_from(Booking)) or 0


# --- the done-when check: booking end to end --------------------------------------------


def test_book_a_call_end_to_end(client: FlaskClient, db_session: Session) -> None:
    """Choose a length, a day and a time, enter details, and see the confirmation."""
    assert '<option value="30">30 minutes</option>' in html(client, "/book/")
    assert 'href="/book/?length=30&amp;date=2031-07-01"' in html(client, "/book/?length=30")
    times = html(client, "/book/?length=30&date=2031-07-01")
    assert (
        f'<option value="{START}" data-datetime="{START}" data-local="time">10:00</option>' in times
    )
    # Submitting the time list sends the browser to the details page.
    assert '<form method="get" action="/book/details"' in times
    assert html(client, DETAILS)

    response = client.post("/book/details", data=details_form(client))

    assert response.status_code == 302
    assert response.headers["Location"] == "/book/confirmed"
    confirmed = html(client, "/book/confirmed")
    assert "Your call is booked" in confirmed
    assert "30 minutes by Microsoft Teams on" in confirmed
    assert "Tuesday 1 July at 10:00" in confirmed
    assert "ada@example.com" in confirmed

    booking = db_session.scalars(select(Booking)).one()
    assert booking.starts_at == TUESDAY_TEN
    assert booking.method is CallMethod.TEAMS
    assert booking.hiring_role == "Backend engineer"


def test_phone_number_and_invite_address_never_appear_on_pages(client: FlaskClient) -> None:
    """They're only for the confirmation email (CH-026)."""
    before = [html(client, path) for path in ("/book/", "/book/?length=30", DETAILS)]
    client.post("/book/details", data=details_form(client, method="phone"))
    pages = "".join([*before, html(client, "/book/confirmed")])

    assert "7700 900123" not in pages
    assert "invites@example.com" not in pages


# --- choosing a length, a day and a time ------------------------------------------------


def test_lengths_from_15_minutes_to_90(client: FlaskClient) -> None:
    """Every allowed length is offered, with friendly labels."""
    page = html(client, "/book/")

    assert '<option value="">Choose a length…</option>' in page
    for minutes, label in ((15, "15 minutes"), (60, "1 hour"), (90, "1 hour 30 minutes")):
        assert f'<option value="{minutes}">{label}</option>' in page
    assert "Which day?" not in page  # no length chosen yet


def test_days_are_chosen_on_a_calendar(client: FlaskClient) -> None:
    """A month calendar: weekdays with free times are links; weekends aren't."""
    page = html(client, "/book/?length=90")

    assert "<caption>July 2031</caption>" in page
    assert '<abbr title="Monday">Mon</abbr>' in page
    assert 'aria-label="Tuesday 1 July, free times"' in page
    assert 'href="/book/?length=90&amp;date=2031-07-05"' not in page  # Saturday
    assert '<span class="calendar-day">5</span>' in page
    assert " times</span>" not in page  # no more "· 27 times" counts


def test_chosen_day_is_marked_on_the_calendar(client: FlaskClient) -> None:
    """The chosen day is highlighted, and its times are listed below."""
    page = html(client, "/book/?length=30&date=2031-07-01")

    assert 'aria-current="date">1</a>' in page
    assert "What time on Tuesday 1 July?" in page


def test_times_show_in_london_with_machine_readable_moments(client: FlaskClient) -> None:
    """Each time option carries the exact moment, labelled in London time."""
    page = html(client, "/book/?length=30&date=2031-07-01")

    assert '<option value="">Choose a time…</option>' in page
    assert f'data-datetime="{START}" data-local="time">10:00</option>' in page
    assert 'src="/static/js/local-times.js' in page


def test_chosen_length_stays_selected(client: FlaskClient) -> None:
    """After "Show days", the length list still shows the chosen length."""
    assert '<option value="45" selected>45 minutes</option>' in html(client, "/book/?length=45")


def test_submitting_without_a_time_asks_again(client: FlaskClient) -> None:
    """Pressing Continue without choosing a time goes back to that day, with a message."""
    response = client.get("/book/details?length=30&date=2031-07-01&start=")

    assert response.headers["Location"] == "/book/?length=30&date=2031-07-01"
    assert "Choose a time." in html(client, "/book/?length=30&date=2031-07-01")


@pytest.mark.parametrize(
    "query",
    ["length=20", "length=abc", "length=30&date=2031-07-05", "length=30&date=not-a-date"],
)
def test_invalid_choices_fall_back_safely(client: FlaskClient, query: str) -> None:
    """A bad length or a day without times goes back a step instead of failing."""
    page = html(client, f"/book/?{query}")

    assert "What time on" not in page


def test_details_for_an_unavailable_time_go_back_to_the_times(client: FlaskClient) -> None:
    """A time that's taken (or too soon) can't reach the details form."""
    response = client.get("/book/details?length=30&start=2031-06-28T10:00:00%2B00:00")

    assert response.status_code == 302
    assert response.headers["Location"] == "/book/?length=30&date=2031-06-28"


@pytest.mark.parametrize(
    "query",
    [
        "",
        "length=30",
        "length=30&start=2031-07-01T09:00:00",
        "length=7&start=" + START.replace("+", "%2B"),
    ],
)
def test_details_without_a_valid_choice_start_again(client: FlaskClient, query: str) -> None:
    """Missing values, a time without a time zone, or a bad length restart the flow."""
    response = client.get(f"/book/details?{query}")

    assert response.headers["Location"] == "/book/"


# --- the details form -------------------------------------------------------------------


def test_details_form_shows_the_choice_and_every_method(client: FlaskClient) -> None:
    """The form repeats the chosen time and offers phone, Google Meet and Teams."""
    page = html(client, DETAILS)

    assert "30 minutes on" in page
    assert '<select id="method" name="method" required>' in page
    assert '<option value="">Choose how to talk…</option>' in page  # first, so shown first
    for method, label in (
        ("phone", "Phone call"),
        ("google_meet", "Google Meet"),
        ("teams", "Microsoft Teams"),
    ):
        assert f'<option value="{method}">{label}</option>' in page
    assert 'name="csrf_token"' in page


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("name", "This field is required."),
        ("company", "This field is required."),
        ("method", "Choose how you&#39;d like to talk."),
    ],
)
def test_required_details(
    client: FlaskClient, db_session: Session, field: str, message: str
) -> None:
    """Missing required details are explained, and nothing is booked."""
    page = client.post("/book/details", data=details_form(client, **{field: ""})).get_data(
        as_text=True
    )

    assert message in page
    assert booking_count(db_session) == 0


def test_invalid_email_is_explained(client: FlaskClient) -> None:
    """A malformed email gets a clear message."""
    page = client.post("/book/details", data=details_form(client, email="nope")).get_data(
        as_text=True
    )

    assert "Enter a valid email address." in page


def test_message_is_limited_to_1000_characters(client: FlaskClient, db_session: Session) -> None:
    """Longer messages are refused."""
    client.post("/book/details", data=details_form(client, message="x" * 1001))

    assert booking_count(db_session) == 0


def test_details_need_a_csrf_token(client: FlaskClient) -> None:
    """Without the token (as from another site), the form is refused."""
    response = client.post("/book/details", data=details_form(client, csrf_token="forged"))

    assert response.status_code == 400


def test_method_must_be_one_on_offer(client: FlaskClient, db_session: Session) -> None:
    """An invented method value is refused."""
    client.post("/book/details", data=details_form(client, method="carrier_pigeon"))

    assert booking_count(db_session) == 0


# --- when booking is refused ------------------------------------------------------------


def test_time_taken_meanwhile_returns_to_the_times(
    client: FlaskClient, db_session: Session
) -> None:
    """If someone books the time first, the booker is told and sent back to choose again."""
    data = details_form(client)  # form loaded while the time was free
    create_booking(
        db_session,
        BookingRequest(
            starts_at=TUESDAY_TEN,
            length=timedelta(minutes=30),
            method=CallMethod.PHONE,
            name="Other",
            email="other@example.com",
            company="Other",
        ),
        now=NOW,
    )

    response = client.post("/book/details", data=data)

    assert response.headers["Location"] == "/book/?length=30&date=2031-07-01"
    assert "no longer available" in html(client, "/book/?length=30&date=2031-07-01")


def test_too_many_upcoming_calls_stays_on_the_form(
    client: FlaskClient, db_session: Session
) -> None:
    """The 4th upcoming call for an email is refused with an explanation."""
    for hour in (10, 12, 14):
        create_booking(
            db_session,
            BookingRequest(
                starts_at=TUESDAY_TEN + timedelta(days=1, hours=hour - 10),
                length=timedelta(minutes=30),
                method=CallMethod.PHONE,
                name="Ada",
                email="ada@example.com",
                company="X",
            ),
            now=NOW,
        )

    page = client.post("/book/details", data=details_form(client)).get_data(as_text=True)

    assert "already have 3 upcoming calls" in page
    assert '<form method="post"' in page


# --- the confirmation page --------------------------------------------------------------


def test_confirmation_needs_a_booking_in_this_session(client: FlaskClient) -> None:
    """Visiting the confirmation page directly goes to the start."""
    response = client.get("/book/confirmed")

    assert response.headers["Location"] == "/book/"


def test_other_visitors_cant_see_a_confirmation(app: Flask, client: FlaskClient) -> None:
    """The confirmation is tied to the booker's own session."""
    client.post("/book/details", data=details_form(client))
    stranger = app.test_client()

    assert stranger.get("/book/confirmed").headers["Location"] == "/book/"


def test_booking_pages_are_not_cached(client: FlaskClient) -> None:
    """Availability changes constantly, and later steps show personal details."""
    assert client.get("/book/").headers["Cache-Control"] == "no-store"


# --- configuration and navigation -------------------------------------------------------


def _client(
    database_url: str, database: Database, *, phone: str | None, invite: str | None
) -> FlaskClient:
    """A client for an app with only some contact settings filled in."""
    settings = Settings(
        environment=Environment.TESTING,
        secret_key="test",
        database_url=database_url,
        owner_phone=phone,
        invite_email=invite,
    )
    return create_app(settings, database=database).test_client()


def test_only_configured_methods_are_offered(database_url: str, database: Database) -> None:
    """Without an invite address, only "Phone call" is offered."""
    client = _client(database_url, database, phone="+44 7700 900123", invite=None)

    page = html(client, DETAILS)

    assert "Phone call" in page
    assert "Google Meet" not in page


def test_booking_is_closed_without_any_contact_method(
    database_url: str, database: Database
) -> None:
    """With neither a phone number nor an invite address, booking is closed."""
    client = _client(database_url, database, phone=None, invite=None)

    # Text written directly in a template isn't escaped, so the apostrophe stays as is.
    assert "Booking isn't open at the moment." in html(client, "/book/?length=30")
    assert client.get(DETAILS).headers["Location"] == "/book/"


def test_book_a_call_is_in_the_navigation_and_on_the_home_page(client: FlaskClient) -> None:
    """Visitors can reach booking from every page, and from the home page's buttons."""
    home = html(client, "/")

    assert re.search(r'href="/book/"[^>]*>Book a call</a>', home)
    assert 'aria-current="page">Book a call</a>' in html(client, "/book/")
