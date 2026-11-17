"""Base class for forms, with CSRF protection built in."""

from datetime import timedelta
from typing import Self

from flask import request, session
from wtforms import Form
from wtforms.csrf.core import CSRFTokenField
from wtforms.csrf.session import SessionCSRF

from career_hub.config import get_settings

CSRF_TIME_LIMIT = timedelta(hours=1)


class SecureForm(Form):
    """A WTForms form that checks a CSRF token on every submission.

    Each rendered form carries a hidden `csrf_token` field. The token is tied to
    the visitor's signed session and expires after CSRF_TIME_LIMIT, so another
    site can't submit the form on the visitor's behalf. Templates must render
    `{{ form.csrf_token }}` inside the <form>.
    """

    # Added by WTForms when CSRF is on; declared here so mypy knows about it.
    csrf_token: CSRFTokenField

    class Meta:
        """WTForms options: turn on session-based CSRF tokens."""

        csrf = True
        csrf_class = SessionCSRF
        csrf_time_limit = CSRF_TIME_LIMIT

    @classmethod
    def from_request(cls) -> Self:
        """Build the form for the current request.

        On POST it is filled with the submitted data, ready for validate();
        on GET it starts empty.
        """
        formdata = request.form if request.method == "POST" else None
        return cls(
            formdata=formdata,
            meta={
                "csrf_secret": get_settings().secret_key.encode(),
                "csrf_context": session,
            },
        )

    @property
    def csrf_failed(self) -> bool:
        """True when validation failed because the CSRF token was missing, wrong or expired."""
        return bool(self.csrf_token.errors)
