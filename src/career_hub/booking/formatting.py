"""Small helpers for showing booking times and lengths in templates."""

# The standard library's calendar module lays out months as weeks of dates.
import calendar
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy
from career_hub.booking.rules import OWNER_TZ

# How each method is named and explained on the booking pages.
METHOD_LABELS = {
    CallMethod.PHONE: "Phone call",
    CallMethod.GOOGLE_MEET: "Google Meet",
    CallMethod.TEAMS: "Microsoft Teams",
}
METHOD_HINTS = {
    CallMethod.PHONE: "You can call me. My number is in your confirmation email.",
    CallMethod.GOOGLE_MEET: "You can send the invite. The address is in your confirmation email.",
    CallMethod.TEAMS: "You can send the invite. The address is in your confirmation email.",
}


# Who cancelled, as the owner sees it: a role or "you", never the booker's name.
CANCELLED_BY_LABELS = {
    CancelledBy.BOOKER: "Cancelled by the recruiter or hiring manager",
    CancelledBy.OWNER: "Cancelled by you",
}


def status_label(booking: Booking) -> str:
    """ "Confirmed", or who cancelled the call, for the owner's pages."""
    # `and`: only look up who cancelled when the booking is cancelled and it's
    # recorded (the database guarantees it is, but the type allows None).
    if booking.status is BookingStatus.CANCELLED and booking.cancelled_by:
        return CANCELLED_BY_LABELS[booking.cancelled_by]
    return "Confirmed"


def in_london(moment: datetime) -> datetime:
    """The same moment, expressed in London time (for strftime in templates)."""
    return moment.astimezone(OWNER_TZ)


def length_label(length: timedelta) -> str:
    """15 minutes -> "15 minutes"; 60 -> "1 hour"; 90 -> "1 hour 30 minutes"."""
    # // is whole-number division; divmod gives (hours, remaining minutes).
    hours, minutes = divmod(int(length.total_seconds()) // 60, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour" + ("s" if hours > 1 else ""))
    if minutes:
        parts.append(f"{minutes} minutes")
    return " ".join(parts)


def by_london_day(times: Iterable[datetime]) -> dict[date, list[datetime]]:
    """Group start times by their London date, keeping their order."""
    # defaultdict(list) creates an empty list the first time a key is used,
    # so .append() works without checking whether the key exists.
    days: defaultdict[date, list[datetime]] = defaultdict(list)
    for moment in times:
        days[in_london(moment).date()].append(moment)
    return dict(days)


# Column headings for the calendar, Monday first: (short name, full name).
WEEKDAY_HEADINGS = tuple((day[:3], day) for day in calendar.day_name)


@dataclass(frozen=True, slots=True)
class CalendarMonth:
    """One month of the booking calendar."""

    title: str  # "November 2026"
    # Each week is 7 cells, Monday first; None is a day from another month.
    weeks: list[list[date | None]]


def calendar_months(first: date, last: date) -> list[CalendarMonth]:
    """The months from `first` to `last`, laid out Monday to Sunday.

    Weeks entirely before `first` or after `last` are left out, so a four-week
    range shows about five rows rather than two full months.
    """
    # firstweekday=0: weeks start on Monday.
    layout = calendar.Calendar(firstweekday=0)
    months = []
    year, month = first.year, first.month
    # Tuples compare item by item, so (2026, 12) <= (2027, 1) is True.
    while (year, month) <= (last.year, last.month):
        weeks = []
        # monthdatescalendar gives full weeks, including days of the
        # neighbouring months at the edges.
        for week in layout.monthdatescalendar(year, month):
            if week[-1] < first or week[0] > last:
                continue
            weeks.append([day if day.month == month else None for day in week])
        months.append(CalendarMonth(title=date(year, month, 1).strftime("%B %Y"), weeks=weeks))
        # Move to the next month, rolling December over into January.
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months
