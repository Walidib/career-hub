"""Forms for the owner's availability page."""

from typing import Any

from wtforms import BooleanField, DateField, Form, FormField, StringField, TimeField

# FieldList repeats a field (here, one sub-form per weekday).
from wtforms.fields import FieldList
from wtforms.validators import DataRequired, Length, Optional, ValidationError

from career_hub.booking.models import REASON_MAX_LENGTH
from career_hub.booking.rules import WEEKDAY_NAMES
from career_hub.forms import SecureForm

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
