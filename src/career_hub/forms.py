"""Base class for forms, with CSRF protection built in."""

# timedelta: a length of time, such as timedelta(hours=1).
# Self: "an instance of whichever class this method is called on".
from collections.abc import Mapping
from datetime import timedelta
from typing import Any, Self

# request: the incoming HTTP request. session: the signed cookie data.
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

    # A class inside a class: WTForms reads its options from this inner Meta class.
    class Meta:
        """WTForms options: turn on session-based CSRF tokens."""

        csrf = True
        csrf_class = SessionCSRF
        csrf_time_limit = CSRF_TIME_LIMIT

    @classmethod
    # Returns Self, so SignInForm.from_request() is typed as a SignInForm.
    def from_request(cls, data: Mapping[str, Any] | None = None) -> Self:
        """Build the form for the current request.

        On POST it is filled with the submitted data, ready for validate();
        on GET it starts empty, or with `data` (field name -> starting value).
        """
        # request.form holds the submitted form fields; None means "nothing submitted".
        formdata = request.form if request.method == "POST" else None
        return cls(
            formdata=formdata,
            # WTForms uses `data` only for fields that weren't submitted.
            data=data,
            meta={
                # Tokens are signed with SECRET_KEY; .encode() turns the string into bytes.
                "csrf_secret": get_settings().secret_key.encode(),
                "csrf_context": session,
            },
        )

    @property
    def csrf_failed(self) -> bool:
        """True when validation failed because the CSRF token was missing, wrong or expired."""
        # errors is a list; bool() of a list is True when it isn't empty.
        return bool(self.csrf_token.errors)
