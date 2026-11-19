"""The owner's availability: weekly hours, blocked dates, and the windows on a day.

Weekly hours and blocked dates are stored in London time (see rules.OWNER_TZ).
windows_on() turns them into exact UTC moments for one date, which is what the
open-times calculation (CH-023) and the booking checks work with.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_hub.booking.models import AvailabilityWindow, BlockedDate
from career_hub.booking.rules import OWNER_TZ

# One weekday's hours: (starts, ends) in London time, e.g. (time(10), time(18)).
type Hours = tuple[time, time]


class AvailabilityError(Exception):
    """A change to availability was refused; the message is safe to show the owner."""


# frozen: a window can't be changed after it's made; slots: smaller objects.
@dataclass(frozen=True, slots=True)
class TimeWindow:
    """A stretch of bookable time on one date, as exact UTC moments."""

    starts_at: datetime
    ends_at: datetime


def weekly_hours(session: Session) -> dict[int, Hours]:
    """The hours for each available weekday: {0: (10:00, 18:00), …}. Missing = unavailable."""
    windows = session.scalars(select(AvailabilityWindow))
    # A dict comprehension: {key: value for item in items} builds a dict in one step.
    return {window.weekday: (window.starts, window.ends) for window in windows}


def set_weekly_hours(session: Session, hours: Mapping[int, Hours]) -> None:
    """Replace the weekly hours. Weekdays left out of `hours` become unavailable."""
    for weekday, (starts, ends) in hours.items():
        # A chained comparison: 0 <= x <= 6 means x is between 0 (Monday) and 6 (Sunday).
        if not 0 <= weekday <= 6:
            msg = f"Unknown weekday {weekday}"
            raise AvailabilityError(msg)
        if starts >= ends:
            msg = "Each day's end time must be after its start time."
            raise AvailabilityError(msg)
        if starts.minute % 15 or ends.minute % 15 or starts.second or ends.second:
            msg = "Times must be on the quarter hour, such as 10:00 or 17:45."
            raise AvailabilityError(msg)

    # Delete every row, then insert the new ones, in one transaction: other
    # requests see either the old hours or the new ones, never a mix.
    session.execute(delete(AvailabilityWindow))
    session.add_all(
        AvailabilityWindow(weekday=weekday, starts=starts, ends=ends)
        for weekday, (starts, ends) in sorted(hours.items())
    )
    session.commit()


def today_in_london(now: datetime | None = None) -> date:
    """Today's date in London. `now` (UTC) can be passed in to make tests repeatable."""
    # .astimezone() converts a moment to another time zone; .date() drops the time.
    return (now or datetime.now(UTC)).astimezone(OWNER_TZ).date()


def upcoming_blocked_dates(session: Session, *, today: date) -> list[BlockedDate]:
    """Blocked dates from `today` onwards, earliest first."""
    query = select(BlockedDate).where(BlockedDate.day >= today).order_by(BlockedDate.day)
    # .scalars() gives the BlockedDate objects; list() collects them all.
    return list(session.scalars(query))


def block_date(session: Session, day: date, reason: str | None, *, today: date) -> BlockedDate:
    """Block a whole London date. Past dates and dates already blocked are refused."""
    if day < today:
        msg = "That date has already passed."
        raise AvailabilityError(msg)
    blocked = BlockedDate(day=day, reason=reason or None)  # empty text -> no reason
    session.add(blocked)
    try:
        session.commit()
    except IntegrityError:
        # The unique constraint on `day` fired: undo, then explain.
        session.rollback()
        # {day:%A} formats the date as its weekday name ("Monday"); day.day is the
        # day of the month without a leading zero.
        msg = f"{day:%A} {day.day} {day:%B %Y} is already blocked."
        raise AvailabilityError(msg) from None
    return blocked


def unblock_date(session: Session, blocked_id: int) -> None:
    """Remove a blocked date. Removing one that's already gone does nothing."""
    session.execute(delete(BlockedDate).where(BlockedDate.id == blocked_id))
    session.commit()


def windows_on(session: Session, day: date) -> list[TimeWindow]:
    """The bookable windows on one London date, as UTC moments. Empty if unavailable."""
    return windows_between(session, day, day)


def windows_between(session: Session, first: date, last: date) -> list[TimeWindow]:
    """The bookable windows on every London date from `first` to `last`, earliest first.

    Reads the weekly hours and the blocked dates once, then works out each date
    with the pure function windows_for().
    """
    hours = weekly_hours(session)
    # A set comprehension: {expression for item in items} builds a set (fast `in` checks).
    blocked = {
        b.day
        for b in session.scalars(select(BlockedDate).where(BlockedDate.day.between(first, last)))
    }
    windows: list[TimeWindow] = []
    day = first
    while day <= last:
        # .extend() adds every item of another list to this one.
        windows.extend(windows_for(day, hours, blocked))
        day += timedelta(days=1)
    return windows


def windows_for(
    day: date, hours: Mapping[int, Hours], blocked: Collection[date]
) -> list[TimeWindow]:
    """The windows on a London date, from weekly hours and blocked dates (no database).

    A date is unavailable when it's blocked or its weekday has no hours.
    Converting through London time handles summer time: 10:00 is 09:00 UTC
    in July (BST) and 10:00 UTC in January (GMT).
    """
    day_hours = hours.get(day.weekday())
    if day in blocked or day_hours is None:
        return []
    starts, ends = day_hours
    return [TimeWindow(starts_at=_london_to_utc(day, starts), ends_at=_london_to_utc(day, ends))]


def _london_to_utc(day: date, at: time) -> datetime:
    """The UTC moment of a London date and time."""
    # datetime.combine joins a date and a time; tzinfo says it's London time.
    return datetime.combine(day, at, tzinfo=OWNER_TZ).astimezone(UTC)
