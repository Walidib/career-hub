"""Typed application settings, loaded from environment variables."""

# Lets type hints mention a class before it's fully defined, such as
# `-> Settings` inside the Settings class itself.
from __future__ import annotations

# os.environ: the process's environment variables.
import os
import secrets

# Mapping: any read-only dict-like object (os.environ and plain dicts both fit).
from collections.abc import Mapping
from dataclasses import dataclass

# timedelta: a length of time, such as timedelta(hours=2).
from datetime import timedelta

# StrEnum: a fixed set of named values that also behave as strings.
from enum import StrEnum

# Path: a filesystem path object.
from pathlib import Path
from typing import Any

# current_app: the app handling the current request or command.
from flask import current_app

# URL.create builds a database URL from parts; make_url parses one from text.
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

MIN_PRODUCTION_SECRET_LENGTH = 32
# The shortest TASKS_TOKEN accepted: long enough that guessing it is hopeless.
MIN_TASKS_TOKEN_LENGTH = 32
DRIVER = "postgresql+psycopg"
SETTINGS_KEY = "career_hub.settings"

# A signed-in session ends after this long without a request (the cookie's
# expiry is pushed back on every request) ...
SESSION_IDLE_TIMEOUT = timedelta(hours=2)
# ... and in any case this long after signing in (checked in accounts.auth).
SESSION_MAX_AGE = timedelta(hours=12)


class ConfigError(Exception):
    """Raised when the environment does not describe a valid configuration."""


