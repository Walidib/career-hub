"""Database tables for availability: weekly hours and blocked dates."""

from datetime import date, time

from sqlalchemy import CheckConstraint, Date, SmallInteger, String, Time
from sqlalchemy.orm import Mapped, mapped_column

from career_hub.db import Base

REASON_MAX_LENGTH = 200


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
