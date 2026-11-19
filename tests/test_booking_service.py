"""create_booking(): every rule, clear errors, and safety when bookings arrive together."""

import threading
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy
from career_hub.booking.rules import DAILY_MAXIMUM, MAX_UPCOMING_PER_EMAIL
from career_hub.booking.service import (
    BookingError,
    BookingRequest,
    DailyLimitReachedError,
    InvalidBookingDetailsError,
    SlotTakenError,
    SlotUnavailableError,
    TooManyUpcomingError,
    create_booking,
    lock_for_booking,
    unit_of_work,
)

MIN = timedelta(minutes=1)
TUESDAY = date(2031, 7, 1)  # British Summer Time: 10:00 London = 09:00 UTC
WEDNESDAY = date(2031, 7, 2)
NOW = datetime(2031, 6, 28, 9, tzinfo=UTC)  # the Saturday before


def at(day: date, hour: int, minute: int = 0) -> datetime:
    """A UTC moment on `day`."""
    return datetime.combine(day, time(hour, minute), tzinfo=UTC)


def request(
    starts_at: datetime = at(TUESDAY, 9),  # noqa: B008  (a fixed, read-only default)
    *,
    minutes: int = 30,
    email: str = "ada@example.com",
    **fields: str | None,
) -> BookingRequest:
    """A valid booking request; keyword arguments override any detail."""
    details: dict[str, str | None] = {
        "name": "Ada Example",
        "company": "Example Ltd",
        "hiring_role": None,
        "message": None,
    }
    details.update(fields)
    return BookingRequest(
        starts_at=starts_at,
        length=minutes * MIN,
        method=CallMethod.TEAMS,
        email=email,
        name=details["name"] or "",
        company=details["company"] or "",
        hiring_role=details["hiring_role"],
        message=details["message"],
    )


def count_bookings(session: Session) -> int:
    """How many booking rows exist."""
    return session.scalar(select(func.count()).select_from(Booking)) or 0


# --- a valid booking ---------------------------------------------------------------------


def test_a_valid_booking_is_created(db_session: Session) -> None:
    """The booking is confirmed, with tidied details and the blocked range set."""
    booking = create_booking(
        db_session,
        request(
            email=" Ada@Example.COM ",
            name="  Ada Example ",
            hiring_role="  ",
            message=" Looking forward to it ",
        ),
        now=NOW,
    )

    assert booking.id is not None
    assert booking.status is BookingStatus.CONFIRMED
    assert booking.email == "ada@example.com"  # normalised
    assert booking.name == "Ada Example"  # trimmed
    assert booking.hiring_role is None  # blank becomes None
    assert booking.message == "Looking forward to it"
    assert booking.blocked.upper == at(TUESDAY, 9, 45)


# --- times that break a rule ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("starts_at", "minutes"),
    [
        (at(date(2031, 7, 5), 9), 30),  # a Saturday: no hours
        (at(TUESDAY, 8), 30),  # 09:00 London: before the window
        (at(TUESDAY, 16, 45), 30),  # ends at 18:15 London: after the window
        (at(TUESDAY, 9, 5), 30),  # not on a 15-minute step
        (NOW + 60 * MIN, 30),  # less than 2 hours' notice
        (at(date(2031, 8, 5), 9), 30),  # more than 4 weeks ahead
        (at(TUESDAY, 9), 20),  # not an allowed length
    ],
)
def test_times_that_break_a_rule_are_refused(
    db_session: Session, starts_at: datetime, minutes: int
) -> None:
    """Each of these is refused with the general "no longer available" message."""
    with pytest.raises(SlotUnavailableError, match="no longer available"):
        create_booking(db_session, request(starts_at, minutes=minutes), now=NOW)

    assert count_bookings(db_session) == 0


def test_a_time_already_booked_is_refused(db_session: Session) -> None:
    """A time inside an existing call's gap is refused (found by the rules, not a race)."""
    create_booking(db_session, request(at(TUESDAY, 9)), now=NOW)

    with pytest.raises(SlotUnavailableError):
        create_booking(db_session, request(at(TUESDAY, 9, 30), email="b@example.com"), now=NOW)


