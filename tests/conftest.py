import pytest
from flask import Flask
from flask.testing import FlaskClient, FlaskCliRunner

from career_hub import create_app
from career_hub.config import Environment, Settings

# No connection is opened until a test uses the database. CH-007 replaces this
# with a real test database.
TEST_DATABASE_URL = "postgresql+psycopg://test:test@localhost:5433/career_hub_test"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment=Environment.TESTING,
        secret_key="test-secret",
        database_url=TEST_DATABASE_URL,
    )


@pytest.fixture
def app(settings: Settings) -> Flask:
    return create_app(settings)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


@pytest.fixture
def runner(app: Flask) -> FlaskCliRunner:
    return app.test_cli_runner()
