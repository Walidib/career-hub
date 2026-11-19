"""The public "Book a call" pages.

Each step is a normal link with its choices in the address (?length=30&date=…),
so the flow works without JavaScript, and the browser's Back button works.
Only the last step is a form (POST), protected by a CSRF token.
"""

from datetime import UTC, date, datetime, timedelta
from http import HTTPStatus

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask.typing import ResponseReturnValue
from werkzeug.wrappers import Response

from career_hub.booking.emails import send_booking_emails
from career_hub.booking.formatting import (
    METHOD_HINTS,
    METHOD_LABELS,
    WEEKDAY_HEADINGS,
    by_london_day,
    calendar_months,
    in_london,
)
from career_hub.booking.forms import BookingDetailsForm
from career_hub.booking.models import Booking, CallMethod
from career_hub.booking.open_times import find_open_times, london_date
from career_hub.booking.rules import BOOKING_HORIZON, CALL_LENGTHS
from career_hub.booking.service import (
    BookingRequest,
    DailyLimitReachedError,
    InvalidBookingDetailsError,
    SlotTakenError,
    SlotUnavailableError,
    TooManyUpcomingError,
    create_booking,
)
from career_hub.config import Settings, get_settings
from career_hub.db import get_session
from career_hub.mail import get_mailer
from career_hub.owner import no_store
from career_hub.security import limiter

bp = Blueprint("booking", __name__, url_prefix="/book")
# Availability changes all the time, and the later steps show personal details.
bp.after_request(no_store)

# Where the confirmation page finds the booking it should show, and whether
# its confirmation email went out.
CONFIRMATION_KEY = "booking_confirmation"
EMAIL_SENT_KEY = "booking_email_sent"
DEFAULT_LENGTH = timedelta(minutes=30)

# Rate limits on the booking form, per IP address (docs/booking.md, section 3).
# Every submission counts towards the first, so a script can't hammer the
# form; typing mistakes and a time taken meanwhile still leave plenty of room.
SUBMISSION_LIMITS = "20 per hour; 50 per day"
# Only bookings actually made count towards the second, so one visitor can't
# fill a whole day (5 calls) or book under many made-up addresses. It's 4,
# not 3, so a booker's 4th try with the same email reaches the clearer
# "you already have 3 upcoming calls" message instead of this limit.
BOOKINGS_MADE_LIMITS = "4 per day"
HONEYPOT_REFUSED = "Your booking couldn't be sent. Please try again."


def utc_now() -> datetime:
    """The current time. A separate function so tests can replace it."""
    return datetime.now(UTC)


def available_methods(settings: Settings) -> list[CallMethod]:
    """The call methods the owner has set up: phone needs a number, video an invite address."""
    methods = []
    if settings.owner_phone:
        methods.append(CallMethod.PHONE)
    if settings.invite_email:
        methods += [CallMethod.GOOGLE_MEET, CallMethod.TEAMS]
    return methods


# --- reading the choices from the address ----------------------------------------------


def _length_from(raw: str | None) -> timedelta | None:
    """The call length from "30" (minutes), or None if missing or not allowed."""
    if raw is None or not raw.isdigit():
        return None
    length = timedelta(minutes=int(raw))
    return length if length in CALL_LENGTHS else None


def _date_from(raw: str | None) -> date | None:
    """A date from "2031-07-01", or None if missing or malformed."""
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


def parse_start(raw: str | None) -> datetime | None:
    """A UTC start time from "2031-07-01T09:00:00+00:00", or None if malformed."""
    try:
        moment = datetime.fromisoformat(raw) if raw else None
    except ValueError:
        return None
    # A time without a time zone ("naive") is ambiguous, so it isn't accepted.
    if moment is None or moment.tzinfo is None:
        return None
    return moment.astimezone(UTC)


def _minutes(length: timedelta) -> int:
    """A length as whole minutes, for the address: 30 minutes -> 30."""
    return int(length.total_seconds()) // 60


# --- the pages ----------------------------------------------------------------------------


@bp.get("/")
def page() -> ResponseReturnValue:
    """Choose a length, then a day, then a time."""
    methods = available_methods(get_settings())
    length = _length_from(request.args.get("length"))
    days: dict[date, list[datetime]] = {}
    chosen_day = None
    if length and methods:
        days = by_london_day(find_open_times(get_session(), length=length, now=utc_now()))
        chosen_day = _date_from(request.args.get("date"))
        # A day with no open times (or a made-up date) goes back to the day list.
        if chosen_day not in days:
            chosen_day = None
    now = utc_now()
    return render_template(
        "booking/book.html",
        bookable=bool(methods),
        # The calendar covers today to the end of the booking horizon.
        months=calendar_months(london_date(now), london_date(now + BOOKING_HORIZON)),
        weekday_headings=WEEKDAY_HEADINGS,
        today=london_date(now),
        lengths=CALL_LENGTHS,
        length=length,
        minutes=_minutes(length) if length else None,
        days=days,
        chosen_day=chosen_day,
    )