def test_daily_maximum(db_session: Session) -> None:
    """After 5 calls on a day, a 6th free time that day is refused with a clear message."""
    for n in range(DAILY_MAXIMUM):
        create_booking(db_session, request(at(TUESDAY, 9 + n), email=f"r{n}@example.com"), now=NOW)

    with pytest.raises(DailyLimitReachedError, match="fully booked"):
        create_booking(db_session, request(at(TUESDAY, 15), email="late@example.com"), now=NOW)


# --- the per-email limit ----------------------------------------------------------------------


def test_three_upcoming_calls_per_email(db_session: Session) -> None:
    """A 4th upcoming call for the same email (in any letter case) is refused."""
    for hour in (9, 11, 13):
        create_booking(db_session, request(at(TUESDAY, hour)), now=NOW)

    with pytest.raises(TooManyUpcomingError, match="already have 3 upcoming calls"):
        create_booking(db_session, request(at(WEDNESDAY, 9), email="ADA@example.com"), now=NOW)


def test_past_and_cancelled_calls_dont_count(db_session: Session) -> None:
    """Only confirmed calls that haven't ended count towards the limit."""
    for hour in (9, 11, 13):
        create_booking(db_session, request(at(TUESDAY, hour)), now=NOW)
    # One call is cancelled; the clock moves past another.
    first = db_session.scalars(select(Booking).order_by(Booking.starts_at)).first()
    assert first is not None
    first.status, first.cancelled_by = BookingStatus.CANCELLED, CancelledBy.BOOKER
    db_session.commit()
    later = at(TUESDAY, 10, 45)  # the 10:00 London call has ended, the 11:00 one hasn't

    create_booking(db_session, request(at(WEDNESDAY, 13)), now=later)


def test_invalid_email(db_session: Session) -> None:
    """An unusable email is refused before anything is saved."""
    with pytest.raises(InvalidBookingDetailsError, match="valid email"):
        create_booking(db_session, request(email="not an email"), now=NOW)


def test_every_error_is_a_booking_error() -> None:
    """Callers can catch BookingError to handle any refusal, and show str(error)."""
    for error in (
        SlotTakenError,
        SlotUnavailableError,
        DailyLimitReachedError,
        TooManyUpcomingError,
    ):
        assert issubclass(error, BookingError)
        assert str(error())


# --- the unit of work -------------------------------------------------------------------------


def _overlapping(starts_at: datetime) -> Booking:
    """A confirmed booking at `starts_at`, made directly (bypassing the rules)."""
    booking = Booking(
        method=CallMethod.PHONE,
        status=BookingStatus.CONFIRMED,
        reschedule_count=0,
        name="X",
        email="x@example.com",
        company="X",
    )
    booking.set_time(starts_at, starts_at + 30 * MIN)
    return booking


def _add_in_unit_of_work(session: Session, booking: Booking, *, fail: bool = False) -> None:
    """Add a booking inside unit_of_work(); with fail=True, raise an unrelated error after."""
    with unit_of_work(session):
        session.add(booking)
        session.flush()
        if fail:
            msg = "something unrelated went wrong"
            raise RuntimeError(msg)


def test_unit_of_work_turns_an_overlap_into_slot_taken(db_session: Session) -> None:
    """The exclusion constraint's error becomes SlotTakenError, and nothing is kept."""
    db_session.add(_overlapping(at(TUESDAY, 9)))
    db_session.commit()

    with pytest.raises(SlotTakenError, match="just taken"):
        _add_in_unit_of_work(db_session, _overlapping(at(TUESDAY, 9, 15)))

    assert count_bookings(db_session) == 1


def test_unit_of_work_rolls_back_other_errors(db_session: Session) -> None:
    """Any other error undoes the whole block and is raised unchanged."""
    with pytest.raises(RuntimeError, match="unrelated"):
        _add_in_unit_of_work(db_session, _overlapping(at(TUESDAY, 9)), fail=True)

    assert count_bookings(db_session) == 0


