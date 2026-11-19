"""Bookable start times: worked examples, property tests (Hypothesis) and the database wrapper."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

import pytest

# Hypothesis generates many random inputs from "strategies" (st.…) and runs the
# test with each one; when a test fails it shrinks the input to the simplest
# example that still fails.
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.orm import Session

from career_hub.booking.availability import TimeWindow, windows_for
from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy
from career_hub.booking.open_times import find_open_times, london_date, open_start_times
from career_hub.booking.rules import (
    BOOKING_HORIZON,
    CALL_LENGTHS,
    DAILY_MAXIMUM,
    GAP_AFTER_CALL,
    MIN_NOTICE,
    OWNER_TZ,
    SLOT_STEP,
)

MIN = timedelta(minutes=1)
TEN_TO_SIX = {weekday: (time(10), time(18)) for weekday in range(5)}
SUMMER_MONDAY = date(2030, 7, 1)  # London is UTC+1
SUNDAY_NOON = datetime(2030, 6, 30, 12, tzinfo=UTC)


def utc(day: date, hour: int, minute: int = 0) -> datetime:
    """A UTC moment on `day`."""
    return datetime.combine(day, time(hour, minute), tzinfo=UTC)


def monday_times(
    length_minutes: int = 30,
    *,
    now: datetime = SUNDAY_NOON,
    taken: list[TimeWindow] | None = None,
    calls: int = 0,
) -> list[datetime]:
    """Open times on SUMMER_MONDAY (10:00-18:00 London = 09:00-17:00 UTC)."""
    return list(
        open_start_times(
            length=length_minutes * MIN,
            now=now,
            windows=windows_for(SUMMER_MONDAY, TEN_TO_SIX, set()),
            taken=taken or [],
            calls_per_day={SUMMER_MONDAY: calls},
        )
    )


def call(day: date, hour: int, minute: int, length_minutes: int) -> TimeWindow:
    """The blocked range of a confirmed call: [start, end + gap)."""
    start = utc(day, hour, minute)
    return TimeWindow(starts_at=start, ends_at=start + length_minutes * MIN + GAP_AFTER_CALL)


# --- worked examples ------------------------------------------------------------------


def test_a_free_day_offers_every_quarter_hour() -> None:
    """09:00 to 16:30 UTC for a 30-minute call: 31 start times, 15 minutes apart."""
    times = monday_times()

    assert times[0] == utc(SUMMER_MONDAY, 9)
    assert times[-1] == utc(SUMMER_MONDAY, 16, 30)
    assert len(times) == 31


def test_longest_call_must_end_by_the_window_end() -> None:
    """A 90-minute call can start at 16:30 London (15:30 UTC) at the latest."""
    assert monday_times(90)[-1] == utc(SUMMER_MONDAY, 15, 30)


def test_a_booking_blocks_its_time_and_gap() -> None:
    """A call at 10:00-10:30 UTC (blocked until 10:45) rules out 30-minute starts 09:30-10:30."""
    times = monday_times(taken=[call(SUMMER_MONDAY, 10, 0, 30)])

    for blocked in ("09:30", "09:45", "10:00", "10:15", "10:30"):
        assert utc(SUMMER_MONDAY, *map(int, blocked.split(":"))) not in times
    assert utc(SUMMER_MONDAY, 9, 15) in times  # ends at 09:45 + gap = 10:00: touches only
    assert utc(SUMMER_MONDAY, 10, 45) in times  # starts as the gap ends


def test_two_hours_notice() -> None:
    """At 08:30 UTC on the day, the first offer is 10:30 UTC."""
    times = monday_times(now=utc(SUMMER_MONDAY, 8, 30))

    assert times[0] == utc(SUMMER_MONDAY, 10, 30)


def test_booking_late_in_the_evening_for_the_next_morning() -> None:
    """At 23:00 London on Sunday, Monday's 10:00 London start is offered."""
    sunday_11pm_london = datetime(2030, 6, 30, 23, tzinfo=OWNER_TZ)

    assert monday_times(now=sunday_11pm_london)[0] == utc(SUMMER_MONDAY, 9)


def test_daily_maximum() -> None:
    """With 5 calls already that day nothing is offered; with 4 there still is."""
    assert monday_times(calls=DAILY_MAXIMUM) == []
    assert monday_times(calls=DAILY_MAXIMUM - 1) != []


def test_nothing_beyond_four_weeks() -> None:
    """A day more than 4 weeks after now has no offers."""
    far_now = utc(SUMMER_MONDAY, 12) - BOOKING_HORIZON - timedelta(days=1)

    assert monday_times(now=far_now) == []


