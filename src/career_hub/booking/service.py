"""Making a booking safely, even when several people book at the same moment.

Two kinds of protection work together (see docs/booking.md, section 5):

- The exclusion constraint stops overlapping confirmed calls. If two people
  pick the same time at once, PostgreSQL rejects the second insert, and
  unit_of_work() turns that error into SlotTakenError.
- The daily maximum (5) and the per-email maximum (3 upcoming) count rows,
  which a constraint can't do. So create_booking() first takes PostgreSQL
  advisory locks for the London date and the email address, then counts.
  Two simultaneous bookings for the same date (or email) take turns: the
  second one waits for the first to finish, then counts again.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_hub.accounts.service import InvalidEmailError, normalise_email
from career_hub.booking.availability import TimeWindow, windows_on
from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy
from career_hub.booking.open_times import london_date, open_start_times
from career_hub.booking.rules import (
    CALL_LENGTHS,
    DAILY_MAXIMUM,
    GAP_AFTER_CALL,
    MAX_RESCHEDULES,
    MAX_UPCOMING_PER_EMAIL,
    OWNER_TZ,
    RESCHEDULE_CUTOFF,
)

OVERLAP_CONSTRAINT = "ex_booking_no_overlap"


# --- errors ----------------------------------------------------------------------


class BookingError(Exception):
    """A booking was refused. The message is safe to show the booker."""


class SlotTakenError(BookingError):
    """Someone else booked an overlapping time at the same moment."""

    def __init__(self) -> None:
        """Use the agreed wording, so every caller shows the same message."""
        super().__init__("That time was just taken. Please choose another.")


class SlotUnavailableError(BookingError):
    """The time breaks a booking rule (taken earlier, too soon, outside the hours …)."""

    def __init__(self) -> None:
        """A general message: the booker only needs to pick another time."""
        super().__init__("That time is no longer available. Please choose another.")


class DailyLimitReachedError(BookingError):
    """The day already has the maximum number of calls."""

    def __init__(self) -> None:
        """Explain without revealing how busy the owner is."""
        super().__init__("That day is now fully booked. Please choose another day.")


class TooManyUpcomingError(BookingError):
    """This email address already has the maximum number of upcoming calls."""

    def __init__(self) -> None:
        """Say what the limit is and how to free a place."""
        super().__init__(
            f"You already have {MAX_UPCOMING_PER_EMAIL} upcoming calls booked with this "
            "email address. Cancel or wait for one of them before booking another."
        )


class AlreadyCancelledError(BookingError):
    """The booking was already cancelled."""

    def __init__(self) -> None:
        """Say so plainly."""
        super().__init__("This call has already been cancelled.")


class CallStartedError(BookingError):
    """The call has started (or finished), so it can't be changed any more."""

    def __init__(self) -> None:
        """Explain why the link no longer works."""
        super().__init__("This call has already started, so it can no longer be changed.")


class CallEndedError(BookingError):
    """The call is over, so there's nothing left for the owner to cancel."""

    def __init__(self) -> None:
        """Say so plainly."""
        super().__init__("This call has already ended, so it can't be cancelled.")


class RescheduleClosedError(BookingError):
    """It's too close to the call to move it."""

    def __init__(self) -> None:
        """Give the cut-off and the alternative."""
        minutes = int(RESCHEDULE_CUTOFF.total_seconds()) // 60
        super().__init__(
            f"Calls can be moved up to {minutes} minutes before they start. "
            "You can still cancel this one."
        )


class RescheduleLimitError(BookingError):
    """The booking has already been moved the maximum number of times."""

    def __init__(self) -> None:
        """Give the limit and the alternative."""
        super().__init__(
            f"This call has already been moved {MAX_RESCHEDULES} times. "
            "You can cancel it and book a new time instead."
        )


class InvalidBookingDetailsError(BookingError):
    """The booker's details can't be used (for example, an invalid email)."""


# --- the unit of work -------------------------------------------------------------------


