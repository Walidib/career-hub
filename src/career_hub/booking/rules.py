"""The booking rules from docs/booking.md, as named constants.

Every booking task reads its numbers from here, so a rule changes in one place.
"""

from datetime import timedelta

# ZoneInfo looks up a time zone, including its summer-time changes, from the
# IANA time zone database ("Europe/London" switches between GMT and BST).
from zoneinfo import ZoneInfo

# The owner's time zone: weekly hours and blocked dates are in London time.
OWNER_TZ = ZoneInfo("Europe/London")

# Calls start every 15 minutes, and last 15 to 90 minutes in 15-minute steps.
SLOT_STEP = timedelta(minutes=15)
# range(15, 91, 15) counts 15, 30 … 90; the tuple() keeps them in a fixed tuple.
CALL_LENGTHS = tuple(timedelta(minutes=m) for m in range(15, 91, 15))

GAP_AFTER_CALL = timedelta(minutes=15)  # free time after every call
MIN_NOTICE = timedelta(hours=2)  # a call starts at least this long after booking
BOOKING_HORIZON = timedelta(weeks=4)  # how far ahead calls can be booked
DAILY_MAXIMUM = 5  # confirmed calls per London date
MAX_UPCOMING_PER_EMAIL = 3  # upcoming confirmed calls per booker email

RESCHEDULE_CUTOFF = timedelta(minutes=15)  # no rescheduling closer than this
MAX_RESCHEDULES = 2
DATA_REMOVAL_DELAY = timedelta(minutes=30)  # after a call's scheduled end

# Monday to Friday, 10:00-18:00: the hours seeded by the first migration.
# Weekday numbers follow Python's date.weekday(): Monday is 0, Sunday is 6.
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
