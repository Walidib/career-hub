"""Settings: environments, secret keys, database URLs, and how they reach Flask."""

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
    "MAIL_SERVER": "smtp.example.com",
    "MAIL_FROM": "Bookings <bookings@example.com>",
}


def test_defaults_to_development_with_generated_key() -> None:
    """With no variables set, the app runs in development with a random secret key."""
    settings = Settings.from_env({})

    assert settings.environment is Environment.DEVELOPMENT
    assert settings.debug
    assert not settings.testing
    assert len(settings.secret_key) >= MIN_PRODUCTION_SECRET_LENGTH


def test_development_uses_secret_key_when_set() -> None:
    """A SECRET_KEY set in development is used instead of a random one."""
    settings = Settings.from_env({"SECRET_KEY": "my-dev-key"})

    assert settings.secret_key == "my-dev-key"


def test_generated_keys_differ_between_runs() -> None:
    """Each start generates a new random key, so none is predictable."""
    assert Settings.from_env({}).secret_key != Settings.from_env({}).secret_key


def test_testing_environment() -> None:
    """APP_ENV=testing turns on testing and turns off debug."""
    settings = Settings.from_env({"APP_ENV": "testing"})

    assert settings.testing
    assert not settings.debug


def test_unknown_environment_is_rejected() -> None:
    """A typo in APP_ENV stops the app instead of silently using development."""
    # pytest.raises passes only if the block raises ConfigError, and `match`
    # checks the error message with a regular expression.
    with pytest.raises(ConfigError, match="APP_ENV must be one of"):
        Settings.from_env({"APP_ENV": "staging"})


# @pytest.mark.parametrize runs the test once per value in the list, passing
# it as the `secret_key` argument. Each run is reported as its own test.
@pytest.mark.parametrize("secret_key", ["", "too-short"])
def test_production_requires_a_strong_secret_key(secret_key: str) -> None:
    """Production refuses a missing or short SECRET_KEY."""
    with pytest.raises(ConfigError, match="SECRET_KEY"):
        Settings.from_env({**PRODUCTION_ENV, "SECRET_KEY": secret_key})


def test_production_settings() -> None:
    """Production uses the given key and URL, without debug, and with secure cookies."""
    settings = Settings.from_env(PRODUCTION_ENV)

    assert settings.secret_key == STRONG_KEY
    assert settings.database_url == PROD_DATABASE_URL
    assert not settings.debug
    assert not settings.testing
    assert settings.flask_config()["SESSION_COOKIE_SECURE"] is True


def test_create_app_applies_settings(app: Flask) -> None:
    """The settings reach Flask's own config."""
    assert app.config["TESTING"] is True
    assert app.config["DEBUG"] is False
    assert app.config["SECRET_KEY"] == "test-secret"


def test_get_settings_returns_the_apps_settings(app: Flask) -> None:
    """get_settings() returns the typed settings of the running app."""
    with app.app_context():
        assert get_settings().environment is Environment.TESTING


def test_create_app_reads_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without explicit settings, create_app() reads the environment variables."""
    # monkeypatch.setenv sets an environment variable for this test only;
    # pytest restores the original environment afterwards.
    for name, value in PRODUCTION_ENV.items():
        monkeypatch.setenv(name, value)

    app = create_app()

    assert app.config["SECRET_KEY"] == STRONG_KEY
    assert app.config["SESSION_COOKIE_SECURE"] is True


def test_database_url_built_from_postgres_variables() -> None:
    """Without DATABASE_URL, the URL is built from POSTGRES_*, keeping special characters."""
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
    """With nothing set, the URL points at the Compose database on localhost:5433."""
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
    """postgres:// and postgresql:// URLs from hosting providers use the psycopg driver."""
    settings = Settings.from_env({"DATABASE_URL": raw})

    assert settings.database_url == "postgresql+psycopg://u:pw@db.example.com:5432/app"


@pytest.mark.parametrize("raw", ["not a url", "sqlite:///local.db"])
def test_invalid_database_url_is_rejected(raw: str) -> None:
    """Malformed URLs and non-PostgreSQL databases are refused."""
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        Settings.from_env({"DATABASE_URL": raw})


def test_production_requires_database_url() -> None:
    """Production never falls back to the local database."""
    with pytest.raises(ConfigError, match="DATABASE_URL must be set"):
        Settings.from_env({"APP_ENV": "production", "SECRET_KEY": STRONG_KEY})


def test_mail_defaults_reach_mailpit() -> None:
    """Without MAIL_* variables, email goes to Mailpit on localhost:1025, unencrypted."""
    settings = Settings.from_env({})

    assert (settings.mail_server, settings.mail_port, settings.mail_use_tls) == (
        "localhost",
        1025,
        False,
    )


def test_mail_settings_are_read() -> None:
    """Provider settings, including STARTTLS and a login, come from the environment."""
    settings = Settings.from_env(
        {
            "MAIL_SERVER": "smtp.example.com",
            "MAIL_PORT": "587",
            "MAIL_USE_TLS": "true",
            "MAIL_USERNAME": "apikey",
            "MAIL_PASSWORD": "secret-value",
            "MAIL_FROM": "Bookings <bookings@example.com>",
        }
    )

    assert settings.mail_server == "smtp.example.com"
    assert settings.mail_port == 587
    assert settings.mail_use_tls is True
    assert settings.mail_username == "apikey"
    assert settings.mail_from == "Bookings <bookings@example.com>"


@pytest.mark.parametrize("missing", ["MAIL_SERVER", "MAIL_FROM"])
def test_production_requires_a_mail_server_and_sender(missing: str) -> None:
    """Production never falls back to Mailpit's address."""
    env = {k: v for k, v in PRODUCTION_ENV.items() if k != missing}

    with pytest.raises(ConfigError, match="MAIL_SERVER and MAIL_FROM must be set"):
        Settings.from_env(env)


def test_mail_port_must_be_a_number() -> None:
    """A typo in MAIL_PORT is reported clearly."""
    with pytest.raises(ConfigError, match="MAIL_PORT must be a number"):
        Settings.from_env({"MAIL_PORT": "smtp"})
