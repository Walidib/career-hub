import pytest
from flask import Flask
from flask.testing import FlaskClient

from career_hub import create_app
from career_hub.config import Environment, Settings


@pytest.fixture
def app() -> Flask:
    return create_app(Settings(environment=Environment.TESTING, secret_key="test-secret"))


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()
