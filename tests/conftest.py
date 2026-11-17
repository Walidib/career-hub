"""Shared fixtures.

Tests run against a real PostgreSQL database, `<POSTGRES_DB>_test` on the
Docker Compose server (or TEST_DATABASE_URL when set, as in CI). It is
recreated and migrated once per test run. Each test then runs inside a
transaction that is rolled back afterwards, so tests never see each
other's data, even when the code under test calls `session.commit()`.
"""

import os
from collections.abc import Iterator

import pytest
from alembic import command
from dotenv import load_dotenv
from flask import Flask
from flask.testing import FlaskClient, FlaskCliRunner
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from career_hub import create_app
from career_hub.cli import alembic_config
from career_hub.config import Environment, Settings
from career_hub.db import Database

# Read the same .env as the app (without overriding variables already set),
# so tests use the local database credentials.
load_dotenv()


def _test_database_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    url = make_url(Settings.from_env({**env, "APP_ENV": "testing"}).database_url)
    return url.set(database=f"{url.database}_test").render_as_string(hide_password=False)


def recreate_database(database_url: str) -> None:
    """Drop and create the database, connecting to the server's `postgres` database."""
    _admin_execute(
        database_url, "DROP DATABASE IF EXISTS {name} WITH (FORCE)", "CREATE DATABASE {name}"
    )


def drop_database(database_url: str) -> None:
    _admin_execute(database_url, "DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def _admin_execute(database_url: str, *statements: str) -> None:
    url = make_url(database_url)
    name = url.database
    if not name or not name.endswith("_test"):
        msg = f"Refusing to touch {name!r}: test database names must end in '_test'"
        raise RuntimeError(msg)

    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            for statement in statements:
                conn.execute(text(statement.format(name=f'"{name}"')))
    except OperationalError as exc:
        msg = (
            f"Cannot reach the test database server at {url.host}:{url.port}. "
            "Start it with: docker compose up -d db"
        )
        raise RuntimeError(msg) from exc
    finally:
        admin.dispose()


@pytest.fixture(scope="session")
def database_url() -> str:
    return _test_database_url()


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    recreate_database(database_url)
    command.upgrade(alembic_config(database_url), "head")
    engine = create_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def connection(engine: Engine) -> Iterator[Connection]:
    """A connection inside a transaction that is always rolled back."""
    with engine.connect() as conn:
        transaction = conn.begin()
        yield conn
        if transaction.is_active:
            transaction.rollback()


@pytest.fixture
def database(engine: Engine, connection: Connection) -> Database:
    """Sessions bound to the test connection.

    `create_savepoint` turns each `commit()` into a savepoint release, so code
    can commit as usual and the outer transaction still undoes everything.
    """
    return Database(
        engine=engine,
        session_factory=sessionmaker(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        ),
    )


@pytest.fixture
def db_session(database: Database) -> Iterator[Session]:
    session = database.session_factory()
    yield session
    session.close()


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        environment=Environment.TESTING,
        secret_key="test-secret",
        database_url=database_url,
    )


@pytest.fixture
def app(settings: Settings, database: Database) -> Flask:
    return create_app(settings, database=database)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


@pytest.fixture
def runner(app: Flask) -> FlaskCliRunner:
    return app.test_cli_runner()
