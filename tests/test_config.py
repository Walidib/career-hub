import pytest
from flask import Flask

from career_hub import create_app
from career_hub.app import get_settings
from career_hub.config import (
    MIN_PRODUCTION_SECRET_LENGTH,
    ConfigError,
    Environment,
    Settings,
)

STRONG_KEY = "x" * MIN_PRODUCTION_SECRET_LENGTH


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
        Settings.from_env({"APP_ENV": "production", "SECRET_KEY": secret_key})


def test_production_settings() -> None:
    settings = Settings.from_env({"APP_ENV": "production", "SECRET_KEY": STRONG_KEY})

    assert settings.secret_key == STRONG_KEY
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
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", STRONG_KEY)

    app = create_app()

    assert app.config["SECRET_KEY"] == STRONG_KEY
    assert app.config["SESSION_COOKIE_SECURE"] is True
