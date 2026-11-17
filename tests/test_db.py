from unittest.mock import patch

from flask import Flask, g
from flask.testing import FlaskCliRunner

from career_hub.db import NAMING_CONVENTION, Base, get_database, get_session


def test_engine_uses_the_test_database(app: Flask) -> None:
    with app.app_context():
        url = get_database().engine.url

    assert url.drivername == "postgresql+psycopg"
    assert url.database is not None
    assert url.database.endswith("_test")


def test_one_session_per_app_context(app: Flask) -> None:
    with app.app_context():
        first = get_session()
        assert get_session() is first

    with app.app_context():
        assert get_session() is not first


def test_session_is_closed_at_teardown(app: Flask) -> None:
    ctx = app.app_context()
    ctx.push()
    session = get_session()

    with patch.object(session, "close", wraps=session.close) as close:
        ctx.pop()

    close.assert_called_once_with()


def test_no_session_is_created_when_unused(app: Flask) -> None:
    with app.app_context():
        assert "db_session" not in g


def test_models_use_the_naming_convention() -> None:
    assert Base.metadata.naming_convention == NAMING_CONVENTION


def test_db_commands_are_registered(runner: FlaskCliRunner) -> None:
    result = runner.invoke(args=["db", "--help"])

    assert result.exit_code == 0
    for name in ("upgrade", "downgrade", "revision", "current", "history"):
        assert name in result.output


def test_db_current_shows_the_head_revision(runner: FlaskCliRunner) -> None:
    result = runner.invoke(args=["db", "current"])

    assert result.exit_code == 0, result.output
    assert "(head)" in result.output


def test_db_history_lists_migrations(runner: FlaskCliRunner) -> None:
    result = runner.invoke(args=["db", "history"])

    assert result.exit_code == 0, result.output
    assert "initial empty schema" in result.output


def test_db_upgrade_at_head_is_a_no_op(runner: FlaskCliRunner) -> None:
    result = runner.invoke(args=["db", "upgrade"])

    assert result.exit_code == 0, result.output
