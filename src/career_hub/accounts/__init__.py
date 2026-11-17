"""The owner account: model, password hashing, sign-in and management commands."""

from typing import Any

from flask import Flask

from career_hub.accounts import cli, views
from career_hub.accounts.auth import current_user
from career_hub.accounts.forms import SignOutForm


def auth_context() -> dict[str, Any]:
    """Template values for the header: the signed-in user and a sign-out form."""
    user = current_user()
    return {
        "current_user": user,
        "sign_out_form": SignOutForm.from_request() if user is not None else None,
    }


def init_app(app: Flask) -> None:
    """Register the sign-in pages, the account commands and the header values."""
    cli.init_app(app)
    app.register_blueprint(views.bp)
    app.context_processor(auth_context)
