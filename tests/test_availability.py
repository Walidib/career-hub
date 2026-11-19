"""Weekly hours, blocked dates, the windows on a date, and the owner's availability page."""

from datetime import UTC, date, datetime, time

import pytest
from flask.testing import FlaskClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_hub.booking.availability import (
    AvailabilityError,
    TimeWindow,
    block_date,
    set_weekly_hours,
    today_in_london,
    unblock_date,
    upcoming_blocked_dates,
    weekly_hours,
    windows_on,
)
from career_hub.booking.models import AvailabilityWindow, BlockedDate
from tests.conftest import csrf_token

TEN_TO_SIX = (time(10), time(18))
SUMMER_MONDAY = date(2030, 7, 1)  # British Summer Time: London is UTC+1
WINTER_MONDAY = date(2030, 1, 7)  # Greenwich Mean Time: London is UTC+0
TODAY = date(2030, 6, 1)
PAGE = "/owner/availability/"


def utc(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    """A UTC datetime, e.g. utc(2030, 7, 1, 9) for 1 July 2030 09:00 UTC."""
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


# --- the seeded hours and the database rules -----------------------------------


def test_migration_seeds_monday_to_friday_ten_to_six(db_session: Session) -> None:
    """A fresh database offers Monday to Friday, 10:00-18:00, and no weekends."""
    assert weekly_hours(db_session) == dict.fromkeys(range(5), TEN_TO_SIX)


@pytest.mark.parametrize(
    ("weekday", "starts", "ends", "constraint"),
    [
        (7, time(10), time(18), "weekday_range"),
        (5, time(18), time(10), "starts_before_ends"),
        (5, time(10, 10), time(18), "starts_on_quarter_hour"),
        (5, time(10), time(18, 5), "ends_on_quarter_hour"),
    ],
)
def test_database_rejects_invalid_hours(
    db_session: Session, weekday: int, starts: time, ends: time, constraint: str
) -> None:
    """Check constraints stop bad rows, even if application code is bypassed."""
    db_session.add(AvailabilityWindow(weekday=weekday, starts=starts, ends=ends))

    with pytest.raises(IntegrityError, match=constraint):
        db_session.flush()


def test_one_window_per_weekday(db_session: Session) -> None:
    """A weekday can't have two rows (Monday already has the seeded one)."""
    db_session.add(AvailabilityWindow(weekday=0, starts=time(8), ends=time(9)))

    with pytest.raises(IntegrityError, match="uq_availability_window_weekday"):
        db_session.flush()


# --- weekly hours ---------------------------------------------------------------


def test_set_weekly_hours_replaces_everything(db_session: Session) -> None:
    """Days left out become unavailable; new days are added."""
    set_weekly_hours(db_session, {1: (time(9), time(12)), 5: (time(10), time(14))})

    assert weekly_hours(db_session) == {1: (time(9), time(12)), 5: (time(10), time(14))}


@pytest.mark.parametrize(
    ("hours", "message"),
    [
        ({0: (time(12), time(9))}, "end time must be after"),
        ({0: (time(9, 20), time(12))}, "quarter hour"),
        ({9: TEN_TO_SIX}, "Unknown weekday"),
    ],
)
def test_set_weekly_hours_validates(
    db_session: Session, hours: dict[int, tuple[time, time]], message: str
) -> None:
    """Bad hours are refused with a clear message, and nothing changes."""
    with pytest.raises(AvailabilityError, match=message):
        set_weekly_hours(db_session, hours)

    assert weekly_hours(db_session) == dict.fromkeys(range(5), TEN_TO_SIX)


# --- blocked dates ----------------------------------------------------------------


def test_block_and_unblock_a_date(db_session: Session) -> None:
    """A blocked date is listed; unblocking removes it."""
    blocked = block_date(db_session, SUMMER_MONDAY, "Holiday", today=TODAY)

    assert [b.day for b in upcoming_blocked_dates(db_session, today=TODAY)] == [SUMMER_MONDAY]
    assert blocked.reason == "Holiday"

    unblock_date(db_session, blocked.id)
    assert upcoming_blocked_dates(db_session, today=TODAY) == []


def test_empty_reason_is_stored_as_none(db_session: Session) -> None:
    """An empty reason means "no reason", not an empty string."""
    assert block_date(db_session, SUMMER_MONDAY, "", today=TODAY).reason is None


def test_past_dates_cant_be_blocked(db_session: Session) -> None:
    """Blocking a date before today is refused."""
    with pytest.raises(AvailabilityError, match="already passed"):
        block_date(db_session, date(2030, 5, 31), None, today=TODAY)


def test_a_date_cant_be_blocked_twice(db_session: Session) -> None:
    """Blocking the same date again gives a clear message, not a database error."""
    block_date(db_session, SUMMER_MONDAY, None, today=TODAY)

    with pytest.raises(AvailabilityError, match="Monday 1 July 2030 is already blocked"):
        block_date(db_session, SUMMER_MONDAY, None, today=TODAY)


def test_past_blocked_dates_are_not_listed(db_session: Session) -> None:
    """Only blocked dates from today onwards appear."""
    db_session.add(BlockedDate(day=date(2030, 5, 1)))
    db_session.commit()

    assert upcoming_blocked_dates(db_session, today=TODAY) == []


def test_unblocking_a_missing_date_does_nothing(db_session: Session) -> None:
    """Removing a date that's already gone (e.g. a double click) isn't an error."""
    unblock_date(db_session, 999_999)


# --- the windows on a date -------------------------------------------------------


def test_summer_hours_are_converted_to_utc(db_session: Session) -> None:
    """10:00-18:00 London in July (BST) is 09:00-17:00 UTC."""
    assert windows_on(db_session, SUMMER_MONDAY) == [
        TimeWindow(starts_at=utc(2030, 7, 1, 9), ends_at=utc(2030, 7, 1, 17))
    ]


def test_winter_hours_are_converted_to_utc(db_session: Session) -> None:
    """10:00-18:00 London in January (GMT) is 10:00-18:00 UTC."""
    assert windows_on(db_session, WINTER_MONDAY) == [
        TimeWindow(starts_at=utc(2030, 1, 7, 10), ends_at=utc(2030, 1, 7, 18))
    ]


def test_blocked_date_offers_no_times(db_session: Session) -> None:
    """The done-when check: a blocked weekday has no windows at all."""
    block_date(db_session, SUMMER_MONDAY, None, today=TODAY)

    assert windows_on(db_session, SUMMER_MONDAY) == []


def test_weekends_offer_no_times(db_session: Session) -> None:
    """Saturday and Sunday have no hours by default."""
    assert windows_on(db_session, date(2030, 7, 6)) == []
    assert windows_on(db_session, date(2030, 7, 7)) == []


def test_today_in_london_uses_london_midnight() -> None:
    """At 23:30 UTC in summer it's already the next day in London."""
    assert today_in_london(utc(2030, 7, 1, 23, 30)) == date(2030, 7, 2)
    assert today_in_london(utc(2030, 1, 7, 23, 30)) == date(2030, 1, 7)


# --- the owner's page ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", PAGE), ("post", PAGE + "hours"), ("post", PAGE + "blocked")],
)
def test_visitors_are_sent_to_sign_in(client: FlaskClient, method: str, path: str) -> None:
    """Every availability route needs the owner to be signed in."""
    response = getattr(client, method)(path)

    assert response.status_code == 302
    assert response.headers["Location"].startswith("/sign-in")