@pytest.mark.parametrize("minutes", [0, 10, 20, 105, 120])
def test_unsupported_lengths_are_refused(minutes: int) -> None:
    """Only 15-90 minutes in 15-minute steps."""
    with pytest.raises(ValueError, match="15 to 90 minutes"):
        monday_times(minutes)


def test_results_come_one_at_a_time() -> None:
    """It's a generator: next() gets the first time without working out the rest."""
    times = open_start_times(
        length=30 * MIN,
        now=SUNDAY_NOON,
        windows=windows_for(SUMMER_MONDAY, TEN_TO_SIX, set()),
        taken=[],
        calls_per_day={},
    )

    assert next(times) == utc(SUMMER_MONDAY, 9)


@pytest.mark.parametrize(
    ("day", "utc_hour"),
    [
        (date(2030, 3, 29), 10),  # Friday before the clocks go forward: GMT
        (date(2030, 4, 1), 9),  # Monday after: BST
        (date(2030, 10, 25), 9),  # Friday before the clocks go back: BST
        (date(2030, 10, 28), 10),  # Monday after: GMT
    ],
)
def test_ten_am_london_across_summer_time_changes(day: date, utc_hour: int) -> None:
    """The first offer is always 10:00 London, whatever that is in UTC."""
    times = open_start_times(
        length=30 * MIN,
        now=utc(day, 0) - timedelta(days=1),
        windows=windows_for(day, TEN_TO_SIX, set()),
        taken=[],
        calls_per_day={},
    )

    first = next(times)
    assert first == utc(day, utc_hour)
    assert first.astimezone(OWNER_TZ).time() == time(10)


# --- property tests ---------------------------------------------------------------------

# Dates around both summer-time changes in 2030 (31 March and 27 October).
around_clock_changes = st.one_of(
    st.dates(min_value=date(2030, 3, 15), max_value=date(2030, 4, 10)),
    st.dates(min_value=date(2030, 10, 12), max_value=date(2030, 11, 7)),
)
quarter_hours = st.integers(min_value=0, max_value=95)  # 0 = 00:00, 95 = 23:45


def quarter(index: int) -> time:
    """The time of day for a quarter-hour index: 41 -> 10:15."""
    # divmod(a, b) returns (a // b, a % b): whole hours and the remaining quarters.
    hours, quarters = divmod(index, 4)
    return time(hours, quarters * 15)


@dataclass(frozen=True)
class Scenario:
    """One random week: the inputs to open_start_times()."""

    length: timedelta
    now: datetime
    windows: list[TimeWindow]
    taken: list[TimeWindow]
    calls_per_day: Counter[date]

    def open_times(self) -> Iterator[datetime]:
        """Run open_start_times() on this scenario."""
        return open_start_times(
            length=self.length,
            now=self.now,
            windows=self.windows,
            taken=self.taken,
            calls_per_day=self.calls_per_day,
        )


# @st.composite turns a function into a strategy: `draw` picks a random value
# from another strategy, so one scenario is built from several random parts.
@st.composite
def scenarios(draw: st.DrawFn) -> Scenario:
    """A random week: hours, blocked days, bookings, the current time and a call length."""
    first_day = draw(around_clock_changes)
    days = [first_day + timedelta(days=n) for n in range(32)]

    hours = {}
    for weekday in draw(st.sets(st.integers(0, 6))):
        start, end = sorted(draw(st.lists(quarter_hours, min_size=2, max_size=2, unique=True)))
        hours[weekday] = (quarter(start), quarter(end))
    blocked = draw(st.sets(st.sampled_from(days), max_size=6))

    bookings = []
    for _ in range(draw(st.integers(0, 12))):
        day = draw(st.sampled_from(days))
        booking_start = datetime.combine(day, quarter(draw(quarter_hours)), tzinfo=OWNER_TZ)
        bookings.append((booking_start.astimezone(UTC), draw(st.sampled_from(CALL_LENGTHS))))

    minutes_into_first_days = draw(st.integers(0, 3 * 24 * 60))
    now = datetime.combine(first_day, time(0), tzinfo=OWNER_TZ) + minutes_into_first_days * MIN

    return Scenario(
        length=draw(st.sampled_from(CALL_LENGTHS)),
        now=now.astimezone(UTC),
        windows=[w for d in days for w in windows_for(d, hours, blocked)],
        taken=[
            TimeWindow(starts_at=s, ends_at=s + length + GAP_AFTER_CALL) for s, length in bookings
        ],
        calls_per_day=Counter(london_date(s) for s, _ in bookings),
    )


