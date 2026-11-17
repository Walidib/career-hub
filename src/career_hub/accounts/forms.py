"""Sign-in and sign-out forms."""

# Field types: each becomes an <input> of the matching type when rendered.
from wtforms import EmailField, PasswordField

# Validators run on validate(): DataRequired = not empty, Length = size limits.
from wtforms.validators import DataRequired, Length

from career_hub.accounts.models import EMAIL_MAX_LENGTH
from career_hub.accounts.passwords import MAX_PASSWORD_LENGTH
from career_hub.forms import SecureForm


class SignInForm(SecureForm):
    """Email and password.

    Only checks that both are filled in; whether they match an account is
    decided by accounts.service.authenticate.
    """

    # Fields are class attributes. WTForms turns each into a field object on
    # the form, so `form.email.data` is what the visitor typed.
    email = EmailField(
        "Email",  # the label shown next to the input
        validators=[DataRequired(), Length(max=EMAIL_MAX_LENGTH)],
        # render_kw adds HTML attributes: autocomplete helps password managers.
        render_kw={"autocomplete": "username"},
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(max=MAX_PASSWORD_LENGTH)],
        render_kw={"autocomplete": "current-password"},
    )


# A class can have a docstring as its only content; nothing else is needed.
class SignOutForm(SecureForm):
    """No fields: only the CSRF token, so another site can't sign the owner out."""
