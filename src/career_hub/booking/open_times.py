"""Which start times can be booked (the rules in docs/booking.md, section 2).

open_start_times() is a pure function: it takes everything it needs as
arguments and touches no database, clock or settings. That makes it easy to
test exhaustively (see tests/test_open_times.py). find_open_times() gathers
those arguments from the database and the clock, then calls it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from career_hub.booking.availability import TimeWindow, windows_between
from career_hub.booking.models import Booking, BookingStatus
from career_hub.booking.rules import (
    BOOKING_HORIZON,
    CALL_LENGTHS,
    DAILY_MAXIMUM,
    GAP_AFTER_CALL,
    MIN_NOTICE,
    OWNER_TZ,
    SLOT_STEP,
)


def london_date(moment: datetime) -> date:
    """The London date of a moment, e.g. 23:30 UTC in July is the next day in London."""
    return moment.astimezone(OWNER_TZ).date()


def open_start_times(
    *,
    length: timedelta,
    now: datetime,
    windows: Iterable[TimeWindow],
    taken: Iterable[TimeWindow],
    calls_per_day: Mapping[date, int],
) -> Iterator[datetime]:
    """Yield every bookable start time for a call of `length`, earliest first.

    - windows: the owner's available windows (UTC), already without blocked dates.
    - taken: the blocked ranges of confirmed bookings: [start, end + gap).
    - calls_per_day: confirmed calls per London date, for the daily maximum.

    A start time is offered only if the call, plus the gap after it, fits:
    inside a window, on a 15-minute step from the window's start, at least
    MIN_NOTICE after `now`, before `now` + BOOKING_HORIZON, overlapping no
    taken range, on a day with fewer than DAILY_MAXIMUM calls.

    This is a generator: `yield` hands back one start time at a time, so the
    caller can stop early (e.g. after the first few) without computing the rest.
    """
    if length not in CALL_LENGTHS:
        msg = f"Calls last 15 to 90 minutes in 15-minute steps (got {length})"
        raise ValueError(msg)

    earliest = now + MIN_NOTICE
    latest = now + BOOKING_HORIZON
    # sorted(..., key=…): the taken ranges ordered by start, for a simple overlap check.
    busy = sorted(taken, key=lambda t: t.starts_at)

    for window in sorted(windows, key=lambda w: w.starts_at):
        start = window.starts_at
        # The call (not its gap) must end inside the window.
        while start + length <= window.ends_at:
            if (
                earliest <= start < latest
                and calls_per_day.get(london_date(start), 0) < DAILY_MAXIMUM
                and not _overlaps_any(start, start + length + GAP_AFTER_CALL, busy)
            ):
                yield start
            start += SLOT_STEP


def _overlaps_any(starts_at: datetime, ends_at: datetime, busy: Iterable[TimeWindow]) -> bool:
    """True if [starts_at, ends_at) overlaps any busy range.

    Two half-open ranges [a, b) and [c, d) overlap when a < d and c < b, so
    ranges that only touch (b == c) don't overlap, as in PostgreSQL.
    """
    # any() is True as soon as one item of the generator is True.
    return any(starts_at < b.ends_at and b.starts_at < ends_at for b in busy)


def find_open_times(
    session: Session, *, length: timedelta, now: datetime, ignore_id: int | None = None
) -> list[datetime]:
    """Every bookable start time for `length`, from the database and `now` (UTC).

    `ignore_id` leaves one booking out, for moving a call: its current time
    shouldn't block the times around it.
    """
    first_day = london_date(now)
    last_day = london_date(now + BOOKING_HORIZON)

    # Confirmed bookings whose blocked range ends after now: these can clash
    # with new calls and count towards the daily maximum.
    bookings = session.scalars(
        select(Booking).where(
            Booking.status == BookingStatus.CONFIRMED,
            Booking.ends_at + GAP_AFTER_CALL > now,
            Booking.starts_at < now + BOOKING_HORIZON + timedelta(days=1),
            # `!=` with None would match nothing in SQL, so use -1 when there's no id.
            Booking.id != (ignore_id if ignore_id is not None else -1),
        )
    ).all()

    return list(
        open_start_times(
            length=length,
            now=now,
            windows=windows_between(session, first_day, last_day),
            taken=[
                TimeWindow(starts_at=b.starts_at, ends_at=b.ends_at + GAP_AFTER_CALL)
                for b in bookings
            ],
            # Counter counts how many times each value appears: {date: number of calls}.
            calls_per_day=Counter(london_date(b.starts_at) for b in bookings),
        )
    )
