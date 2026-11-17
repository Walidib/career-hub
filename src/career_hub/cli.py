"""`flask db ...` commands, wrapping Alembic with the app's own settings."""

from __future__ import annotations

# sys.stdout: where print() output goes.
import sys

# files("career_hub") locates the installed package's folder, wherever it is.
from importlib.resources import files

# click: the library Flask's `flask` command line is built on.
import click

# alembic.command has one function per Alembic command (upgrade, revision …).
from alembic import command
from alembic.config import Config
from flask import Flask
from flask.cli import AppGroup

from career_hub.config import get_settings

# A group of commands under `flask db`. An AppGroup is a click group whose
# commands automatically run inside a Flask app context.
db_cli = AppGroup("db", help="Database migrations (Alembic).")

# Names new migration files like 2026_11_17_1915-<id>_<message>.py, so they sort by date.
# %(year)d is a placeholder; %% escapes the % because Alembic's config treats % specially.
# .2d pads to two digits, so May is 05.
FILE_TEMPLATE = "%%(year)d_%%(month).2d_%%(day).2d_%%(hour).2d%%(minute).2d-%%(rev)s_%%(slug)s"


def alembic_config(database_url: str | None = None) -> Config:
    """Alembic config built in code, so no alembic.ini is needed.

    Uses the running app's database unless a URL is passed (tests pass one).

    The migrations live inside the package, so they ship in the production
    image along with the code.
    """
    # Pass stdout explicitly: Alembic's default is bound at import time, which
    # bypasses later redirection (for example Click's test runner).
    config = Config(stdout=sys.stdout)
    # The / operator joins path parts, like os.path.join; str() turns the path into text.
    config.set_main_option("script_location", str(files("career_hub") / "migrations"))
    config.set_main_option("file_template", FILE_TEMPLATE)
    # Lint and format each new migration file, so it passes pre-commit as generated.
    config.set_section_option("post_write_hooks", "hooks", "ruff_fix, ruff_format")
    # Looping over pairs and unpacking each one: name, args = ("ruff_fix", "check --fix").
    for name, args in (("ruff_fix", "check --fix"), ("ruff_format", "format")):
        config.set_section_option("post_write_hooks", f"{name}.type", "module")
        config.set_section_option("post_write_hooks", f"{name}.module", "ruff")
        config.set_section_option(
            "post_write_hooks", f"{name}.options", f"{args} REVISION_SCRIPT_FILENAME"
        )
    # attributes is a dict passed through to migrations/env.py.
    config.attributes["database_url"] = database_url or get_settings().database_url
    return config


# @db_cli.command adds `flask db upgrade` to the group.
# @click.argument is a positional value (`flask db upgrade <revision>`),
#   defaulting to "head", the latest migration.
# @click.option("--sql", is_flag=True) is an on/off switch: present means True.
@db_cli.command("upgrade")
@click.argument("revision", default="head")
@click.option("--sql", is_flag=True, help="Print the SQL instead of running it.")
def upgrade(revision: str, sql: bool) -> None:
    """Upgrade the database to REVISION (default: the latest)."""
    command.upgrade(alembic_config(), revision, sql=sql)


# "-1" means one migration back; "base" would undo them all.
@db_cli.command("downgrade")
@click.argument("revision", default="-1")
def downgrade(revision: str) -> None:
    """Downgrade the database to REVISION (default: one step back)."""
    command.downgrade(alembic_config(), revision)


# -m/--message is required: Alembic uses it in the new file's name.
@db_cli.command("revision")
@click.option("-m", "--message", required=True, help="Short description of the change.")
@click.option("--autogenerate", is_flag=True, help="Compare the models with the database.")
def revision(message: str, autogenerate: bool) -> None:
    """Create a new migration file."""
    command.revision(alembic_config(), message=message, autogenerate=autogenerate)


@db_cli.command("current")
def current() -> None:
    """Show the revision the database is at."""
    command.current(alembic_config(), verbose=True)


@db_cli.command("history")
def history() -> None:
    """List all migrations."""
    command.history(alembic_config())


def init_app(app: Flask) -> None:
    """Add the `flask db` command group to the app."""
    app.cli.add_command(db_cli)