class Environment(StrEnum):
    """Where the app runs. Picked with the APP_ENV variable."""

    # Each member has a name and a value: Environment.DEVELOPMENT == "development".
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

    # Dataclass fields: a name and a type. @dataclass builds __init__ from them.
    environment: Environment
    secret_key: str
    database_url: str
    # Where the rate limiter keeps its counters. "memory://" is per process:
    # fine locally, but production with several workers needs shared storage
    # such as Redis ("redis://host:6379"). A default value makes it optional.
    ratelimit_storage_uri: str = "memory://"
    # Folder with cv.yaml and projects/. None means the content shipped
    # inside the package (career_hub/content).
    content_dir: Path | None = None
    # The public address of the site, e.g. "https://walid.example", used for
    # absolute links in link previews. None means "the address of the current
    # request", which is fine locally; production should set SITE_URL.
    site_url: str | None = None
    # How many proxies sit in front of the app and add X-Forwarded-* headers.
    # Hosting platforms usually have one; 0 (the default) trusts none, which
    # is right locally, where anyone could send those headers.
    trusted_proxies: int = 0
    # How bookers reach the owner (docs/booking.md, "How the call happens").
    # Sent only in confirmation emails, never shown on a page. Each call method
    # is offered only when its setting is filled in.
    owner_phone: str | None = None  # offers "Phone"
    invite_email: str | None = None  # offers "Google Meet" and "Microsoft Teams"
    # Outgoing email (SMTP). The defaults reach Mailpit, the development mail
    # catcher in Docker Compose; production must set MAIL_SERVER and MAIL_FROM.
    mail_server: str = "localhost"
    mail_port: int = 1025
    mail_use_tls: bool = False  # STARTTLS, as most email providers require
    mail_username: str | None = None
    mail_password: str | None = None
    mail_from: str = "Walid Ibrahim <bookings@career-hub.localhost>"
    # A shared secret for the scheduled-task endpoints (career_hub/tasks.py).
    # A scheduler sends it as "Authorization: Bearer <token>". None turns the
    # endpoints off: they answer 404, as if they didn't exist.
    tasks_token: str | None = None

    # @property: read as `settings.debug`, without brackets, and always
    # derived from `environment`, so the two can't disagree.
    @property
    def debug(self) -> bool:
        """True in development: Flask shows detailed error pages."""
        # `is` checks it's the very same object; enum members are unique, so it's safe.
        return self.environment is Environment.DEVELOPMENT

    @property
    def is_production(self) -> bool:
        """True in production: HTTPS-only cookies and HSTS."""
        return self.environment is Environment.PRODUCTION

    @property
    def testing(self) -> bool:
        """True in the test environment."""
        return self.environment is Environment.TESTING

    # @classmethod: called on the class, Settings.from_env(), as an
    # alternative constructor. `cls` is the Settings class itself.
    @classmethod
    # `= None` makes `env` optional: callers can leave it out.
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Build settings from environment variables.

        APP_ENV picks the environment (default: development). SECRET_KEY is
        required in production; in development and testing a random key is
        generated, so signed sessions reset when the app restarts.
        """
        # Use the real environment unless a mapping was passed in (tests pass dicts).
        env = os.environ if env is None else env
        environment = _environment(env)
        # cls(...) calls the class itself, which runs the __init__ that @dataclass wrote.
        return cls(
            environment=environment,
            secret_key=_secret_key(env, environment),
            database_url=_database_url(env, environment),
            ratelimit_storage_uri=env.get("RATELIMIT_STORAGE_URI", "memory://"),
            # Path(...) if CONTENT_DIR is set, else None (the walrus `:=` stores
            # the value in `content_dir` while also testing it).
            content_dir=Path(content_dir) if (content_dir := env.get("CONTENT_DIR")) else None,
            site_url=_site_url(env),
            trusted_proxies=_trusted_proxies(env),
            # `.strip() or None`: a blank or missing value means "not configured".
            owner_phone=env.get("OWNER_PHONE", "").strip() or None,
            invite_email=env.get("INVITE_EMAIL", "").strip() or None,
            tasks_token=_tasks_token(env),
            **_mail_settings(env, environment),
        )

    def flask_config(self) -> dict[str, Any]:
        """The settings as Flask config keys."""
        return {
            "SECRET_KEY": self.secret_key,
            "DEBUG": self.debug,
            "TESTING": self.testing,
            # Secure: the cookie is only sent over HTTPS (production only,
            # because local development uses plain HTTP).
            "SESSION_COOKIE_SECURE": self.is_production,
            # HttpOnly: JavaScript can't read the cookie, so injected scripts can't steal it.
            "SESSION_COOKIE_HTTPONLY": True,
            # Lax: the cookie isn't sent with forms posted from other sites.
            "SESSION_COOKIE_SAMESITE": "Lax",
            # Browsers only accept a "__Host-" cookie if it is Secure, has no
            # Domain and has Path=/, so it can't be set or overridden by a subdomain.
            "SESSION_COOKIE_NAME": "__Host-session" if self.is_production else "session",
            "PERMANENT_SESSION_LIFETIME": SESSION_IDLE_TIMEOUT,
            "SESSION_REFRESH_EACH_REQUEST": True,
            # How long browsers may cache static files. A year in production,
            # where every static URL carries a ?v=<content hash> (see serving.py),
            # so a changed file gets a new URL. None: revalidate every time.
            "SEND_FILE_MAX_AGE_DEFAULT": timedelta(days=365) if self.is_production else None,
            "RATELIMIT_STORAGE_URI": self.ratelimit_storage_uri,
            # Send RateLimit-* and Retry-After headers, so clients know when to retry.
            "RATELIMIT_HEADERS_ENABLED": True,
        }


def get_settings() -> Settings:
    """The typed settings of the running app (needs an app context)."""
    # app.extensions is a dict where an app can keep its own objects.
    # Annotating the variable tells mypy the type, as the dict holds Any.
    settings: Settings = current_app.extensions[SETTINGS_KEY]
    return settings


def _environment(env: Mapping[str, str]) -> Environment:
    """Read APP_ENV, defaulting to development, and reject unknown values."""
    # env.get(key, default) returns the default when the variable isn't set.
    raw = env.get("APP_ENV", Environment.DEVELOPMENT)
    try:
        # Environment("production") looks up the member with that value, or raises ValueError.
        return Environment(raw)
    except ValueError:
        # `e.value for e in Environment` is a generator expression: it yields each
        # value in turn, and ", ".join() glues them into one string.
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
                # Strings next to each other inside brackets are joined into one string.
                f"SECRET_KEY must be set to at least {MIN_PRODUCTION_SECRET_LENGTH} "
                "characters in production"
            )
            raise ConfigError(msg)
        return secret_key
    # `a or b` gives a if it's non-empty, otherwise b: a random key when none is set.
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
        # Environment variables are always strings; int() converts to a number.
        port=int(env.get("POSTGRES_PORT", "5433")),
        database=env.get("POSTGRES_DB", "career_hub"),
    )
    # Turn the URL object back into text, keeping the password (str(url) hides it).
    return url.render_as_string(hide_password=False)


def _trusted_proxies(env: Mapping[str, str]) -> int:
    """Read TRUSTED_PROXIES: a whole number, 0 or more."""
    raw = env.get("TRUSTED_PROXIES", "0")
    # str.isdigit() is True only for strings made of the digits 0-9.
    if not raw.isdigit():
        msg = f"TRUSTED_PROXIES must be a whole number, 0 or more (got {raw!r})"
        raise ConfigError(msg)
    return int(raw)


def _mail_settings(env: Mapping[str, str], environment: Environment) -> dict[str, Any]:
    """Read the MAIL_* variables. Production must name its server and sender.

    Returns a dict of keyword arguments for Settings; `**` in from_env()
    unpacks it into separate arguments (mail_server=…, mail_port=…).
    """
    server = env.get("MAIL_SERVER", "").strip()
    sender = env.get("MAIL_FROM", "").strip()
    if environment is Environment.PRODUCTION and not (server and sender):
        msg = "MAIL_SERVER and MAIL_FROM must be set in production"
        raise ConfigError(msg)
    port = env.get("MAIL_PORT", "1025")
    if not port.isdigit():
        msg = f"MAIL_PORT must be a number (got {port!r})"
        raise ConfigError(msg)
    # Only these words count as "yes"; anything else (including unset) is no.
    use_tls = env.get("MAIL_USE_TLS", "").strip().lower() in {"1", "true", "yes", "on"}
    settings: dict[str, Any] = {
        "mail_port": int(port),
        "mail_use_tls": use_tls,
        "mail_username": env.get("MAIL_USERNAME") or None,
        "mail_password": env.get("MAIL_PASSWORD") or None,
    }
    # Leave the defaults in place when a value isn't set.
    if server:
        settings["mail_server"] = server
    if sender:
        settings["mail_from"] = sender
    return settings


def _tasks_token(env: Mapping[str, str]) -> str | None:
    """Read TASKS_TOKEN: optional, but at least 32 characters when set."""
    token = env.get("TASKS_TOKEN", "").strip()
    if not token:
        return None
    if len(token) < MIN_TASKS_TOKEN_LENGTH:
        msg = f"TASKS_TOKEN must be at least {MIN_TASKS_TOKEN_LENGTH} characters"
        raise ConfigError(msg)
    return token


def _site_url(env: Mapping[str, str]) -> str | None:
    """Read SITE_URL: an http(s) address, returned without a trailing slash.

    When SITE_URL isn't set, RENDER_EXTERNAL_URL is used: Render sets it on
    every service to the service's public address, such as
    https://walid-ibrahim.onrender.com. SITE_URL wins, so a custom domain
    (CH-047) only needs SITE_URL.
    """
    # `a or b`: SITE_URL if it's set and not blank, otherwise Render's address.
    raw = env.get("SITE_URL", "").strip() or env.get("RENDER_EXTERNAL_URL", "").strip()
    if not raw:
        return None
    # A tuple of prefixes: startswith accepts several and checks each one.
    if not raw.startswith(("https://", "http://")):
        msg = f"SITE_URL must start with https:// or http:// (got {raw!r})"
        raise ConfigError(msg)
    # .rstrip("/") removes trailing slashes, so paths can be added with "/…".
    return raw.rstrip("/")


def _normalise_url(raw: str) -> str:
    """Accept the postgres:// URLs hosts hand out and use the psycopg 3 driver."""
    try:
        url = make_url(raw)
    except ArgumentError:
        msg = "DATABASE_URL is not a valid database URL"
        raise ConfigError(msg) from None
    # {…} with plain values is a set; `in` checks membership.
    if url.get_backend_name() not in {"postgres", "postgresql"}:
        msg = f"DATABASE_URL must point to PostgreSQL (got {url.get_backend_name()!r})"
        raise ConfigError(msg)
    # URL objects can't be changed; .set() returns a copy with the new driver.
    return url.set(drivername=DRIVER).render_as_string(hide_password=False)
