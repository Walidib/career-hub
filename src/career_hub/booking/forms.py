"""Forms for the booking pages: the owner's availability and bookings, and the booker's."""

from typing import Any

from wtforms import (
    BooleanField,
    DateField,
    EmailField,
    Form,
    FormField,
    HiddenField,
    SelectField,
    StringField,
    TextAreaField,
    TimeField,
)

# FieldList repeats a field (here, one sub-form per weekday).
from wtforms.fields import FieldList
from wtforms.validators import (
    DataRequired,
    Email,
    Length,
    Optional,
    ValidationError,
)

from career_hub.booking.models import (
    CANCEL_REASON_MAX_LENGTH,
    COMPANY_MAX_LENGTH,
    EMAIL_MAX_LENGTH,
    HIRING_ROLE_MAX_LENGTH,
    MESSAGE_MAX_LENGTH,
    NAME_MAX_LENGTH,
    REASON_MAX_LENGTH,
)
from career_hub.booking.rules import WEEKDAY_NAMES
from career_hub.forms import SecureForm


def strip_spaces(value: str | None) -> str | None:
    """Remove spaces at both ends, so a pasted " ada@example.com " is accepted.

    Used as a WTForms filter: filters run on the submitted value before the
    validators see it. The value is None when the field wasn't submitted.
    """
    return value.strip() if value else value


# Browsers show <input type="time"> with this step in seconds: 900 = 15 minutes.
QUARTER_HOUR_STEP = {"step": 900}


class DayHoursForm(Form):
    """One weekday's row: available or not, and its start and end times.

    A plain Form (not SecureForm): it lives inside WeeklyHoursForm, whose
    CSRF token covers the whole submission.
    """

    available = BooleanField("Available")
    # Optional(): an empty time is allowed here; WeeklyHoursForm checks that
    # available days have both times.
    starts = TimeField("From", validators=[Optional()], render_kw=QUARTER_HOUR_STEP)
    ends = TimeField("To", validators=[Optional()], render_kw=QUARTER_HOUR_STEP)


class WeeklyHoursForm(SecureForm):
    """All seven weekdays, Monday first."""

    # FormField embeds DayHoursForm; FieldList repeats it, always 7 times.
    days = FieldList(FormField(DayHoursForm), min_entries=7, max_entries=7)

    # WTForms calls a method named validate_<field name> after that field's own
    # checks. Raising ValidationError adds the message to the field's errors.
    def validate_days(self, field: FieldList[Any]) -> None:
        """Check every available day has quarter-hour times, ending after they start."""
        # zip pairs each weekday name with its row: ("Monday", row0), ("Tuesday", row1) …
        for name, row in zip(WEEKDAY_NAMES, field.entries, strict=True):
            day = row.form
            if not day.available.data:
                continue
            starts, ends = day.starts.data, day.ends.data
            if starts is None or ends is None:
                msg = f"{name}: enter a start and an end time, or untick Available."
                raise ValidationError(msg)
            if starts >= ends:
                msg = f"{name}: the end time must be after the start time."
                raise ValidationError(msg)
            # `x % 15` is the remainder after dividing by 15; non-zero means off the quarter hour.
            if starts.minute % 15 or ends.minute % 15:
                msg = f"{name}: use times on the quarter hour, such as 10:00 or 17:45."
                raise ValidationError(msg)


class BlockDateForm(SecureForm):
    """Block a whole date, with an optional note only the owner sees."""

    day = DateField("Date", validators=[DataRequired(message="Choose a date.")])
    reason = StringField(
        "Reason (optional, only you see it)",
        validators=[Optional(), Length(max=REASON_MAX_LENGTH)],
    )


class UnblockDateForm(SecureForm):
    """No fields: only the CSRF token, for each "Remove" button."""


class BookingDetailsForm(SecureForm):
    """The last step: how to talk, and the booker's details.

    The chosen time and length travel in hidden fields; the view checks them
    again, so a changed hidden value can't book an unavailable time.
    """

    start = HiddenField(validators=[DataRequired()])
    length = HiddenField(validators=[DataRequired()])
    # The choices depend on the settings (phone, invite address), so the view
    # sets them before validating.
    # A drop-down list. Its first choice is an empty placeholder, so
    # DataRequired refuses the form until a real method is picked.
    method = SelectField(
        "How would you like to talk?",
        choices=[],
        validators=[DataRequired(message="Choose how you'd like to talk.")],
    )
    name = StringField(
        "Your name",
        # filters=[...]: clean the value before validating (see strip_spaces).
        filters=[strip_spaces],
        validators=[DataRequired(), Length(max=NAME_MAX_LENGTH)],
        render_kw={"autocomplete": "name"},
    )
    email = EmailField(
        "Email",
        filters=[strip_spaces],
        validators=[
            DataRequired(),
            Email(message="Enter a valid email address."),
            Length(max=EMAIL_MAX_LENGTH),
        ],
        render_kw={"autocomplete": "email"},
    )
    company = StringField(
        "Company",
        filters=[strip_spaces],
        validators=[DataRequired(), Length(max=COMPANY_MAX_LENGTH)],
        render_kw={"autocomplete": "organization"},
    )
    hiring_role = StringField(
        "Role you're hiring for (optional)",
        filters=[strip_spaces],
        validators=[Optional(), Length(max=HIRING_ROLE_MAX_LENGTH)],
    )
    message = TextAreaField(
        "Anything I should know? (optional)",
        validators=[Optional(), Length(max=MESSAGE_MAX_LENGTH)],
        render_kw={"rows": 4, "maxlength": MESSAGE_MAX_LENGTH},
    )
    # The honeypot: a field people never see (it's moved off-screen), so it's
    # always empty when a person submits the form. Spam bots fill in every
    # field they find, especially one called "website". The view refuses the
    # form when it has a value. tabindex=-1 keeps keyboard users out of it, and
    # autocomplete="off" stops browsers from filling it in.
    website = StringField(
        "Leave this empty",
        validators=[Optional()],
        render_kw={"tabindex": "-1", "autocomplete": "off"},
    )


class CancelBookingForm(SecureForm):
    """No fields: only the CSRF token, for the "Cancel this call" button."""


class OwnerCancelForm(SecureForm):
    """The owner cancels a call, with an optional reason for the booker."""

    reason = TextAreaField(
        "Reason (optional, included in the email to the recruiter or hiring manager)",
        # Optional() stops the other validators when the box is left empty.
        validators=[Optional(), Length(max=CANCEL_REASON_MAX_LENGTH)],
        # maxlength makes the browser stop typing at the limit, too.
        render_kw={"rows": 3, "maxlength": CANCEL_REASON_MAX_LENGTH},
    )


class RescheduleForm(SecureForm):
    """The new start time, chosen from the day's radio buttons."""

    # The template renders the radio buttons itself; the view checks the value is
    # a real open time, so no list of choices is needed here.
    start = StringField("New start time", validators=[DataRequired(message="Choose a time.")])
