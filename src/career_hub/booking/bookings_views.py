"""The owner's bookings pages: upcoming and past calls, and cancelling one.

- /owner/bookings/: every upcoming call (confirmed or cancelled), then recent past ones.
- /owner/bookings/<id>: one call with the booker's details, and a Cancel form.
"""

from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask.typing import ResponseReturnValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from career_hub.accounts.auth import owner_required
from career_hub.booking import public_views
from career_hub.booking.emails import Change, send_booking_emails
from career_hub.booking.formatting import METHOD_LABELS
from career_hub.booking.forms import OwnerCancelForm
from career_hub.booking.models import Booking, BookingStatus, CancelledBy
from career_hub.booking.retention import remove_booking_details
from career_hub.booking.service import BookingError, cancel_booking
from career_hub.config import get_settings
from career_hub.db import get_session
from career_hub.mail import get_mailer
from career_hub.owner import no_store

bp = Blueprint("bookings", __name__, url_prefix="/owner/bookings")
bp.after_request(no_store)

FORM_EXPIRED = "The form expired. Please try again."
# Past calls have no personal details left (they're removed after the call),
# so a short history is enough.
PAST_LIMIT = 50


def _now() -> datetime:
    """The current time, from the booking pages' clock (which tests can replace)."""
    return public_views.utc_now()


def upcoming_bookings(session: Session, now: datetime) -> list[Booking]:
    """Calls that haven't ended yet (including one in progress), soonest first."""
    query = select(Booking).where(Booking.ends_at > now).order_by(Booking.starts_at)
    # .scalars() gives Booking objects rather than rows; list() runs the query.
    return list(session.scalars(query))


def past_bookings(session: Session, now: datetime, limit: int = PAST_LIMIT) -> list[Booking]:
    """Calls that have ended, most recent first, at most `limit` of them."""
    query = (
        select(Booking)
        .where(Booking.ends_at <= now)
        # .desc(): newest first.
        .order_by(Booking.starts_at.desc())
        .limit(limit)
    )
    return list(session.scalars(query))


def can_cancel(booking: Booking, now: datetime) -> bool:
    """True if the owner can still cancel: it's confirmed and hasn't ended."""
    return booking.status is BookingStatus.CONFIRMED and now < booking.ends_at


def _booking_or_404(booking_id: int) -> Booking:
    """The booking with this id, or the 404 page."""
    booking = get_session().get(Booking, booking_id)
    if booking is None:
        abort(404)
    return booking


@bp.get("/")
@owner_required
def page() -> ResponseReturnValue:
    """Upcoming calls, then recent past ones."""
    session, now = get_session(), _now()
    return render_template(
        "booking/bookings.html",
        upcoming=upcoming_bookings(session, now),
        past=past_bookings(session, now),
        past_limit=PAST_LIMIT,
        method_labels=METHOD_LABELS,
        now=now,
    )


@bp.get("/<int:booking_id>")
@owner_required
def detail(booking_id: int) -> ResponseReturnValue:
    """One call with the booker's details, and the Cancel form while it's allowed."""
    return _render_detail(_booking_or_404(booking_id), OwnerCancelForm.from_request())


def _render_detail(booking: Booking, form: OwnerCancelForm) -> ResponseReturnValue:
    """Render the call's page, keeping a submitted form (with its errors) if given."""
    return render_template(
        "booking/booking_detail.html",
        booking=booking,
        method_label=METHOD_LABELS[booking.method],
        length=booking.ends_at - booking.starts_at,
        can_cancel=can_cancel(booking, _now()),
        form=form,
    )


@bp.post("/<int:booking_id>/cancel")
@owner_required
def cancel(booking_id: int) -> ResponseReturnValue:
    """Cancel the call with the optional reason, then email the booker (and the owner)."""
    booking = _booking_or_404(booking_id)
    form = OwnerCancelForm.from_request()
    back = redirect(url_for("bookings.detail", booking_id=booking_id))
    if not form.validate():
        if form.csrf_failed:
            flash(FORM_EXPIRED, "error")
            return back
        # Another problem (a reason that's too long): show the errors.
        return _render_detail(booking, form)
    try:
        cancel_booking(
            get_session(), booking, by=CancelledBy.OWNER, now=_now(), reason=form.reason.data
        )
    except BookingError as exc:
        flash(str(exc), "error")
        return back

    sent = send_booking_emails(
        get_session(), get_mailer(), booking, get_settings(), Change.CANCELLED
    )
    if sent:
        flash("Call cancelled. The recruiter or hiring manager has been emailed.", "success")
    else:
        # Name the address here: it's about to be removed from the booking.
        flash(
            f"Call cancelled, but the email to {booking.email} couldn't be sent. "
            "Please let them know yourself.",
            "error",
        )
    # The emails needed the booker's details; now they can go (docs/booking.md, section 9).
    remove_booking_details(get_session(), booking, now=_now())
    return back