def test_page_shows_the_current_hours(owner_client: FlaskClient) -> None:
    """Monday is ticked with 10:00-18:00; Saturday isn't ticked."""
    response = owner_client.get(PAGE)
    html = response.get_data(as_text=True)

    assert response.headers["Cache-Control"] == "no-store"
    assert 'aria-label="Monday available" checked id="days-0-available"' in html
    assert 'name="days-0-starts" step="900" type="time" value="10:00"' in html
    assert 'aria-label="Saturday available" id="days-5-available"' in html  # not checked


def hours_form(client: FlaskClient, hours: dict[int, tuple[str, str]]) -> dict[str, str]:
    """Form data for the weekly hours form: ticked days with their times, plus a CSRF token."""
    data = {"csrf_token": csrf_token(client, PAGE)}
    for weekday in range(7):
        starts, ends = hours.get(weekday, ("10:00", "18:00"))
        data[f"days-{weekday}-starts"] = starts
        data[f"days-{weekday}-ends"] = ends
        if weekday in hours:
            data[f"days-{weekday}-available"] = "y"
    return data


def test_owner_changes_the_weekly_hours(owner_client: FlaskClient, db_session: Session) -> None:
    """The done-when check: saving the form changes the hours, including a new Saturday."""
    data = hours_form(owner_client, {0: ("09:00", "17:30"), 5: ("10:00", "13:00")})

    response = owner_client.post(PAGE + "hours", data=data)

    assert response.status_code == 302
    assert weekly_hours(db_session) == {0: (time(9), time(17, 30)), 5: (time(10), time(13))}


