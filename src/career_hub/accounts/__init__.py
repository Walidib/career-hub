"""The owner account: model, password hashing, sign-in and management commands."""

# Any means "any type": used where values of different types share a dict.
from typing import Any

from flask import Flask

# A package's __init__.py runs when the package is first imported. Importing
# the submodules here makes `accounts.init_app(app)` set everything up.
from career_hub.accounts import cli, views
from career_hub.accounts.auth import current_user
from career_hub.accounts.forms import SignOutForm


# dict[str, Any]: a dictionary with string keys and values of any type.
def auth_context() -> dict[str, Any]:
    """Template values for the header: the signed-in user and a sign-out form."""
    user = current_user()
    # A dict literal: {"key": value, …}. Each key becomes a template variable.
    return {
        "current_user": user,
        "sign_out_form": SignOutForm.from_request() if user is not None else None,
    }


def init_app(app: Flask) -> None:
    """Register the sign-in pages, the account commands and the header values."""
    cli.init_app(app)
    app.register_blueprint(views.bp)
    # context_processor: Flask calls auth_context before rendering any template
    # and adds its dict to the template's variables.
    app.context_processor(auth_context)
