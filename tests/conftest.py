"""Shared fixtures.

Tests run against a real PostgreSQL database, `<POSTGRES_DB>_test` on the
Docker Compose server (or TEST_DATABASE_URL when set, as in CI). It is
recreated and migrated once per test run. Each test then runs inside a
transaction that is rolled back afterwards, so tests never see each
other's data, even when the code under test calls `session.commit()`.
"""

import os
import re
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
from werkzeug.test import TestResponse

from career_hub import create_app
from career_hub.accounts.models import User
from career_hub.accounts.service import create_owner
from career_hub.cli import alembic_config
from career_hub.config import Environment, Settings
from career_hub.db import Database
from career_hub.mail import MemoryMailer

# Read the same .env as the app (without overriding variables already set),
# so tests use the local database credentials.
load_dotenv()


def _test_database_url() -> str:
    """The test database URL: TEST_DATABASE_URL, or the app's URL with `_test` added."""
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
    """Delete the database, if it exists."""
    _admin_execute(database_url, "DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def _admin_execute(database_url: str, *statements: str) -> None:
    """Run CREATE/DROP DATABASE statements from the server's `postgres` database.

    These statements can't run inside a transaction or while connected to the
    database they change, hence the separate AUTOCOMMIT connection. As a safety
    guard, only databases whose name ends in `_test` can be touched.
    """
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


# @pytest.fixture marks a function as a fixture: a test (or another fixture)
# that names it as a parameter receives its return value. A fixture that
# `yield`s runs the code after `yield` as clean-up once the test is done.
# scope="session" creates it once for the whole test run instead of per test.
# This file is conftest.py, so its fixtures are available to every test file
# without importing them.
@pytest.fixture(scope="session")
def database_url() -> str:
    """The URL of the test database, shared by the whole test run."""
    return _test_database_url()


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    """Recreate and migrate the test database once per run, and connect to it."""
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
    """A database session for one test; its changes are rolled back afterwards."""
    session = database.session_factory()
    yield session
    session.close()


@pytest.fixture
def settings(database_url: str) -> Settings:
    """Settings for the test environment, pointing at the test database."""
    return Settings(
        environment=Environment.TESTING,
        secret_key="test-secret",
        database_url=database_url,
        owner_phone="+44 7700 900123",  # a reserved fictional UK number
        invite_email="invites@example.com",
    )


@pytest.fixture
def mailer() -> MemoryMailer:
    """Collects the emails the app sends, instead of sending them."""
    return MemoryMailer()


@pytest.fixture
def app(settings: Settings, database: Database, mailer: MemoryMailer) -> Flask:
    """A Flask app that uses the test settings and the test's rolled-back transaction."""
    return create_app(settings, database=database, mailer=mailer)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    """A test client that sends requests to the app without a real server."""
    return app.test_client()


@pytest.fixture
def runner(app: Flask) -> FlaskCliRunner:
    """Runs `flask` commands against the app and captures their output."""
    return app.test_cli_runner()


OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "correct horse battery staple"


@pytest.fixture
def owner(db_session: Session) -> User:
    """The owner account, created in the test's rolled-back transaction."""
    return create_owner(db_session, email=OWNER_EMAIL, password=OWNER_PASSWORD)


def csrf_token(client: FlaskClient, path: str) -> str:
    """Load a page and return the CSRF token from its form, as a browser would."""
    html = client.get(path).get_data(as_text=True)
    match = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html)
    assert match, f"No CSRF token found on {path}"
    return match.group(1)


def sign_in(
    client: FlaskClient,
    email: str = OWNER_EMAIL,
    password: str = OWNER_PASSWORD,
    next_path: str | None = None,
) -> TestResponse:
    """Submit the sign-in form with a valid CSRF token, without following the redirect."""
    url = "/sign-in" if next_path is None else f"/sign-in?next={next_path}"
    data = {"email": email, "password": password, "csrf_token": csrf_token(client, url)}
    return client.post(url, data=data)


@pytest.fixture
def owner_client(client: FlaskClient, owner: User) -> FlaskClient:
    """A test client that is already signed in as the owner."""
    assert sign_in(client).status_code == 302
    return client