def test_invalid_hours_show_an_error_and_save_nothing(
    owner_client: FlaskClient, db_session: Session
) -> None:
    """An end before the start is explained, per day, and nothing is saved."""
    data = hours_form(owner_client, {2: ("16:00", "11:00")})

    html = owner_client.post(PAGE + "hours", data=data).get_data(as_text=True)

    assert "Wednesday: the end time must be after the start time." in html
    assert weekly_hours(db_session) == dict.fromkeys(range(5), TEN_TO_SIX)


def test_owner_blocks_and_unblocks_a_date(owner_client: FlaskClient, db_session: Session) -> None:
    """The done-when check: blocking a date from the page removes its times."""
    day = date(today_in_london().year + 1, 7, 1)
    token = csrf_token(owner_client, PAGE)

    response = owner_client.post(
        PAGE + "blocked", data={"csrf_token": token, "day": day.isoformat(), "reason": "Away"}
    )

    assert response.status_code == 302
    assert windows_on(db_session, day) == []
    blocked = upcoming_blocked_dates(db_session, today=today_in_london())
    html = owner_client.get(PAGE).get_data(as_text=True)
    assert "· Away" in html

    owner_client.post(f"{PAGE}blocked/{blocked[0].id}/remove", data={"csrf_token": token})
    assert upcoming_blocked_dates(db_session, today=today_in_london()) == []


def test_blocking_a_past_date_shows_an_error(owner_client: FlaskClient) -> None:
    """The form explains why a past date can't be blocked."""
    token = csrf_token(owner_client, PAGE)

    html = owner_client.post(
        PAGE + "blocked", data={"csrf_token": token, "day": "2020-01-01"}
    ).get_data(as_text=True)

    assert "That date has already passed." in html


def test_missing_date_shows_a_field_error(owner_client: FlaskClient) -> None:
    """Submitting without a date asks for one."""
    token = csrf_token(owner_client, PAGE)

    html = owner_client.post(PAGE + "blocked", data={"csrf_token": token}).get_data(as_text=True)

    assert "Choose a date." in html


@pytest.mark.parametrize("path", ["hours", "blocked", "blocked/1/remove"])
def test_forms_without_csrf_token_are_rejected(owner_client: FlaskClient, path: str) -> None:
    """Every availability form needs its CSRF token."""
    response = owner_client.post(PAGE + path, data={})

    assert response.status_code == 400


def test_dashboard_links_to_availability(owner_client: FlaskClient) -> None:
    """The owner reaches the page from the dashboard."""
    assert f'href="{PAGE}"' in owner_client.get("/owner/").get_data(as_text=True)
