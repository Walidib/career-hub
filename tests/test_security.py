"""Security headers, cookie settings, session expiry and the sign-in rate limit."""

import time
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

import pytest
from flask import Flask
from flask.testing import FlaskClient

from career_hub import create_app
from career_hub.accounts.auth import SIGNED_IN_AT_KEY
from career_hub.accounts.models import User
from career_hub.config import SESSION_IDLE_TIMEOUT, SESSION_MAX_AGE, Environment, Settings
from career_hub.db import Database
from career_hub.security import CONTENT_SECURITY_POLICY, SECURITY_HEADERS
from tests.conftest import OWNER_PASSWORD, csrf_token, sign_in

# --- security headers -------------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/sign-in", "/healthz", "/static/css/main.css", "/nope"])
def test_every_response_has_the_security_headers(client: FlaskClient, path: str) -> None:
    """Pages, JSON, static files and error pages all carry the headers."""
    response = client.get(path)

    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value
    response.close()


def test_csp_only_allows_this_site() -> None:
    """The policy blocks other sites' scripts, frames and form targets."""
    assert "default-src 'self'" in CONTENT_SECURITY_POLICY
    assert "frame-ancestors 'none'" in CONTENT_SECURITY_POLICY
    assert "form-action 'self'" in CONTENT_SECURITY_POLICY
    assert "unsafe-inline" not in CONTENT_SECURITY_POLICY


def test_no_hsts_outside_production(client: FlaskClient) -> None:
    """Local development runs on HTTP, so it must not tell browsers to require HTTPS."""
    assert "Strict-Transport-Security" not in client.get("/healthz").headers


@pytest.fixture
def production_app(database_url: str, database: Database) -> Flask:
    """An app with production settings, using the test database."""
    settings = Settings(
        environment=Environment.PRODUCTION,
        secret_key="x" * 32,
        database_url=database_url,
    )
    return create_app(settings, database=database)


def test_hsts_in_production(production_app: Flask) -> None:
    """Production tells browsers to use HTTPS only, for two years."""
    response = production_app.test_client().get("/healthz")

    assert response.headers["Strict-Transport-Security"] == "max-age=63072000; includeSubDomains"


# --- cookies and session expiry ---------------------------------------------


def test_production_session_cookie_is_locked_down(production_app: Flask, owner: User) -> None:
    """In production the cookie is __Host- prefixed, Secure, HttpOnly and SameSite=Lax."""
    # base_url with https, as a Secure cookie is only set over HTTPS.
    client = production_app.test_client()
    token = csrf_token(client, "https://localhost/sign-in")
    response = client.post(
        "https://localhost/sign-in",
        data={
            "email": owner.email,
            "password": OWNER_PASSWORD,
            "csrf_token": token,
        },
    )
    cookie = response.headers["Set-Cookie"]

    assert response.status_code == 302
    assert cookie.startswith("__Host-session=")
    for attribute in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
        assert attribute in cookie
    assert "Domain=" not in cookie


def test_session_cookie_expires_after_the_idle_timeout(client: FlaskClient, owner: User) -> None:
    """Signing in sets a cookie that expires SESSION_IDLE_TIMEOUT from now."""
    response = sign_in(client)
    cookie = response.headers["Set-Cookie"]
    # Cookie attributes are separated by "; ". Find the "Expires=<date>" one.
    expires_text = next(
        part.removeprefix("Expires=") for part in cookie.split("; ") if part.startswith("Expires=")
    )
    # parsedate_to_datetime reads the HTTP date format, e.g. "Tue, 17 Nov 2026 21:00:00 GMT".
    expires = parsedate_to_datetime(expires_text)
    expected = datetime.now(UTC) + SESSION_IDLE_TIMEOUT

    assert timedelta(hours=2) == SESSION_IDLE_TIMEOUT
    assert abs(expires - expected) < timedelta(minutes=1)


def test_session_ends_after_the_maximum_age(owner_client: FlaskClient) -> None:
    """Even an active session ends SESSION_MAX_AGE after signing in."""
    too_old = int(time.time() - SESSION_MAX_AGE.total_seconds() - 60)
    with owner_client.session_transaction() as session:
        session[SIGNED_IN_AT_KEY] = too_old

    assert owner_client.get("/owner/").status_code == 302


def test_session_without_a_start_time_is_rejected(owner_client: FlaskClient) -> None:
    """A session missing its sign-in time is treated as signed out."""
    with owner_client.session_transaction() as session:
        del session[SIGNED_IN_AT_KEY]

    assert owner_client.get("/owner/").status_code == 302


def test_recent_session_stays_signed_in(owner_client: FlaskClient) -> None:
    """A session within the maximum age keeps working."""
    with owner_client.session_transaction() as session:
        session[SIGNED_IN_AT_KEY] = int(time.time() - 60 * 60)  # an hour ago

    assert owner_client.get("/owner/").status_code == 200


# --- rate limiting ----------------------------------------------------------


def _fail_sign_in(client: FlaskClient) -> int:
    """Submit a wrong password and return the status code."""
    return sign_in(client, password="definitely the wrong one").status_code


def test_sign_in_is_blocked_after_five_failures(client: FlaskClient, owner: User) -> None:
    """The sixth failed attempt within a minute gets 429 and the custom page."""
    statuses = [_fail_sign_in(client) for _ in range(5)]
    response = sign_in(client, password="definitely the wrong one")

    assert statuses == [200] * 5
    assert response.status_code == 429
    assert "Too many attempts" in response.get_data(as_text=True)
    assert "Retry-After" in response.headers


def test_blocked_visitors_cant_sign_in_even_with_the_right_password(
    client: FlaskClient, owner: User
) -> None:
    """Once blocked, correct details are refused too, so guessing can't continue."""
    for _ in range(5):
        _fail_sign_in(client)

    assert sign_in(client).status_code == 429


def test_successful_sign_ins_are_not_counted(client: FlaskClient, owner: User) -> None:
    """Signing in and out repeatedly never hits the limit."""
    for _ in range(8):
        assert sign_in(client).status_code == 302
        client.post("/sign-out", data={"csrf_token": csrf_token(client, "/owner/")})


def test_viewing_the_form_is_not_counted(client: FlaskClient, owner: User) -> None:
    """Only submissions count: loading the sign-in page many times is fine."""
    for _ in range(10):
        assert client.get("/sign-in").status_code == 200
    assert _fail_sign_in(client) == 200


def test_ratelimit_storage_comes_from_the_environment() -> None:
    """RATELIMIT_STORAGE_URI picks the storage; memory is the default."""
    assert Settings.from_env({}).ratelimit_storage_uri == "memory://"
    settings = Settings.from_env({"RATELIMIT_STORAGE_URI": "redis://cache:6379"})
    assert settings.flask_config()["RATELIMIT_STORAGE_URI"] == "redis://cache:6379"
