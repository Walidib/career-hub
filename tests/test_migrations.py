"""Migrations apply cleanly, reverse cleanly, and match the models."""

from collections.abc import Iterator

import pytest
from alembic import command
from sqlalchemy import Engine, create_engine, inspect
from sqlalchemy.engine import make_url

from career_hub.cli import alembic_config
from tests.conftest import drop_database, recreate_database


@pytest.fixture
def scratch_url(database_url: str, engine: Engine) -> Iterator[str]:
    """A separate empty database, so these tests can't disturb the shared one."""
    url = make_url(database_url)
    scratch = url.set(database=f"{url.database}_migrations_test")
    rendered = scratch.render_as_string(hide_password=False)
    recreate_database(rendered)
    yield rendered
    drop_database(rendered)


def _tables(database_url: str) -> set[str]:
    """Names of the tables in a database."""
    engine = create_engine(database_url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_downgrade_upgrade(scratch_url: str) -> None:
    """Every migration applies, reverses and applies again on an empty database."""
    config = alembic_config(scratch_url)

    command.upgrade(config, "head")
    assert "alembic_version" in _tables(scratch_url)

    command.downgrade(config, "base")
    assert _tables(scratch_url) <= {"alembic_version"}

    command.upgrade(config, "head")


def test_models_match_migrations(engine: Engine, database_url: str) -> None:
    """Fails when a model changes without a migration (`flask db revision --autogenerate`)."""
    command.check(alembic_config(database_url))
