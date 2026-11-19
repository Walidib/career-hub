"""The owner's availability page: weekly hours and blocked dates."""

from datetime import time

from flask import Blueprint, flash, redirect, render_template, url_for
from flask.typing import ResponseReturnValue

from career_hub.accounts.auth import owner_required
from career_hub.booking.availability import (
    AvailabilityError,
    Hours,
    block_date,
    set_weekly_hours,
    today_in_london,
    unblock_date,
    upcoming_blocked_dates,
    weekly_hours,
)
from career_hub.booking.forms import BlockDateForm, UnblockDateForm, WeeklyHoursForm
from career_hub.booking.rules import WEEKDAY_NAMES
from career_hub.db import get_session
from career_hub.owner import no_store

# Every route here is under /owner/availability.
bp = Blueprint("availability", __name__, url_prefix="/owner/availability")
# Reuse the owner pages' "don't cache" rule for this blueprint's responses too.
bp.after_request(no_store)

FORM_EXPIRED = "The form expired. Please try again."
# Shown in an unavailable day's time boxes, ready for when it's ticked.
DEFAULT_HOURS: Hours = (time(10), time(18))


def _hours_form_data() -> dict[str, list[dict[str, object]]]:
    """The current weekly hours, in the shape WeeklyHoursForm expects."""
    hours = weekly_hours(get_session())
    rows: list[dict[str, object]] = []
    for weekday in range(7):
        # .get(key, default): the weekday's hours, or the defaults if it has none.
        starts, ends = hours.get(weekday, DEFAULT_HOURS)
        rows.append({"available": weekday in hours, "starts": starts, "ends": ends})
    return {"days": rows}


def _render(
    hours_form: WeeklyHoursForm | None = None,
    block_form: BlockDateForm | None = None,
    status: int = 200,
) -> ResponseReturnValue:
    """Render the page, keeping a submitted form (with its errors) if given."""
    return render_template(
        "booking/availability.html",
        hours_form=hours_form or WeeklyHoursForm.from_request(_hours_form_data()),
        block_form=block_form or BlockDateForm.from_request(),
        unblock_form=UnblockDateForm.from_request(),
        weekday_names=WEEKDAY_NAMES,
        blocked=upcoming_blocked_dates(get_session(), today=today_in_london()),
    ), status


@bp.get("/")
@owner_required
def page() -> ResponseReturnValue:
    """Show the weekly hours and the blocked dates."""
    return _render()


@bp.post("/hours")
@owner_required
def save_hours() -> ResponseReturnValue:
    """Save the weekly hours form."""
    form = WeeklyHoursForm.from_request()
    if not form.validate():
        if form.csrf_failed:
            flash(FORM_EXPIRED, "error")
            return _render(status=400)
        return _render(hours_form=form)

    # Build {weekday: (starts, ends)} for the ticked days only.
    # enumerate() numbers the rows 0, 1, 2 … alongside each row.
    hours: dict[int, Hours] = {}
    for weekday, row in enumerate(form.days.entries):
        day = row.form
        if day.available.data and day.starts.data and day.ends.data:
            hours[weekday] = (day.starts.data, day.ends.data)
    try:
        set_weekly_hours(get_session(), hours)
    except AvailabilityError as exc:
        flash(str(exc), "error")
        return _render(hours_form=form)
    flash("Weekly hours saved.", "success")
    return redirect(url_for("availability.page"))


@bp.post("/blocked")
@owner_required
def add_blocked_date() -> ResponseReturnValue:
    """Block the date chosen in the form."""
    form = BlockDateForm.from_request()
    if not form.validate() or form.day.data is None:
        if form.csrf_failed:
            flash(FORM_EXPIRED, "error")
            return _render(status=400)
        return _render(block_form=form)
    try:
        blocked = block_date(
            get_session(), form.day.data, form.reason.data, today=today_in_london()
        )
    except AvailabilityError as exc:
        flash(str(exc), "error")
        return _render(block_form=form)
    flash(f"{blocked.day:%A} {blocked.day.day} {blocked.day:%B %Y} is now blocked.", "success")
    return redirect(url_for("availability.page"))


# <int:blocked_id> only matches whole numbers and passes them as an int.
@bp.post("/blocked/<int:blocked_id>/remove")
@owner_required
def remove_blocked_date(blocked_id: int) -> ResponseReturnValue:
    """Unblock a date (the "Remove" button)."""
    if not UnblockDateForm.from_request().validate():
        flash(FORM_EXPIRED, "error")
        return _render(status=400)
    unblock_date(get_session(), blocked_id)
    flash("Date unblocked.", "success")
    return redirect(url_for("availability.page"))
