"""The booking table: the exclusion constraint and the check constraints.

These tests write rows directly, bypassing any application checks, to prove
the database itself refuses invalid bookings.
"""

import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, delete, text
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_hub.booking.models import Booking, BookingStatus, CallMethod, CancelledBy

TEN = datetime(2031, 7, 1, 9, tzinfo=UTC)  # 10:00 London (BST) on a Tuesday
MINUTES = timedelta(minutes=1)


def make_booking(starts_at: datetime = TEN, minutes: int = 30, **fields: Any) -> Booking:
    """A valid confirmed booking; keyword arguments override any field."""
    booking = Booking(
        method=CallMethod.PHONE,
        status=BookingStatus.CONFIRMED,
        reschedule_count=0,
        name="Ada Example",
        email="ada@example.com",
        company="Example Ltd",
    )
    booking.set_time(starts_at, starts_at + minutes * MINUTES)
    # setattr(obj, "name", value) sets an attribute whose name is in a variable.
    for name, value in fields.items():
        setattr(booking, name, value)
    return booking


def save(session: Session, *bookings: Booking) -> None:
    """Add and flush (send to the database) without committing."""
    session.add_all(bookings)
    session.flush()


# --- valid bookings -------------------------------------------------------------


def test_a_valid_booking_is_saved_with_its_blocked_range(db_session: Session) -> None:
    """The blocked range runs from the start to 15 minutes after the end."""
    booking = make_booking()
    save(db_session, booking)
    db_session.expire_all()  # reload from the database on next access

    assert booking.blocked == Range(TEN, TEN + 45 * MINUTES, bounds="[)")
    assert booking.created_at is not None


@pytest.mark.parametrize("minutes", [15, 30, 45, 60, 75, 90])
def test_every_allowed_length(db_session: Session, minutes: int) -> None:
    """15 to 90 minutes in 15-minute steps are all accepted."""
    save(db_session, make_booking(minutes=minutes))


def test_set_time_moves_the_blocked_range(db_session: Session) -> None:
    """Rescheduling through set_time keeps `blocked` in step."""
    booking = make_booking()
    save(db_session, booking)

    booking.set_time(TEN + 120 * MINUTES, TEN + 165 * MINUTES)
    save(db_session)

    assert booking.blocked.lower == TEN + 120 * MINUTES
    assert booking.blocked.upper == TEN + 180 * MINUTES


def test_repr_has_no_personal_data() -> None:
    """Logs show the time and status, never the booker's details."""
    text_form = repr(make_booking())

    assert "2031-07-01 09:00" in text_form
    assert "Ada" not in text_form
    assert "example.com" not in text_form


# --- the exclusion constraint ---------------------------------------------------


@pytest.mark.parametrize(
    ("offset", "minutes"),
    [
        (0, 30),  # the same time
        (15, 60),  # starts during the first call
        (30, 30),  # starts the moment the first call ends: inside its gap
        (-15, 15),  # ends exactly when the first starts, but needs its own gap
    ],
)
def test_overlapping_or_too_close_calls_are_rejected(
    db_session: Session, offset: int, minutes: int
) -> None:
    """A second confirmed call can't overlap the first or its 15-minute gap."""
    save(db_session, make_booking())  # 10:00-10:30, blocked until 10:45

    with pytest.raises(IntegrityError, match="ex_booking_no_overlap"):
        save(db_session, make_booking(starts_at=TEN + offset * MINUTES, minutes=minutes))


@pytest.mark.parametrize(
    ("offset", "minutes"),
    [
        (45, 30),  # starts exactly when the first call's gap ends
        (-45, 30),  # ends 15 minutes before the first call starts
    ],
)
def test_calls_with_exactly_the_gap_are_allowed(
    db_session: Session, offset: int, minutes: int
) -> None:
    """Calls 15 minutes apart fit: ranges are half-open, so touching isn't overlapping."""
    save(
        db_session, make_booking(), make_booking(starts_at=TEN + offset * MINUTES, minutes=minutes)
    )


def test_cancelled_calls_dont_block_time(db_session: Session) -> None:
    """Only confirmed bookings count: a cancelled call frees its time."""
    cancelled = make_booking(status=BookingStatus.CANCELLED, cancelled_by=CancelledBy.BOOKER)

    save(db_session, cancelled, make_booking())


