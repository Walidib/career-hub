"""`flask create-owner` and `flask set-owner-password`.

The password is always typed at a hidden prompt, never passed as an
argument, so it doesn't end up in shell history.
"""

# click: the library Flask's `flask` command line is built on.
import click
from flask import Flask

# with_appcontext: a decorator that runs a command inside the Flask app.
from flask.cli import with_appcontext

from career_hub.accounts.passwords import WeakPasswordError
from career_hub.accounts.service import AccountError, create_owner, set_owner_password
from career_hub.db import get_session


def _prompt_password() -> str:
    """Ask for the password twice at a hidden prompt and return it.

    Click keeps asking until both entries match, and never echoes what is typed.
    """
    # click.prompt asks a question in the terminal and returns the answer.
    # hide_input hides the typing; confirmation_prompt asks a second time to compare.
    password: str = click.prompt("Password", hide_input=True, confirmation_prompt="Repeat password")
    return password


# Decorators run bottom to top, each wrapping the function below it:
# - @click.command turns the function into a command named `create-owner`,
#   so it runs as `flask create-owner`. Its docstring becomes the --help text.
# - @with_appcontext starts a Flask app context before the function runs,
#   so get_session() and the app's settings are available inside it.
# - @click.option adds an --email option. prompt=True asks for the email
#   when the option isn't given; help= is shown by `flask create-owner --help`.
#   Click passes the value to the function as the `email` argument.
@click.command("create-owner")
@with_appcontext
@click.option("--email", prompt=True, help="The owner's email address, used to sign in.")
def create_owner_command(email: str) -> None:
    """Create the site owner's account (only one is allowed)."""
    try:
        user = create_owner(get_session(), email=email, password=_prompt_password())
    except (AccountError, WeakPasswordError) as exc:
        # ClickException prints "Error: <message>" and exits with code 1,
        # without a traceback. `from None` hides the original exception.
        raise click.ClickException(str(exc)) from None
    # click.echo is click's print(): it works the same in terminals and tests.
    click.echo(f"Created owner account for {user.email}.")


# The same decorators as create-owner: a `flask set-owner-password` command,
# run inside an app context, with an --email option that is prompted for.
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
    """Add both commands to the app's `flask` command line."""
    app.cli.add_command(create_owner_command)
    app.cli.add_command(set_owner_password_command)
