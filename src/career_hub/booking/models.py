"""Database tables for booking: weekly hours, blocked dates and bookings."""

from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Index,
    SmallInteger,
    String,
    Time,
    func,
    text,
)

# PostgreSQL-only features: TSTZRANGE is a range of time-zone-aware timestamps,
# Range is its Python value, and ExcludeConstraint is an exclusion constraint.
from sqlalchemy.dialects.postgresql import TSTZRANGE, ExcludeConstraint, Range
from sqlalchemy.orm import Mapped, mapped_column

from career_hub.booking.rules import GAP_AFTER_CALL
from career_hub.db import Base

REASON_MAX_LENGTH = 200
NAME_MAX_LENGTH = 200
EMAIL_MAX_LENGTH = 254
COMPANY_MAX_LENGTH = 200
HIRING_ROLE_MAX_LENGTH = 200
MESSAGE_MAX_LENGTH = 1000
CANCEL_REASON_MAX_LENGTH = 1000


class AvailabilityWindow(Base):
    """The hours the owner takes calls on one weekday, in London time.

    One row per available weekday; a weekday with no row has no availability.
    """

    __tablename__ = "availability_window"
    # __table_args__ adds table-level settings. CheckConstraint makes
    # PostgreSQL itself refuse invalid rows, even if application code has a bug.
    # The naming convention in db.py turns each name into "ck_<table>_<name>".
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("starts < ends", name="starts_before_ends"),
        # EXTRACT(MINUTE FROM …) reads the minutes; mod(…, 15) = 0 means :00, :15,
        # :30 or :45. (mod() rather than %, which Alembic escapes as %%.)
        CheckConstraint(
            "mod(EXTRACT(MINUTE FROM starts)::int, 15) = 0 AND EXTRACT(SECOND FROM starts) = 0",
            name="starts_on_quarter_hour",
        ),
        CheckConstraint(
            "mod(EXTRACT(MINUTE FROM ends)::int, 15) = 0 AND EXTRACT(SECOND FROM ends) = 0",
            name="ends_on_quarter_hour",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # unique=True: at most one window per weekday.
    weekday: Mapped[int] = mapped_column(SmallInteger, unique=True)
    # Time() stores a time of day without a date or time zone, e.g. 10:00.
    starts: Mapped[time] = mapped_column(Time())
    ends: Mapped[time] = mapped_column(Time())

    def __repr__(self) -> str:
        """A short description for logs and the debugger."""
        return f"<AvailabilityWindow weekday={self.weekday} {self.starts}-{self.ends}>"


class BlockedDate(Base):
    """A whole London date with no calls, such as a holiday."""

    __tablename__ = "blocked_date"

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, unique=True)
    # Only the owner sees the reason; None means "no reason given".
    reason: Mapped[str | None] = mapped_column(String(REASON_MAX_LENGTH))

    def __repr__(self) -> str:
        """A short description for logs and the debugger."""
        return f"<BlockedDate {self.day}>"


class CallMethod(StrEnum):
    """How the call happens (see docs/booking.md, "How the call happens")."""

    PHONE = "phone"
    GOOGLE_MEET = "google_meet"
    TEAMS = "teams"


class BookingStatus(StrEnum):
    """Confirmed calls block time; cancelled ones don't."""

    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class CancelledBy(StrEnum):
    """Who cancelled: shown as "recruiter or hiring manager" or the owner, never a name."""

    BOOKER = "booker"
    OWNER = "owner"


def _enum_column(enum: type[StrEnum], name: str) -> Enum:
    """Store an enum as text with a CHECK constraint (not a PostgreSQL enum type).

    native_enum=False keeps migrations simple: adding a value later is a
    constraint change, not an ALTER TYPE. values_callable stores the values
    ("google_meet"), not the Python names ("GOOGLE_MEET").
    """
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda members: [member.value for member in members],
    )


# The gap after each call, written for SQL, e.g. "15 minutes".
# // is whole-number division: 900 seconds // 60 = 15.
_GAP_SQL = f"{int(GAP_AFTER_CALL.total_seconds()) // 60} minutes"

# The allowed call lengths in seconds: 15, 30 … 90 minutes.
_LENGTHS_SQL = ", ".join(str(minutes * 60) for minutes in range(15, 91, 15))


