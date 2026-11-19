"""Removing bookers' personal data (docs/booking.md, section 9).

- Cancelled bookings: straight after the cancellation emails are sent
  (remove_booking_details), and by the scheduled job as a safety net.
- Every other booking: by the scheduled job, once its scheduled end was at
  least 30 minutes ago, leaving room for a call that overruns.

"Removing" means clearing the name, email, company, role and message, and
recording when it happened. The anonymous fields stay: time, length, method,
status, who cancelled and the owner's cancellation reason.
"""

from datetime import datetime, timedelta

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from career_hub.booking.models import Booking, BookingStatus

# How long after a call's scheduled end its details are kept.
KEEP_AFTER_END = timedelta(minutes=30)
# How often the scheduled job runs.
RUN_EVERY = timedelta(minutes=15)

# The columns that hold personal data, each set to None (NULL) when removed.
_CLEARED: dict[str, None] = {
    "name": None,
    "email": None,
    "company": None,
    "hiring_role": None,
    "message": None,
}


def remove_personal_data(session: Session, *, now: datetime) -> int:
    """Clear the details of every booking that is due. Returns how many were cleared.

    Due means: not cleared yet, and either cancelled or ended at least
    KEEP_AFTER_END ago. One UPDATE statement does them all.
    """
    statement = (
        update(Booking)
        .where(
            # IS NULL: only bookings that still have their details.
            Booking.anonymised_at.is_(None),
            # or_(a, b) is SQL's "a OR b".
            or_(
                Booking.status == BookingStatus.CANCELLED,
                Booking.ends_at <= now - KEEP_AFTER_END,
            ),
        )
        # **_CLEARED unpacks the dict into keyword arguments: name=None, email=None …
        .values(anonymised_at=now, **_CLEARED)
        # RETURNING id: the database sends back the id of each row it changed.
        .returning(Booking.id)
    )
    # .all() collects the returned ids; len() counts them.
    cleared = len(session.execute(statement).all())
    session.commit()
    return cleared


def remove_booking_details(session: Session, booking: Booking, *, now: datetime) -> None:
    """Clear one booking's details now (used right after it's cancelled)."""
    if booking.anonymised_at is not None:
        return
    # setattr(obj, "name", None) is the same as obj.name = None, with the
    # attribute's name in a variable.
    for column in _CLEARED:
        setattr(booking, column, None)
    booking.anonymised_at = now
    session.commit()
