"""Typed application settings, loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from flask import current_app
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

MIN_PRODUCTION_SECRET_LENGTH = 32
DRIVER = "postgresql+psycopg"
SETTINGS_KEY = "career_hub.settings"


class ConfigError(Exception):
    """Raised when the environment does not describe a valid configuration."""


class Environment(StrEnum):
    """Where the app runs. Picked with the APP_ENV variable."""

    DEVELOPMENT = "development"
    TESTING = "testing"
    PRODUCTION = "production"


# @dataclass writes __init__, __repr__ and __eq__ from the fields below.
# frozen=True: settings can't be changed after start-up.
# slots=True: smaller objects, and typos in attribute names raise errors.
# kw_only=True: fields must be passed by name, Settings(environment=...).
@dataclass(frozen=True, slots=True, kw_only=True)
class Settings:
    """All app settings, typed and validated. Built with Settings.from_env()."""

    environment: Environment
    secret_key: str
    database_url: str

    # @property: read as `settings.debug`, without brackets, and always
    # derived from `environment`, so the two can't disagree.
    @property
    def debug(self) -> bool:
        """True in development: Flask shows detailed error pages."""
        return self.environment is Environment.DEVELOPMENT

    @property
    def testing(self) -> bool:
        """True in the test environment."""
        return self.environment is Environment.TESTING

    # @classmethod: called on the class, Settings.from_env(), as an
    # alternative constructor. `cls` is the Settings class itself.
    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Build settings from environment variables.

        APP_ENV picks the environment (default: development). SECRET_KEY is
        required in production; in development and testing a random key is
        generated, so signed sessions reset when the app restarts.
        """
        env = os.environ if env is None else env
        environment = _environment(env)
        return cls(
            environment=environment,
            secret_key=_secret_key(env, environment),
            database_url=_database_url(env, environment),
        )

    def flask_config(self) -> dict[str, Any]:
        """The settings as Flask config keys."""
        return {
            "SECRET_KEY": self.secret_key,
            "DEBUG": self.debug,
            "TESTING": self.testing,
            "SESSION_COOKIE_SECURE": self.environment is Environment.PRODUCTION,
            "SESSION_COOKIE_HTTPONLY": True,
            "SESSION_COOKIE_SAMESITE": "Lax",
        }


def get_settings() -> Settings:
    """The typed settings of the running app (needs an app context)."""
    settings: Settings = current_app.extensions[SETTINGS_KEY]
    return settings


def _environment(env: Mapping[str, str]) -> Environment:
    """Read APP_ENV, defaulting to development, and reject unknown values."""
    raw = env.get("APP_ENV", Environment.DEVELOPMENT)
    try:
        return Environment(raw)
    except ValueError:
        allowed = ", ".join(e.value for e in Environment)
        msg = f"APP_ENV must be one of: {allowed} (got {raw!r})"
        raise ConfigError(msg) from None


def _secret_key(env: Mapping[str, str], environment: Environment) -> str:
    """Read SECRET_KEY: required and at least 32 characters in production.

    In development and testing an empty key is replaced by a random one.
    """
    secret_key = env.get("SECRET_KEY", "")
    if environment is Environment.PRODUCTION:
        if len(secret_key) < MIN_PRODUCTION_SECRET_LENGTH:
            msg = (
                f"SECRET_KEY must be set to at least {MIN_PRODUCTION_SECRET_LENGTH} "
                "characters in production"
            )
            raise ConfigError(msg)
        return secret_key
    return secret_key or secrets.token_hex(32)


def _database_url(env: Mapping[str, str], environment: Environment) -> str:
    """DATABASE_URL if set, otherwise built from the POSTGRES_* variables.

    The fallback points at the Docker Compose database published on the Mac,
    so `flask` commands run outside Docker work with just the .env file.
    Production must set DATABASE_URL explicitly.
    """
    raw = env.get("DATABASE_URL", "")
    if raw:
        return _normalise_url(raw)
    if environment is Environment.PRODUCTION:
        msg = "DATABASE_URL must be set in production"
        raise ConfigError(msg)
    url = URL.create(
        DRIVER,
        username=env.get("POSTGRES_USER", "career_hub"),
        password=env.get("POSTGRES_PASSWORD", "career_hub"),
        host=env.get("POSTGRES_HOST", "localhost"),
        port=int(env.get("POSTGRES_PORT", "5433")),
        database=env.get("POSTGRES_DB", "career_hub"),
    )
    return url.render_as_string(hide_password=False)


def _normalise_url(raw: str) -> str:
    """Accept the postgres:// URLs hosts hand out and use the psycopg 3 driver."""
    try:
        url = make_url(raw)
    except ArgumentError:
        msg = "DATABASE_URL is not a valid database URL"
        raise ConfigError(msg) from None
    if url.get_backend_name() not in {"postgres", "postgresql"}:
        msg = f"DATABASE_URL must point to PostgreSQL (got {url.get_backend_name()!r})"
        raise ConfigError(msg)
    return url.set(drivername=DRIVER).render_as_string(hide_password=False)