def _constraint_name(error: IntegrityError) -> str | None:
    """The name of the database constraint that rejected the change, if known."""
    # error.orig is psycopg's own exception; its .diag holds PostgreSQL's details.
    # getattr(obj, "name", None) returns None instead of raising if it's missing.
    diag = getattr(error.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


@contextmanager
def unit_of_work(session: Session) -> Iterator[Session]:
    """Run a block of database work as one transaction.

    Used as `with unit_of_work(session):`. If the block finishes, everything
    is committed together; if anything goes wrong, everything is rolled back,
    so a half-made booking is never saved. A clash with another booking
    (the exclusion constraint) becomes SlotTakenError.

    @contextmanager turns this generator into something `with` can use: the
    code before `yield` runs on entering the block, the code after on leaving.
    """
    try:
        yield session
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if _constraint_name(exc) == OVERLAP_CONSTRAINT:
            raise SlotTakenError from None
        raise
    except BaseException:
        # Any other error: undo the transaction, then let the error continue.
        session.rollback()
        raise


def lock_for_booking(session: Session, day_key: str, email: str) -> None:
    """Take PostgreSQL advisory locks for a London date and an email address.

    pg_advisory_xact_lock(n) waits until no other transaction holds lock n,
    takes it, and releases it automatically when the transaction ends.
    hashtext() turns our text keys into the number the lock needs. The date
    lock is always taken first, so two transactions can never wait for each
    other in a circle (a deadlock).
    """
    for key in (f"booking-day:{day_key}", f"booking-email:{email}"):
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key})


# --- making a booking ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class BookingRequest:
    """What a booker submits (checked by the form first, then again here)."""

    starts_at: datetime  # UTC
    length: timedelta
    method: CallMethod
    name: str
    email: str
    company: str
    hiring_role: str | None = None
    message: str | None = None


def create_booking(session: Session, request: BookingRequest, *, now: datetime) -> Booking:
    """Book a call, enforcing every rule. Raises a BookingError if it can't.

    Inside one transaction: lock the date and the email, check the email's
    upcoming calls, check the time is still open (which also checks the daily
    maximum), then insert. The exclusion constraint backs up the overlap check
    for bookings made in the same instant.
    """
    try:
        email = normalise_email(request.email)
    except InvalidEmailError:
        msg = "Please enter a valid email address."
        raise InvalidBookingDetailsError(msg) from None
    if request.length not in CALL_LENGTHS:
        raise SlotUnavailableError

    day = london_date(request.starts_at)
    with unit_of_work(session):
        lock_for_booking(session, day.isoformat(), email)

        if _upcoming_count(session, email, now) >= MAX_UPCOMING_PER_EMAIL:
            raise TooManyUpcomingError

        _check_time_is_open(session, request.starts_at, request.length, now=now)

        booking = Booking(
            method=request.method,
            status=BookingStatus.CONFIRMED,
            reschedule_count=0,
            name=request.name.strip(),
            email=email,
            company=request.company.strip(),
            # `x or None`: an empty string becomes None (no value).
            hiring_role=(request.hiring_role or "").strip() or None,
            message=(request.message or "").strip() or None,
        )
        booking.set_time(request.starts_at, request.starts_at + request.length)
        session.add(booking)
        # flush sends the INSERT now (inside the transaction), so a clash with
        # the exclusion constraint is raised here, inside unit_of_work.
        session.flush()
    return booking


def _check_time_is_open(
    session: Session,
    starts_at: datetime,
    length: timedelta,
    *,
    now: datetime,
    ignore: Booking | None = None,
) -> None:
    """Raise unless `starts_at` is an open time for a call of `length`.

    Uses the same rules engine as the booking page. `ignore` leaves one
    booking out, so a call being moved doesn't block the times around itself.
    """
    day = london_date(starts_at)
    others = [b for b in _confirmed_on(session, day) if b is not ignore]
    calls = Counter(london_date(b.starts_at) for b in others)
    open_times = open_start_times(
        length=length,
        now=now,
        windows=windows_on(session, day),
        taken=[
            TimeWindow(starts_at=b.starts_at, ends_at=b.ends_at + GAP_AFTER_CALL) for b in others
        ],
        calls_per_day=calls,
    )
    # `in` on a generator stops as soon as it finds a match.
    if starts_at not in open_times:
        # Tell the booker the most useful reason we know.
        if calls[day] >= DAILY_MAXIMUM:
            raise DailyLimitReachedError
        raise SlotUnavailableError