def test_unit_of_work_reraises_other_constraint_errors(db_session: Session) -> None:
    """A different constraint error isn't mistaken for a clash."""
    bad = _overlapping(at(TUESDAY, 9))
    bad.reschedule_count = 9

    with pytest.raises(IntegrityError, match="ck_booking_reschedule_limit"):
        _add_in_unit_of_work(db_session, bad)


# --- bookings arriving at the same moment --------------------------------------------------------


@pytest.fixture
def committed(engine: Engine) -> Iterator[Callable[[], Session]]:
    """Real sessions that commit, as two web requests would; their rows are removed after."""
    yield lambda: Session(engine)
    with Session(engine) as cleanup:
        cleanup.execute(delete(Booking).where(Booking.starts_at >= at(TUESDAY, 0)))
        cleanup.commit()


def _book_in_thread(new_session: Callable[[], Session], req: BookingRequest) -> dict[str, object]:
    """Start create_booking in another thread; the returned dict gets its result or error."""
    outcome: dict[str, object] = {}

    def run() -> None:
        """Make the booking in this thread's own session."""
        with new_session() as session:
            try:
                outcome["booking"] = create_booking(session, req, now=NOW)
            except BookingError as exc:
                outcome["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    outcome["thread"] = thread
    return outcome


def _wait(outcome: dict[str, object]) -> None:
    """Wait for a booking thread to finish."""
    thread = outcome["thread"]
    assert isinstance(thread, threading.Thread)
    thread.join(timeout=10)


def _still_waiting(outcome: dict[str, object]) -> bool:
    """True if the booking thread is still blocked after a second."""
    thread = outcome["thread"]
    assert isinstance(thread, threading.Thread)
    thread.join(timeout=1)
    return thread.is_alive()


def test_race_for_the_same_time_has_one_winner(committed: Callable[[], Session]) -> None:
    """The done-when check: the loser of a race for one time gets "that time was just taken"."""
    with committed() as first:
        first.add(_overlapping(at(TUESDAY, 9)))
        first.flush()  # inserted, not yet committed
        second = _book_in_thread(committed, request(at(TUESDAY, 9)))
        assert _still_waiting(second)  # PostgreSQL holds it until `first` finishes
        first.commit()

    _wait(second)
    assert isinstance(second.get("error"), SlotTakenError)
    assert str(second["error"]) == "That time was just taken. Please choose another."


def test_simultaneous_bookings_cant_exceed_the_daily_maximum(
    committed: Callable[[], Session],
) -> None:
    """The done-when check: the 5th and 6th calls of a day, booked together, can't both succeed."""
    with committed() as setup:
        for n in range(DAILY_MAXIMUM - 1):
            create_booking(setup, request(at(TUESDAY, 9 + n), email=f"r{n}@example.com"), now=NOW)

    with committed() as first:
        lock_for_booking(first, TUESDAY.isoformat(), "fifth@example.com")
        first.add(_overlapping(at(TUESDAY, 14)))  # the 5th call, not yet committed
        first.flush()
        sixth = _book_in_thread(committed, request(at(TUESDAY, 15, 30), email="sixth@example.com"))
        assert _still_waiting(sixth)  # blocked on the date lock
        first.commit()

    _wait(sixth)
    assert isinstance(sixth.get("error"), DailyLimitReachedError)


def test_simultaneous_bookings_cant_exceed_three_per_email(
    committed: Callable[[], Session],
) -> None:
    """The done-when check: an email's 3rd and 4th calls, booked together, can't both succeed."""
    with committed() as setup:
        for hour in (9, 11):
            create_booking(setup, request(at(TUESDAY, hour)), now=NOW)

    with committed() as first:
        lock_for_booking(first, TUESDAY.isoformat(), "ada@example.com")
        third = _overlapping(at(TUESDAY, 13))
        third.email = "ada@example.com"
        first.add(third)  # the 3rd upcoming call, not yet committed
        first.flush()
        # Another day, so only the email lock is shared.
        fourth = _book_in_thread(committed, request(at(WEDNESDAY, 9)))
        assert _still_waiting(fourth)
        first.commit()

    _wait(fourth)
    assert isinstance(fourth.get("error"), TooManyUpcomingError)
    assert MAX_UPCOMING_PER_EMAIL == 3
