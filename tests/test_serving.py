"""Production serving: gunicorn settings, proxy headers, static caching and /readyz."""

import importlib
import logging
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask, url_for
from flask.testing import FlaskClient
from sqlalchemy.exc import OperationalError

from career_hub import create_app, gunicorn_conf
from career_hub.accounts.models import User
from career_hub.config import ConfigError, Environment, Settings
from career_hub.db import Database
from career_hub.serving import file_version
from tests.conftest import sign_in


def make_app(
    database_url: str,
    database: Database,
    *,
    production: bool = False,
    trusted_proxies: int = 0,
    ratelimit_storage_uri: str = "memory://",
) -> Flask:
    """An app on the test database, in testing or production mode."""
    settings = Settings(
        environment=Environment.PRODUCTION if production else Environment.TESTING,
        secret_key="x" * 32,
        database_url=database_url,
        trusted_proxies=trusted_proxies,
        ratelimit_storage_uri=ratelimit_storage_uri,
    )
    return create_app(settings, database=database)


# --- gunicorn ------------------------------------------------------------------


def test_gunicorn_defaults() -> None:
    """Without PORT or WEB_CONCURRENCY: port 8000 and two workers."""
    assert gunicorn_conf.bind == "0.0.0.0:8000"
    assert gunicorn_conf.workers == 2
    assert gunicorn_conf.preload_app is True


def test_gunicorn_reads_port_and_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hosts set PORT and WEB_CONCURRENCY; the config follows them."""
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    # The module read the environment when first imported; reload re-runs it.
    conf = importlib.reload(gunicorn_conf)

    assert conf.bind == "0.0.0.0:10000"
    assert conf.workers == 4

    monkeypatch.undo()  # restore the environment, then the defaults
    importlib.reload(gunicorn_conf)


# --- proxy headers ---------------------------------------------------------------


def test_forwarded_headers_are_ignored_by_default(client: FlaskClient) -> None:
    """With no trusted proxy, a visitor can't fake HTTPS or their IP with headers."""
    page = client.get(
        "/cv", headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.9"}
    ).get_data(as_text=True)

    assert '<link rel="canonical" href="http://localhost/cv">' in page


def test_trusted_proxy_headers_are_used(database_url: str, database: Database) -> None:
    """Behind one trusted proxy, the visitor's scheme is taken from X-Forwarded-Proto."""
    client = make_app(database_url, database, trusted_proxies=1).test_client()

    page = client.get("/cv", headers={"X-Forwarded-Proto": "https"}).get_data(as_text=True)

    assert '<link rel="canonical" href="https://localhost/cv">' in page


def test_scheme_comes_from_the_nearest_proxy_only(database_url: str, database: Database) -> None:
    """Behind two proxies, one X-Forwarded-Proto value still means HTTPS.

    Only the proxy next to the app sets it, so it's read from the last value
    whatever TRUSTED_PROXIES is (on Render, TRUSTED_PROXIES is 3).
    """
    client = make_app(database_url, database, trusted_proxies=2).test_client()

    page = client.get("/cv", headers={"X-Forwarded-Proto": "https"}).get_data(as_text=True)

    assert '<link rel="canonical" href="https://localhost/cv">' in page


def test_rate_limit_counts_the_real_visitor_behind_a_proxy(
    database_url: str, database: Database, owner: User
) -> None:
    """Behind a proxy, each visitor (X-Forwarded-For) gets their own limit."""
    client = make_app(database_url, database, trusted_proxies=1).test_client()

    def fail(ip: str) -> int:
        """One failed sign-in from `ip`, returning the status code."""
        client.environ_base["HTTP_X_FORWARDED_FOR"] = ip
        return sign_in(client, password="wrong password here").status_code

    blocked_visitor = [fail("203.0.113.1") for _ in range(6)]

    assert blocked_visitor[-1] == 429
    assert fail("203.0.113.2") == 200  # someone else isn't blocked


def test_trusted_proxies_setting() -> None:
    """TRUSTED_PROXIES defaults to 0 and must be a whole number."""
    assert Settings.from_env({}).trusted_proxies == 0
    assert Settings.from_env({"TRUSTED_PROXIES": "1"}).trusted_proxies == 1
    with pytest.raises(ConfigError, match="TRUSTED_PROXIES must be a whole number"):
        Settings.from_env({"TRUSTED_PROXIES": "yes"})


# --- static files ------------------------------------------------------------------


def test_static_urls_carry_a_content_version(client: FlaskClient) -> None:
    """The stylesheet link ends with ?v=<12 hex characters>."""
    page = client.get("/").get_data(as_text=True)

    assert re.search(r'href="/static/css/main\.css\?v=[0-9a-f]{12}"', page)


def test_version_changes_with_the_content(tmp_path: Path) -> None:
    """Different file contents give different versions; the same contents, the same."""
    a, b, c = tmp_path / "a.css", tmp_path / "b.css", tmp_path / "c.css"
    a.write_text("body { color: red }")
    b.write_text("body { color: blue }")
    c.write_text("body { color: red }")

    assert file_version(a) != file_version(b)
    assert file_version(a) == file_version(c)


def test_missing_static_files_get_no_version(app: Flask) -> None:
    """A typo in a static filename gives a plain URL (which 404s) instead of an error."""
    with app.test_request_context():
        assert url_for("static", filename="nope.css") == "/static/nope.css"


def test_production_caches_static_files_for_a_year(database_url: str, database: Database) -> None:
    """In production, browsers may keep static files for a year (URLs change with content)."""
    client = make_app(database_url, database, production=True).test_client()

    response = client.get("/static/css/main.css")

    assert "max-age=31536000" in response.headers["Cache-Control"]
    response.close()


def test_development_does_not_cache_static_files(client: FlaskClient) -> None:
    """Outside production, static files aren't cached, so edits show immediately."""
    response = client.get("/static/css/main.css")

    assert "max-age=31536000" not in response.headers.get("Cache-Control", "")
    response.close()


# --- readiness -----------------------------------------------------------------------


def test_readyz_when_the_database_answers(client: FlaskClient) -> None:
    """/readyz is 200 when the database responds."""
    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "ok"}


def test_readyz_when_the_database_is_down(client: FlaskClient) -> None:
    """/readyz is 503 when the database can't be reached; /healthz is still 200."""
    error = OperationalError("SELECT 1", {}, Exception("connection refused"))
    with patch("sqlalchemy.orm.Session.execute", side_effect=error):
        response = client.get("/readyz")

    assert response.status_code == 503
    assert response.get_json() == {"status": "unavailable", "database": "unreachable"}
    assert client.get("/healthz").status_code == 200


# --- production warnings ---------------------------------------------------------------


def test_warns_about_memory_rate_limits_in_production(
    database_url: str, database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    """Production with memory:// rate-limit storage logs a warning."""
    with caplog.at_level(logging.WARNING):
        make_app(database_url, database, production=True)

    assert "RATELIMIT_STORAGE_URI is memory:// in production" in caplog.text


def test_no_warning_with_shared_storage(
    database_url: str, database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    """With Redis configured, there's nothing to warn about."""
    with caplog.at_level(logging.WARNING):
        make_app(
            database_url, database, production=True, ratelimit_storage_uri="redis://localhost:1"
        )

    assert "RATELIMIT_STORAGE_URI" not in caplog.text
