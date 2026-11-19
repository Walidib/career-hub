"""Small helpers for showing booking times and lengths in templates."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta

from career_hub.booking.models import CallMethod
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
