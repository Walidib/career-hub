"""The booker's "manage your booking" pages, reached by the signed link in their emails.

- /book/manage/<token>: the call's details, with Cancel and Reschedule.
- /book/manage/<token>/reschedule: choose a new day and time (same length).

The link stops working once the call has started, and for bookings whose
details have been removed.
"""

from datetime import date, datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue

from career_hub.booking import public_views
from career_hub.booking.emails import Change, send_booking_emails
from career_hub.booking.formatting import (
    METHOD_LABELS,
    WEEKDAY_HEADINGS,
    by_london_day,
    calendar_months,
    in_london,
)
from career_hub.booking.forms import CancelBookingForm, RescheduleForm
from career_hub.booking.links import booking_id_from
from career_hub.booking.models import Booking, CancelledBy
from career_hub.booking.open_times import find_open_times, london_date
from career_hub.booking.retention import remove_booking_details
from career_hub.booking.rules import BOOKING_HORIZON, MAX_RESCHEDULES
from career_hub.booking.service import (
    BookingError,
    cancel_booking,
    cancel_problem,
    reschedule_booking,
    reschedule_problem,
)
from career_hub.config import get_settings
from career_hub.db import get_session
from career_hub.mail import get_mailer
from career_hub.owner import no_store

bp = Blueprint("manage", __name__, url_prefix="/book/manage")
bp.after_request(no_store)

FORM_EXPIRED = "The form expired. Please try again."


def _now() -> datetime:
    """The current time, from the booking pages' clock (which tests can replace)."""
    return public_views.utc_now()


def _booking_for(token: str) -> Booking:
    """The booking a token points to, or a 404 page.

    Invalid or edited tokens, deleted bookings and bookings whose details have
    been removed all look the same: "not found".
    """
    booking_id = booking_id_from(token)
    booking = get_session().get(Booking, booking_id) if booking_id is not None else None
    if booking is None or booking.email is None:
        abort(404)
    return booking


def _back(token: str) -> ResponseReturnValue:
    """Back to the booking's manage page."""
    return redirect(url_for("manage.page", token=token))


@bp.get("/<token>")
def page(token: str) -> ResponseReturnValue:
    """The booking's details, with Cancel and Reschedule where allowed."""
    booking = _booking_for(token)
    now = _now()
    return render_template(
        "booking/manage.html",
        booking=booking,
        token=token,
        method_label=METHOD_LABELS[booking.method],
        length=booking.ends_at - booking.starts_at,
        cancel_problem=cancel_problem(booking, now=now),
        reschedule_problem=reschedule_problem(booking, now=now),
        moves_left=MAX_RESCHEDULES - booking.reschedule_count,
        cancel_form=CancelBookingForm.from_request(),
    )


@bp.post("/<token>/cancel")
def cancel(token: str) -> ResponseReturnValue:
    """Cancel the call, then email the booker and the owner."""
    booking = _booking_for(token)
    if not CancelBookingForm.from_request().validate():
        flash(FORM_EXPIRED, "error")
        return _back(token)
    try:
        cancel_booking(get_session(), booking, by=CancelledBy.BOOKER, now=_now())
    except BookingError as exc:
        flash(str(exc), "error")
        return _back(token)
    send_booking_emails(get_session(), get_mailer(), booking, get_settings(), Change.CANCELLED)
    # The emails needed the booker's details; now they can go (docs/booking.md,
    # section 9). The manage link stops working with them, so go to the start
    # of booking instead, where another time can be chosen.
    remove_booking_details(get_session(), booking, now=_now())
    flash("Your call is cancelled. A confirmation email is on its way.", "success")
    return redirect(url_for("booking.page"))


@bp.route("/<token>/reschedule", methods=["GET", "POST"])
def reschedule(token: str) -> ResponseReturnValue:
    """Choose a new day and time for the call; the length stays the same."""
    booking = _booking_for(token)
    now = _now()
    if problem := reschedule_problem(booking, now=now):
        flash(str(problem), "error")
        return _back(token)

    form = RescheduleForm.from_request()
    if request.method == "POST":
        return _save_new_time(token, booking, form, now)

    length = booking.ends_at - booking.starts_at
    days = by_london_day(
        find_open_times(get_session(), length=length, now=now, ignore_id=booking.id)
    )
    chosen_day = _date_from(request.args.get("date"))
    return render_template(
        "booking/reschedule.html",
        booking=booking,
        token=token,
        length=length,
        form=form,
        months=calendar_months(london_date(now), london_date(now + BOOKING_HORIZON)),
        weekday_headings=WEEKDAY_HEADINGS,
        today=london_date(now),
        days=days,
        chosen_day=chosen_day if chosen_day in days else None,
    )


def _save_new_time(
    token: str, booking: Booking, form: RescheduleForm, now: datetime
) -> ResponseReturnValue:
    """Move the call to the submitted time, then email both sides."""
    day = request.form.get("date", "")
    back = redirect(url_for("manage.reschedule", token=token, date=day or None))
    if not form.validate():
        flash(FORM_EXPIRED if form.csrf_failed else "Choose a time.", "error")
        return back
    new_start = public_views.parse_start(form.start.data)
    if new_start is None:
        flash("Choose a time.", "error")
        return back
    previous_start = booking.starts_at
    try:
        reschedule_booking(get_session(), booking, new_start, now=now)
    except BookingError as exc:
        flash(str(exc), "error")
        return back
    send_booking_emails(
        get_session(),
        get_mailer(),
        booking,
        get_settings(),
        Change.MOVED,
        previous_start=previous_start,
    )
    start = in_london(booking.starts_at)
    flash(f"Your call has moved to {start:%A} {start.day} {start:%B} at {start:%H:%M}.", "success")
    return _back(token)


def _date_from(raw: str | None) -> date | None:
    """A date from "2031-07-01", or None."""
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None