def test_simultaneous_bookings_cant_both_succeed(engine: Engine) -> None:
    """The done-when check: two connections booking overlapping times at once.

    Connection A inserts and holds its transaction open. Connection B's insert
    (in another thread) has to wait for A, because PostgreSQL can't yet tell
    whether A will commit. When A commits, B's insert fails.
    """
    outcome: dict[str, BaseException | None] = {}

    def book_in_thread() -> None:
        """Connection B tries to book 10:15-10:45, overlapping A's 10:00-10:30."""
        try:
            with Session(engine) as session_b:
                save(session_b, make_booking(starts_at=TEN + 15 * MINUTES, email="b@example.com"))
                session_b.commit()
            outcome["error"] = None
        except IntegrityError as exc:
            outcome["error"] = exc

    try:
        with Session(engine) as session_a:
            save(session_a, make_booking(email="a@example.com"))  # not committed yet
            thread = threading.Thread(target=book_in_thread)
            thread.start()
            thread.join(timeout=1)
            # B is still waiting on A's open transaction.
            assert thread.is_alive()
            session_a.commit()
            thread.join(timeout=5)

        assert isinstance(outcome["error"], IntegrityError)
        assert "ex_booking_no_overlap" in str(outcome["error"])
    finally:
        # These rows were really committed, so remove them for other tests.
        with Session(engine) as cleanup:
            cleanup.execute(delete(Booking).where(Booking.starts_at >= TEN))
            cleanup.commit()


# --- check constraints -------------------------------------------------------------


@pytest.mark.parametrize("minutes", [10, 20, 100, 0])
def test_other_lengths_are_rejected(db_session: Session, minutes: int) -> None:
    """Lengths that aren't 15-90 minutes in 15-minute steps are refused."""
    with pytest.raises(IntegrityError, match="ck_booking_allowed_length"):
        save(db_session, make_booking(minutes=minutes))


def test_start_must_be_on_the_quarter_hour(db_session: Session) -> None:
    """10:05 isn't a valid start time."""
    with pytest.raises(IntegrityError, match="ck_booking_starts_on_quarter_hour"):
        save(db_session, make_booking(starts_at=TEN + 5 * MINUTES))


def test_blocked_range_must_match_the_call(db_session: Session) -> None:
    """A `blocked` range without the 15-minute gap is refused."""
    booking = make_booking()
    booking.blocked = Range(booking.starts_at, booking.ends_at, bounds="[)")

    with pytest.raises(IntegrityError, match="ck_booking_blocked_matches_call"):
        save(db_session, booking)


def test_at_most_two_reschedules(db_session: Session) -> None:
    """A reschedule count of 3 is refused."""
    with pytest.raises(IntegrityError, match="ck_booking_reschedule_limit"):
        save(db_session, make_booking(reschedule_count=3))


@pytest.mark.parametrize(
    ("status", "cancelled_by"),
    [
        (BookingStatus.CONFIRMED, CancelledBy.OWNER),  # who cancelled, but not cancelled
        (BookingStatus.CANCELLED, None),  # cancelled, but nobody did it
    ],
)
def test_cancelled_by_is_set_exactly_when_cancelled(
    db_session: Session, status: BookingStatus, cancelled_by: CancelledBy | None
) -> None:
    """cancelled_by and the cancelled status always go together."""
    with pytest.raises(IntegrityError, match="ck_booking_cancelled_by_iff_cancelled"):
        save(db_session, make_booking(status=status, cancelled_by=cancelled_by))


def test_cancel_reason_only_on_cancelled_bookings(db_session: Session) -> None:
    """A confirmed booking can't carry a cancellation reason."""
    with pytest.raises(IntegrityError, match="ck_booking_reason_only_when_cancelled"):
        save(db_session, make_booking(cancel_reason="Busy"))


def test_personal_details_are_required_before_removal(db_session: Session) -> None:
    """Name, email and company are required until the details are removed."""
    with pytest.raises(IntegrityError, match="ck_booking_personal_data_until_anonymised"):
        save(db_session, make_booking(email=None))


def test_removal_must_clear_every_personal_field(db_session: Session) -> None:
    """An anonymised booking can't keep any personal field."""
    leftover = make_booking(anonymised_at=TEN, name=None, email=None, company=None, message="Hi")

    with pytest.raises(IntegrityError, match="ck_booking_personal_data_until_anonymised"):
        save(db_session, leftover)


def test_fully_anonymised_booking_is_valid(db_session: Session) -> None:
    """With every personal field cleared, the booking keeps its anonymous details."""
    save(db_session, make_booking(anonymised_at=TEN, name=None, email=None, company=None))


def test_unknown_method_is_rejected_by_the_database(db_session: Session) -> None:
    """Methods are stored as text with a CHECK, so raw SQL can't add an unknown one."""
    with pytest.raises(IntegrityError, match="ck_booking_call_method"):
        db_session.execute(
            text(
                "INSERT INTO booking (starts_at, ends_at, blocked, method, status,"
                " reschedule_count, name, email, company) VALUES (:s, :e,"
                " tstzrange(:s, :e + interval '15 minutes'), 'carrier pigeon',"
                " 'confirmed', 0, 'A', 'a@example.com', 'B')"
            ),
            {"s": TEN, "e": TEN + 30 * MINUTES},
        )
