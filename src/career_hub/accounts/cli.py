"""`flask create-owner` and `flask set-owner-password`.

The password is always typed at a hidden prompt, never passed as an
argument, so it doesn't end up in shell history.
"""

import click
from flask import Flask
from flask.cli import with_appcontext

from career_hub.accounts.passwords import WeakPasswordError
from career_hub.accounts.service import AccountError, create_owner, set_owner_password
from career_hub.db import get_session


def _prompt_password() -> str:
    password: str = click.prompt("Password", hide_input=True, confirmation_prompt="Repeat password")
    return password


@click.command("create-owner")
@with_appcontext
@click.option("--email", prompt=True, help="The owner's email address, used to sign in.")
def create_owner_command(email: str) -> None:
    """Create the site owner's account (only one is allowed)."""
    try:
        user = create_owner(get_session(), email=email, password=_prompt_password())
    except (AccountError, WeakPasswordError) as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(f"Created owner account for {user.email}.")


@click.command("set-owner-password")
@with_appcontext
@click.option("--email", prompt=True, help="The owner's email address.")
def set_owner_password_command(email: str) -> None:
    """Set a new password for the owner's account."""
    try:
        user = set_owner_password(get_session(), email=email, password=_prompt_password())
    except (AccountError, WeakPasswordError) as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(f"Password updated for {user.email}.")


def init_app(app: Flask) -> None:
    app.cli.add_command(create_owner_command)
    app.cli.add_command(set_owner_password_command)
