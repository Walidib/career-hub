"""Data retention: removing bookers' details after the call or when it's cancelled,
the `flask bookings remove-personal-data` command, and the privacy notice."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from flask.testing import FlaskClient, FlaskCliRunner
from sqlalchemy.orm import Session

from career_hub import gunicorn_conf
from career_hub.booking import public_views
from career_hub.booking.cli import repeat_forever
from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy
from career_hub.booking.retention import (
    RUN_EVERY,
    remove_booking_details,
    remove_personal_data,
)

MIN = timedelta(minutes=1)
NOW = datetime(2031, 7, 1, 15, tzinfo=UTC)  # 16:00 London on a Tuesday


def add_booking(
    session: Session,
    ends_at: datetime,
    *,
    cancelled_by: CancelledBy | None = None,
    name: str = "Ada Example",
) -> Booking:
    """A 30-minute booking ending at `ends_at`, saved directly (like an old booking)."""
    booking = Booking(
        method=CallMethod.TEAMS,
        reschedule_count=1,
        name=name,
        email=f"{name.split()[0].lower()}@example.com",
        company="Example Ltd",
        hiring_role="Backend engineer",
        message="Hello",
    )
    booking.set_time(ends_at - 30 * MIN, ends_at)
    if cancelled_by:
        booking.status = BookingStatus.CANCELLED
        booking.cancelled_by = cancelled_by
        booking.cancel_reason = "Something came up."
    session.add(booking)
    session.commit()
    return booking


def details_removed(booking: Booking) -> bool:
    """True if every personal field is empty and the removal time is recorded."""
    personal = (booking.name, booking.email, booking.company, booking.hiring_role, booking.message)
    return booking.anonymised_at is not None and all(value is None for value in personal)


# --- the removal ------------------------------------------------------------------------


def test_removes_details_30_minutes_after_the_end_and_from_cancelled_calls(
    db_session: Session,
) -> None:
    """The done-when check: due bookings are cleared; recent and upcoming ones aren't."""
    ended_long_ago = add_booking(db_session, NOW - 3 * 60 * MIN, name="Ada Example")
    ended_an_hour_ago = add_booking(db_session, NOW - 60 * MIN, name="Grace Hopper")
    ended_15_ago = add_booking(db_session, NOW - 15 * MIN, name="Alan Turing")
    upcoming = add_booking(db_session, NOW + 60 * MIN, name="Edsger Dijkstra")
    cancelled = add_booking(
        db_session, NOW + 7 * 24 * 60 * MIN, cancelled_by=CancelledBy.BOOKER, name="Ken Thompson"
    )

    cleared = remove_personal_data(db_session, now=NOW)

    # db_session.refresh reloads each booking from the database.
    for booking in (ended_long_ago, ended_an_hour_ago, ended_15_ago, upcoming, cancelled):
        db_session.refresh(booking)
    assert cleared == 3
    assert details_removed(ended_long_ago)
    assert details_removed(ended_an_hour_ago)
    assert details_removed(cancelled)
    assert ended_an_hour_ago.anonymised_at == NOW
    assert ended_15_ago.email == "alan@example.com"  # still within the 30 minutes
    assert upcoming.email == "edsger@example.com"


def test_the_30_minutes_are_counted_from_the_scheduled_end(db_session: Session) -> None:
    """29 minutes after the end, the details stay; at 30 minutes, they go."""
    booking = add_booking(db_session, NOW)

    assert remove_personal_data(db_session, now=NOW + 29 * MIN) == 0
    assert remove_personal_data(db_session, now=NOW + 30 * MIN) == 1
    db_session.refresh(booking)
    assert details_removed(booking)


def test_keeps_the_anonymous_fields(db_session: Session) -> None:
    """The done-when check: time, length, method, status, who cancelled and the reason stay."""
    booking = add_booking(db_session, NOW - 60 * MIN, cancelled_by=CancelledBy.OWNER)
    starts_at, ends_at = booking.starts_at, booking.ends_at

    remove_personal_data(db_session, now=NOW)

    db_session.refresh(booking)
    assert (booking.starts_at, booking.ends_at) == (starts_at, ends_at)
    assert booking.method is CallMethod.TEAMS
    assert booking.status is BookingStatus.CANCELLED
    assert booking.cancelled_by is CancelledBy.OWNER
    assert booking.cancel_reason == "Something came up."
    assert booking.reschedule_count == 1