# --- cancelling and rescheduling -----------------------------------------------------------


def cancel_problem(booking: Booking, *, now: datetime) -> BookingError | None:
    """Why the booker can't cancel this booking, or None if they can.

    The booker can cancel any time before the call starts.
    """
    if booking.status is BookingStatus.CANCELLED:
        return AlreadyCancelledError()
    if now >= booking.starts_at:
        return CallStartedError()
    return None


def reschedule_problem(booking: Booking, *, now: datetime) -> BookingError | None:
    """Why the booker can't move this booking, or None if they can.

    Moving is allowed up to RESCHEDULE_CUTOFF before the call, at most
    MAX_RESCHEDULES times.
    """
    if problem := cancel_problem(booking, now=now):
        return problem
    if now > booking.starts_at - RESCHEDULE_CUTOFF:
        return RescheduleClosedError()
    if booking.reschedule_count >= MAX_RESCHEDULES:
        return RescheduleLimitError()
    return None


def cancel_booking(
    session: Session,
    booking: Booking,
    *,
    by: CancelledBy,
    now: datetime,
    reason: str | None = None,
) -> None:
    """Cancel a booking.

    The booker can cancel until the call starts. The owner can cancel until it
    ends (for example, a call that can't go ahead after all), with an optional
    reason that is emailed to the booker.
    """
    with unit_of_work(session):
        # Lock the row, so a cancel and a reschedule can't happen at the same time.
        session.refresh(booking, with_for_update=True)
        if booking.status is BookingStatus.CANCELLED:
            raise AlreadyCancelledError
        if by is CancelledBy.BOOKER and (problem := cancel_problem(booking, now=now)):
            raise problem
        if by is CancelledBy.OWNER and now >= booking.ends_at:
            raise CallEndedError
        booking.status = BookingStatus.CANCELLED
        booking.cancelled_by = by
        booking.cancel_reason = (reason or "").strip() or None


def reschedule_booking(
    session: Session, booking: Booking, new_start: datetime, *, now: datetime
) -> None:
    """Move a booking to `new_start`, keeping its length. Follows every booking rule.

    The same booking is updated (not a new one), and its reschedule count
    goes up by one.
    """
    length = booking.ends_at - booking.starts_at
    with unit_of_work(session):
        lock_for_booking(session, london_date(new_start).isoformat(), booking.email or "")
        session.refresh(booking, with_for_update=True)
        if problem := reschedule_problem(booking, now=now):
            raise problem
        _check_time_is_open(session, new_start, length, now=now, ignore=booking)
        booking.set_time(new_start, new_start + length)
        booking.reschedule_count += 1
        # Send the UPDATE now, so a clash with another booking is raised here.
        session.flush()


def _upcoming_count(session: Session, email: str, now: datetime) -> int:
    """Confirmed calls for this email that haven't ended yet."""
    query = (
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.email == email,
            Booking.status == BookingStatus.CONFIRMED,
            Booking.ends_at > now,
        )
    )
    return session.scalar(query) or 0


def _confirmed_on(session: Session, day: date) -> list[Booking]:
    """Confirmed bookings starting on `day` (London date), or close enough to clash.

    A call late the day before can't reach into this day's hours, but including
    one day either side keeps this correct whatever the weekly hours are.
    """
    # Midnight at the start of `day` in London, as a UTC moment.
    day_start = datetime.combine(day, time(0), tzinfo=OWNER_TZ)
    query = select(Booking).where(
        Booking.status == BookingStatus.CONFIRMED,
        Booking.starts_at >= day_start - timedelta(days=1),
        Booking.starts_at < day_start + timedelta(days=2),
    )
    # .all() collects every matching row into a list.
    return list(session.scalars(query).all())