def _details_form(length: timedelta, start: datetime) -> BookingDetailsForm:
    """The details form, with the method choices the owner has set up."""
    form = BookingDetailsForm.from_request(
        {"start": start.isoformat(), "length": str(_minutes(length))}
    )
    # A list of (value, label) pairs: the placeholder first, then each method.
    form.method.choices = [("", "Choose how to talk…")] + [
        (method.value, METHOD_LABELS[method]) for method in available_methods(get_settings())
    ]
    return form


def _back_to_times(length: timedelta, start: datetime, message: str) -> ResponseReturnValue:
    """Explain why a time can't be booked, and return to that day's times."""
    flash(message, "error")
    day = in_london(start).date().isoformat()
    return redirect(url_for("booking.page", length=_minutes(length), date=day))


def _booking_made(response: Response) -> bool:
    """True if this submission made a booking (it redirects to the confirmation page)."""
    return response.status_code == HTTPStatus.FOUND and response.location == url_for(
        "booking.confirmed"
    )


# Two @limiter.limit decorators: both limits apply, each with its own count.
# methods=["POST"] counts submissions only, so viewing the form is free.
# deduct_when=_booking_made counts a submission only when that function
# returns True for its response. Once a limit is reached, Flask-Limiter
# answers 429 Too Many Requests (the "Too many attempts" page) without
# running the view.
@bp.route("/details", methods=["GET", "POST"])
@limiter.limit(SUBMISSION_LIMITS, methods=["POST"])
@limiter.limit(BOOKINGS_MADE_LIMITS, methods=["POST"], deduct_when=_booking_made)
def details() -> ResponseReturnValue:
    """How to talk and who you are; booking happens when this is submitted."""
    # On GET the choice is in the address; on POST it's in the hidden fields.
    source = request.form if request.method == "POST" else request.args
    length = _length_from(source.get("length"))
    start = parse_start(source.get("start"))
    day = _date_from(source.get("date"))
    if length and day and not source.get("start"):
        # The time list was submitted without choosing: ask again on that day.
        flash("Choose a time.", "error")
        return redirect(url_for("booking.page", length=_minutes(length), date=day.isoformat()))
    if length is None or start is None or not available_methods(get_settings()):
        return redirect(url_for("booking.page"))

    form = _details_form(length, start)
    if request.method == "GET":
        # Check the time is still open before asking for details.
        if start not in find_open_times(get_session(), length=length, now=utc_now()):
            return _back_to_times(length, start, str(SlotUnavailableError()))
        return _render_details(form, length, start)

    if not form.validate():
        if form.csrf_failed:
            flash("The form expired. Please try again.", "error")
        return _render_details(form, length, start), 400 if form.csrf_failed else 200
    if form.website.data:
        # The hidden honeypot field was filled in: almost certainly a bot.
        # Book nothing, log it, and show a neutral message (no hint about why).
        current_app.logger.warning("Booking form refused: honeypot field filled in")
        flash(HONEYPOT_REFUSED, "error")
        form.website.data = ""
        return _render_details(form, length, start), 400

    booking_request = BookingRequest(
        starts_at=start,
        length=length,
        method=CallMethod(form.method.data),
        name=form.name.data or "",
        email=form.email.data or "",
        company=form.company.data or "",
        hiring_role=form.hiring_role.data,
        message=form.message.data,
    )
    try:
        booking = create_booking(get_session(), booking_request, now=utc_now())
    except (SlotTakenError, SlotUnavailableError, DailyLimitReachedError) as exc:
        # The time can't be had: choose another, keeping the same day and length.
        return _back_to_times(length, start, str(exc))
    except (TooManyUpcomingError, InvalidBookingDetailsError) as exc:
        # The time is fine, but the details aren't: stay on the form.
        flash(str(exc), "error")
        return _render_details(form, length, start)

    # The booking is saved; now the emails. A mail failure doesn't undo it.
    emails_sent = send_booking_emails(get_session(), get_mailer(), booking, get_settings())
    session[CONFIRMATION_KEY] = booking.id
    session[EMAIL_SENT_KEY] = emails_sent
    return redirect(url_for("booking.confirmed"))


def _render_details(form: BookingDetailsForm, length: timedelta, start: datetime) -> str:
    """Render the details step."""
    return render_template(
        "booking/details.html",
        form=form,
        start=start,
        length=length,
        minutes=_minutes(length),
        # (label, hint) for each offered method, shown as notes under the list.
        hints=[
            (METHOD_LABELS[method], METHOD_HINTS[method])
            for method in available_methods(get_settings())
        ],
    )


@bp.get("/confirmed")
def confirmed() -> ResponseReturnValue:
    """The booking just made by this visitor (found through their session)."""
    booking_id = session.get(CONFIRMATION_KEY)
    booking = get_session().get(Booking, booking_id) if isinstance(booking_id, int) else None
    if booking is None:
        return redirect(url_for("booking.page"))
    if booking.email is None:
        # The details have already been removed (CH-030): nothing private to show.
        abort(404)
    return render_template(
        "booking/confirmed.html",
        booking=booking,
        method_label=METHOD_LABELS[booking.method],
        # .get(key, True): pages from before emails were sent assume success.
        email_sent=session.get(EMAIL_SENT_KEY, True),
        length=booking.ends_at - booking.starts_at,
    )
