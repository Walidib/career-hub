"""Base class for forms, with CSRF protection built in."""

# timedelta: a length of time, such as timedelta(hours=1).
# Self: "an instance of whichever class this method is called on".
from collections.abc import Mapping
from datetime import timedelta
from typing import TYPE_CHECKING, Any, Self

# request: the incoming HTTP request. session: the signed cookie data.
from flask import request, session

# Markup: a string marked as safe HTML, which is what WTForms renders fields to.
from markupsafe import Markup
from wtforms import Field, Form
from wtforms.csrf.core import CSRFTokenField
from wtforms.csrf.session import SessionCSRF
from wtforms.meta import DefaultMeta

from career_hub.config import get_settings

# _typeshed only exists for type checkers, so it's imported only while mypy
# runs (TYPE_CHECKING is False when the app actually runs).
if TYPE_CHECKING:
    from _typeshed import SupportsItems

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
    # It extends DefaultMeta (WTForms' own options) so super() reaches them.
    class Meta(DefaultMeta):
        """WTForms options: turn on session-based CSRF tokens."""

        csrf = True
        csrf_class = SessionCSRF
        csrf_time_limit = CSRF_TIME_LIMIT

        def render_field(self, field: Field, render_kw: SupportsItems[str, Any]) -> Markup:
            """Render a field; the CSRF token without an id attribute.

            Every form's token is a field called csrf_token, and WTForms would
            give each one id="csrf_token". A page with several forms would then
            repeat that id, which confuses assistive technology. The token is
            hidden and has no label, so it doesn't need an id at all.
            (WTForms leaves out any attribute whose value is False.)
            """
            if field.type == "CSRFTokenField":
                # A new dict with the given options, plus id=False on top.
                render_kw = {**dict(render_kw.items()), "id": False}
            return super().render_field(field, render_kw)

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