@settings(max_examples=300, deadline=None)
@given(scenarios())
def test_every_offered_time_follows_every_rule(scenario: Scenario) -> None:
    """Whatever the week looks like, no offered time breaks a rule."""
    times = list(scenario.open_times())
    length, now, windows, taken, calls = (
        scenario.length,
        scenario.now,
        scenario.windows,
        scenario.taken,
        scenario.calls_per_day,
    )

    assert times == sorted(set(times))  # earliest first, no duplicates
    for start in times:
        end = start + length
        assert now + MIN_NOTICE <= start < now + BOOKING_HORIZON
        assert start.astimezone(OWNER_TZ).minute % 15 == 0
        assert any(w.starts_at <= start and end <= w.ends_at for w in windows)
        assert all(not (start < t.ends_at and t.starts_at < end + GAP_AFTER_CALL) for t in taken)
        assert calls[london_date(start)] < DAILY_MAXIMUM


@settings(max_examples=150, deadline=None)
@given(scenarios())
def test_no_bookable_time_is_missed(scenario: Scenario) -> None:
    """The results equal a brute-force check of every quarter hour in the next 4 weeks.

    The brute force is deliberately simple and different from the real code:
    it walks every UTC quarter hour and tests each rule directly.
    """
    length, now, windows, taken, calls = (
        scenario.length,
        scenario.now,
        scenario.windows,
        scenario.taken,
        scenario.calls_per_day,
    )

    expected = []
    # Round now up to the next quarter hour, then step through four weeks.
    candidate = now.replace(minute=0, second=0, microsecond=0)
    while candidate < now:
        candidate += SLOT_STEP
    while candidate < now + BOOKING_HORIZON:
        end = candidate + length
        if (
            candidate >= now + MIN_NOTICE
            and any(w.starts_at <= candidate and end <= w.ends_at for w in windows)
            and not any(candidate < t.ends_at and t.starts_at < end + GAP_AFTER_CALL for t in taken)
            and calls[london_date(candidate)] < DAILY_MAXIMUM
        ):
            expected.append(candidate)
        candidate += SLOT_STEP

    assert list(scenario.open_times()) == expected


# --- the database wrapper -----------------------------------------------------------------


def add_booking(
    session: Session, starts_at: datetime, minutes: int = 30, *, cancelled: bool = False
) -> None:
    """Save a booking directly, as the booking flow will in CH-024."""
    booking = Booking(
        method=CallMethod.PHONE,
        status=BookingStatus.CANCELLED if cancelled else BookingStatus.CONFIRMED,
        cancelled_by=CancelledBy.BOOKER if cancelled else None,
        reschedule_count=0,
        name="Ada",
        email="ada@example.com",
        company="Example",
    )
    booking.set_time(starts_at, starts_at + minutes * MIN)
    session.add(booking)
    session.commit()


def test_database_bookings_and_blocked_dates_are_respected(db_session: Session) -> None:
    """Confirmed bookings remove their times; cancelled ones and other days don't."""
    add_booking(db_session, utc(SUMMER_MONDAY, 10))
    add_booking(db_session, utc(SUMMER_MONDAY, 12), cancelled=True)

    times = find_open_times(db_session, length=30 * MIN, now=SUNDAY_NOON)

    assert utc(SUMMER_MONDAY, 10) not in times
    assert utc(SUMMER_MONDAY, 12) in times  # the cancelled call freed it
    assert utc(SUMMER_MONDAY, 9) in times


def test_database_daily_maximum(db_session: Session) -> None:
    """Five confirmed calls on Monday leave nothing that day, but Tuesday is open."""
    for hour in (9, 10, 11, 12, 13):
        add_booking(db_session, utc(SUMMER_MONDAY, hour))

    days = {london_date(t) for t in find_open_times(db_session, length=30 * MIN, now=SUNDAY_NOON)}

    assert SUMMER_MONDAY not in days
    assert SUMMER_MONDAY + timedelta(days=1) in days


def test_database_offers_only_weekdays_within_four_weeks(db_session: Session) -> None:
    """With the seeded hours, offers fall on Monday-Friday and within the horizon."""
    times = find_open_times(db_session, length=60 * MIN, now=SUNDAY_NOON)

    assert times
    assert {london_date(t).weekday() for t in times} <= {0, 1, 2, 3, 4}
    assert max(times) < SUNDAY_NOON + BOOKING_HORIZON