def test_running_again_changes_nothing(db_session: Session) -> None:
    """Already-cleared bookings are skipped, so their removal time stays the same."""
    booking = add_booking(db_session, NOW - 60 * MIN)
    remove_personal_data(db_session, now=NOW)

    assert remove_personal_data(db_session, now=NOW + RUN_EVERY) == 0
    db_session.refresh(booking)
    assert booking.anonymised_at == NOW


def test_one_booking_can_be_cleared_straight_away(db_session: Session) -> None:
    """remove_booking_details clears one booking now (used right after a cancellation)."""
    booking = add_booking(db_session, NOW + 60 * MIN, cancelled_by=CancelledBy.BOOKER)

    remove_booking_details(db_session, booking, now=NOW)
    remove_booking_details(db_session, booking, now=NOW + MIN)  # a second call does nothing

    db_session.refresh(booking)
    assert details_removed(booking)
    assert booking.anonymised_at == NOW


# --- the command ------------------------------------------------------------------------


def test_command_removes_due_details(runner: FlaskCliRunner, db_session: Session) -> None:
    """`flask bookings remove-personal-data` runs once and reports the count."""
    # The command uses the real clock, so use a booking that ended in 2020.
    booking = add_booking(db_session, datetime(2020, 1, 7, 12, tzinfo=UTC))

    result = runner.invoke(args=["bookings", "remove-personal-data"])

    assert result.exit_code == 0, result.output
    assert "Removed personal data from 1 booking(s)." in result.output
    db_session.refresh(booking)
    assert details_removed(booking)


class StopLoopError(Exception):
    """Raised by the fake sleep to end the otherwise endless loop."""


def stop_after(runs: int) -> tuple[list[float], Callable[[float], None]]:
    """A fake sleep that records each wait and stops the loop after `runs` of them."""
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) >= runs:
            raise StopLoopError

    return waits, sleep


def test_repeat_runs_every_15_minutes(app: Flask) -> None:
    """--repeat runs the task, waits 15 minutes, and runs it again."""
    runs: list[int] = []
    waits, sleep = stop_after(3)

    with app.app_context(), pytest.raises(StopLoopError):
        repeat_forever(lambda: runs.append(1), sleep=sleep)

    assert len(runs) == 3
    assert waits == [900.0, 900.0, 900.0]


def test_repeat_carries_on_after_an_error(app: Flask, caplog: pytest.LogCaptureFixture) -> None:
    """A failed run (such as the database being down) is logged, and the next run happens."""
    runs: list[int] = []

    def flaky() -> None:
        runs.append(1)
        if len(runs) == 1:
            msg = "database unreachable"
            raise ConnectionError(msg)

    _, sleep = stop_after(2)
    with app.app_context(), caplog.at_level(logging.ERROR), pytest.raises(StopLoopError):
        repeat_forever(flaky, sleep=sleep)

    assert len(runs) == 2
    assert "The data-retention job failed" in caplog.text


def test_command_repeat_flag_starts_the_loop(
    runner: FlaskCliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The --repeat flag keeps the command running (stopped here by the fake sleep)."""
    _, sleep = stop_after(1)
    # Replace time.sleep (which the command uses to wait) for this test only.
    monkeypatch.setattr("time.sleep", sleep)

    result = runner.invoke(args=["bookings", "remove-personal-data", "--repeat"])

    assert isinstance(result.exception, StopLoopError)
    assert "Removed personal data from 0 booking(s)." in result.output


# --- the privacy notice and logs -------------------------------------------------------


def test_booking_form_has_the_privacy_notice(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The details form says what is collected, why, and when it's deleted."""
    monkeypatch.setattr(public_views, "utc_now", lambda: datetime(2031, 6, 28, 9, tzinfo=UTC))
    start = datetime(2031, 7, 1, 9, tzinfo=UTC).isoformat().replace("+", "%2B")

    html = client.get(f"/book/details?length=30&start={start}").get_data(as_text=True)

    assert 'aria-labelledby="privacy-heading"' in html
    assert "deleted 30 minutes after the call ends, or as soon as it's cancelled" in html
    assert "kept no longer than a day" in html


def test_access_log_leaves_out_ip_addresses() -> None:
    """The server's request log has no %(h)s (the visitor's address) placeholder."""
    assert "%(h)s" not in gunicorn_conf.access_log_format
    assert '"%(r)s" %(s)s' in gunicorn_conf.access_log_format
