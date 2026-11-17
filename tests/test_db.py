"""The database layer: engine, per-request sessions, naming and `flask db` commands."""

from unittest.mock import patch

from flask import Flask, g
from flask.testing import FlaskCliRunner

from career_hub.db import NAMING_CONVENTION, Base, get_database, get_session


def test_engine_uses_the_test_database(app: Flask) -> None:
    """During tests the app talks to the `_test` database with the psycopg driver."""
    with app.app_context():
        url = get_database().engine.url

    assert url.drivername == "postgresql+psycopg"
    assert url.database is not None
    assert url.database.endswith("_test")


def test_one_session_per_app_context(app: Flask) -> None:
    """A request reuses one session, and the next request gets a new one."""
    with app.app_context():
        first = get_session()
        assert get_session() is first

    with app.app_context():
        assert get_session() is not first


def test_session_is_closed_at_teardown(app: Flask) -> None:
    """The session is closed when the request (app context) ends."""
    ctx = app.app_context()
    ctx.push()
    session = get_session()

    # patch.object swaps session.close for a mock that records its calls but
    # still runs the real close (wraps=). The original is restored afterwards.
    with patch.object(session, "close", wraps=session.close) as close:
        ctx.pop()

    close.assert_called_once_with()


def test_no_session_is_created_when_unused(app: Flask) -> None:
    """Requests that don't use the database don't open a session."""
    with app.app_context():
        assert "db_session" not in g


def test_models_use_the_naming_convention() -> None:
    """Constraint names follow the convention, so migrations can refer to them."""
    assert Base.metadata.naming_convention == NAMING_CONVENTION


def test_db_commands_are_registered(runner: FlaskCliRunner) -> None:
    """`flask db --help` lists every migration command."""
    result = runner.invoke(args=["db", "--help"])

    assert result.exit_code == 0
    for name in ("upgrade", "downgrade", "revision", "current", "history"):
        assert name in result.output


def test_db_current_shows_the_head_revision(runner: FlaskCliRunner) -> None:
    """`flask db current` shows the test database at the latest migration."""
    result = runner.invoke(args=["db", "current"])

    assert result.exit_code == 0, result.output
    assert "(head)" in result.output


def test_db_history_lists_migrations(runner: FlaskCliRunner) -> None:
    """`flask db history` lists the migrations."""
    result = runner.invoke(args=["db", "history"])

    assert result.exit_code == 0, result.output
    assert "initial empty schema" in result.output


def test_db_upgrade_at_head_is_a_no_op(runner: FlaskCliRunner) -> None:
    """Upgrading a database that is already up to date succeeds and changes nothing."""
    result = runner.invoke(args=["db", "upgrade"])

    assert result.exit_code == 0, result.output
