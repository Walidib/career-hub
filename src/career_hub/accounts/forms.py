"""Sign-in and sign-out forms."""

from wtforms import EmailField, PasswordField
from wtforms.validators import DataRequired, Length

from career_hub.accounts.models import EMAIL_MAX_LENGTH
from career_hub.accounts.passwords import MAX_PASSWORD_LENGTH
from career_hub.forms import SecureForm


class SignInForm(SecureForm):
    """Email and password.

    Only checks that both are filled in; whether they match an account is
    decided by accounts.service.authenticate.
    """

    email = EmailField(
        "Email",
        validators=[DataRequired(), Length(max=EMAIL_MAX_LENGTH)],
        render_kw={"autocomplete": "username"},
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(max=MAX_PASSWORD_LENGTH)],
        render_kw={"autocomplete": "current-password"},
    )


class SignOutForm(SecureForm):
    """No fields: only the CSRF token, so another site can't sign the owner out."""
