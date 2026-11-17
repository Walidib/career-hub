"""Typed application settings, loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

MIN_PRODUCTION_SECRET_LENGTH = 32


class ConfigError(Exception):
    """Raised when the environment does not describe a valid configuration."""


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TESTING = "testing"
    PRODUCTION = "production"


@dataclass(frozen=True, slots=True, kw_only=True)
class Settings:
    environment: Environment
    secret_key: str

    @property
    def debug(self) -> bool:
        return self.environment is Environment.DEVELOPMENT

    @property
    def testing(self) -> bool:
        return self.environment is Environment.TESTING

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Build settings from environment variables.

        APP_ENV picks the environment (default: development). SECRET_KEY is
        required in production; in development and testing a random key is
        generated, so signed sessions reset when the app restarts.
        """
        env = os.environ if env is None else env

        raw_environment = env.get("APP_ENV", Environment.DEVELOPMENT)
        try:
            environment = Environment(raw_environment)
        except ValueError:
            allowed = ", ".join(e.value for e in Environment)
            msg = f"APP_ENV must be one of: {allowed} (got {raw_environment!r})"
            raise ConfigError(msg) from None

        secret_key = env.get("SECRET_KEY", "")
        if environment is Environment.PRODUCTION:
            if len(secret_key) < MIN_PRODUCTION_SECRET_LENGTH:
                msg = (
                    f"SECRET_KEY must be set to at least {MIN_PRODUCTION_SECRET_LENGTH} "
                    "characters in production"
                )
                raise ConfigError(msg)
        elif not secret_key:
            secret_key = secrets.token_hex(32)

        return cls(environment=environment, secret_key=secret_key)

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