class Booking(Base):
    """One call, booked by a recruiter or hiring manager ("the booker").

    The rules are in docs/booking.md. The database enforces as many of them
    as it can, so even buggy code can't store an invalid booking:

    - the exclusion constraint: confirmed calls (with their 15-minute gap) never overlap;
    - check constraints: allowed lengths, quarter-hour starts, the `blocked`
      range matching the call, who cancelled, at most 2 reschedules, and
      personal details present until they are removed after the call.
    """

    __tablename__ = "booking"
    __table_args__ = (
        # EXCLUDE USING gist (blocked WITH &&) WHERE (status = 'confirmed'):
        # no two confirmed rows may have overlapping (&&) `blocked` ranges.
        # A GiST index makes the overlap check fast; PostgreSQL creates it.
        ExcludeConstraint(
            ("blocked", "&&"),
            using="gist",
            where=text("status = 'confirmed'"),
            name="ex_booking_no_overlap",
        ),
        # Lengths: the difference in seconds must be one of 900, 1800 … 5400.
        CheckConstraint(
            f"EXTRACT(EPOCH FROM (ends_at - starts_at))::int IN ({_LENGTHS_SQL})",
            name="allowed_length",
        ),
        # Starts on :00, :15, :30 or :45. London is always a whole number of
        # hours from UTC, so a UTC quarter hour is a London quarter hour too.
        CheckConstraint(
            "mod(EXTRACT(EPOCH FROM starts_at)::bigint, 900) = 0",
            name="starts_on_quarter_hour",
        ),
        # `blocked` must be exactly [starts_at, ends_at + gap). A generated
        # column would be neater, but PostgreSQL only allows "immutable"
        # expressions there, and adding an interval to a timestamptz isn't.
        CheckConstraint(
            "lower(blocked) = starts_at"
            f" AND upper(blocked) = ends_at + interval '{_GAP_SQL}'"
            " AND lower_inc(blocked) AND NOT upper_inc(blocked)",
            name="blocked_matches_call",
        ),
        CheckConstraint("reschedule_count BETWEEN 0 AND 2", name="reschedule_limit"),
        # cancelled_by is set exactly when the booking is cancelled: comparing
        # two true/false values with = means "both true or both false".
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_by IS NOT NULL)", name="cancelled_by_iff_cancelled"
        ),
        CheckConstraint(
            "cancel_reason IS NULL OR status = 'cancelled'", name="reason_only_when_cancelled"
        ),
        # Before removal, name, email and company are required; after it, every
        # personal field must be empty.
        CheckConstraint(
            "(anonymised_at IS NULL AND name IS NOT NULL AND email IS NOT NULL"
            " AND company IS NOT NULL)"
            " OR (anonymised_at IS NOT NULL AND name IS NULL AND email IS NULL"
            " AND company IS NULL AND hiring_role IS NULL AND message IS NULL)",
            name="personal_data_until_anonymised",
        ),
        # Indexes make the common lookups fast: calls by time, and a booker's
        # calls (for the "3 upcoming per email" rule).
        Index("ix_booking_starts_at", "starts_at"),
        Index("ix_booking_email", "email"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Range[datetime]: a Python range object with .lower and .upper bounds.
    blocked: Mapped[Range[datetime]] = mapped_column(TSTZRANGE)
    method: Mapped[CallMethod] = mapped_column(_enum_column(CallMethod, "call_method"))
    status: Mapped[BookingStatus] = mapped_column(
        _enum_column(BookingStatus, "booking_status"), default=BookingStatus.CONFIRMED
    )
    cancelled_by: Mapped[CancelledBy | None] = mapped_column(
        _enum_column(CancelledBy, "cancelled_by")
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(CANCEL_REASON_MAX_LENGTH))
    reschedule_count: Mapped[int] = mapped_column(SmallInteger, default=0)

    # Personal data: removed 30 minutes after the call (CH-030).
    name: Mapped[str | None] = mapped_column(String(NAME_MAX_LENGTH))
    email: Mapped[str | None] = mapped_column(String(EMAIL_MAX_LENGTH))
    company: Mapped[str | None] = mapped_column(String(COMPANY_MAX_LENGTH))
    hiring_role: Mapped[str | None] = mapped_column(String(HIRING_ROLE_MAX_LENGTH))
    message: Mapped[str | None] = mapped_column(String(MESSAGE_MAX_LENGTH))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    anonymised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def set_time(self, starts_at: datetime, ends_at: datetime) -> None:
        """Set the call's start and end, and the `blocked` range that goes with them.

        Always change the time through this method (booking and rescheduling),
        so `blocked` can't fall out of step; the check constraint backs it up.
        """
        self.starts_at = starts_at
        self.ends_at = ends_at
        # bounds="[)": includes the start, excludes the end (half-open), so a
        # range ending at 11:15 doesn't overlap one starting at 11:15.
        self.blocked = Range(starts_at, ends_at + GAP_AFTER_CALL, bounds="[)")

    def __repr__(self) -> str:
        """A short description for logs: time and status, without personal data."""
        return f"<Booking id={self.id} {self.starts_at:%Y-%m-%d %H:%M} {self.status}>"
