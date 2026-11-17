import pytest
from flask import Flask
from sqlalchemy.engine import make_url

from career_hub import create_app
from career_hub.config import (
    MIN_PRODUCTION_SECRET_LENGTH,
    ConfigError,
    Environment,
    Settings,
    get_settings,
)

STRONG_KEY = "x" * MIN_PRODUCTION_SECRET_LENGTH
PROD_DATABASE_URL = "postgresql+psycopg://u:pw@db.example.com:5432/app"
PRODUCTION_ENV = {
    "APP_ENV": "production",
    "SECRET_KEY": STRONG_KEY,
    "DATABASE_URL": PROD_DATABASE_URL,
}


def test_defaults_to_development_with_generated_key() -> None:
    settings = Settings.from_env({})

    assert settings.environment is Environment.DEVELOPMENT
    assert settings.debug
    assert not settings.testing
    assert len(settings.secret_key) >= MIN_PRODUCTION_SECRET_LENGTH


def test_development_uses_secret_key_when_set() -> None:
    settings = Settings.from_env({"SECRET_KEY": "my-dev-key"})

    assert settings.secret_key == "my-dev-key"


def test_generated_keys_differ_between_runs() -> None:
    assert Settings.from_env({}).secret_key != Settings.from_env({}).secret_key


def test_testing_environment() -> None:
    settings = Settings.from_env({"APP_ENV": "testing"})

    assert settings.testing
    assert not settings.debug


def test_unknown_environment_is_rejected() -> None:
    with pytest.raises(ConfigError, match="APP_ENV must be one of"):
        Settings.from_env({"APP_ENV": "staging"})


@pytest.mark.parametrize("secret_key", ["", "too-short"])
def test_production_requires_a_strong_secret_key(secret_key: str) -> None:
    with pytest.raises(ConfigError, match="SECRET_KEY"):
        Settings.from_env({**PRODUCTION_ENV, "SECRET_KEY": secret_key})


def test_production_settings() -> None:
    settings = Settings.from_env(PRODUCTION_ENV)

    assert settings.secret_key == STRONG_KEY
    assert settings.database_url == PROD_DATABASE_URL
    assert not settings.debug
    assert not settings.testing
    assert settings.flask_config()["SESSION_COOKIE_SECURE"] is True


def test_create_app_applies_settings(app: Flask) -> None:
    assert app.config["TESTING"] is True
    assert app.config["DEBUG"] is False
    assert app.config["SECRET_KEY"] == "test-secret"


def test_get_settings_returns_the_apps_settings(app: Flask) -> None:
    with app.app_context():
        assert get_settings().environment is Environment.TESTING


def test_create_app_reads_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in PRODUCTION_ENV.items():
        monkeypatch.setenv(name, value)

    app = create_app()

    assert app.config["SECRET_KEY"] == STRONG_KEY
    assert app.config["SESSION_COOKIE_SECURE"] is True


def test_database_url_built_from_postgres_variables() -> None:
    settings = Settings.from_env(
        {
            "POSTGRES_USER": "alice",
            "POSTGRES_PASSWORD": "p@ss:word/1",
            "POSTGRES_DB": "hub",
            "POSTGRES_PORT": "6000",
        }
    )

    url = make_url(settings.database_url)
    assert url.drivername == "postgresql+psycopg"
    assert url.username == "alice"
    assert url.password == "p@ss:word/1"
    assert (url.host, url.port, url.database) == ("localhost", 6000, "hub")


def test_database_url_defaults_match_docker_compose() -> None:
    url = make_url(Settings.from_env({}).database_url)

    assert (url.host, url.port, url.database) == ("localhost", 5433, "career_hub")


@pytest.mark.parametrize(
    "raw",
    [
        "postgres://u:pw@db.example.com:5432/app",
        "postgresql://u:pw@db.example.com:5432/app",
        "postgresql+psycopg://u:pw@db.example.com:5432/app",
    ],
)
def test_database_url_is_normalised_to_psycopg(raw: str) -> None:
    settings = Settings.from_env({"DATABASE_URL": raw})

    assert settings.database_url == "postgresql+psycopg://u:pw@db.example.com:5432/app"


@pytest.mark.parametrize("raw", ["not a url", "sqlite:///local.db"])
def test_invalid_database_url_is_rejected(raw: str) -> None:
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        Settings.from_env({"DATABASE_URL": raw})


def test_production_requires_database_url() -> None:
    with pytest.raises(ConfigError, match="DATABASE_URL must be set"):
        Settings.from_env({"APP_ENV": "production", "SECRET_KEY": STRONG_KEY})
