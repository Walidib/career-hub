"""Public pages, the base layout and flash messages."""

from datetime import UTC, datetime

import pytest
from flask import Flask, flash, redirect, url_for
from flask.testing import FlaskClient
from werkzeug.wrappers import Response


def test_home_page_renders_the_layout(client: FlaskClient) -> None:
    """The home page uses the base layout: title, skip link, navigation and footer."""
    response = client.get("/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert "<title>Home · Walid Ibrahim</title>" in html
    assert 'href="#main"' in html  # skip link
    assert '<nav aria-label="Main">' in html
    assert f"© {datetime.now(UTC).year} Walid Ibrahim" in html


def test_current_page_is_marked_in_the_navigation(client: FlaskClient) -> None:
    """The navigation marks the current page with aria-current."""
    html = client.get("/").get_data(as_text=True)

    assert 'href="/"\n                 aria-current="page">Home</a>' in html


def test_stylesheet_is_served(client: FlaskClient) -> None:
    """The stylesheet is served as CSS."""
    response = client.get("/static/css/main.css")

    assert response.status_code == 200
    assert response.mimetype == "text/css"
    response.close()


@pytest.fixture
def flash_client(app: Flask) -> FlaskClient:
    """An app with a test-only route that flashes messages, then redirects home."""

    # A route added only for this test, before the app handles any request.
    @app.get("/_test/flash")
    def flash_messages() -> Response:
        """Flash one message of each kind, then redirect to the home page."""
        flash("Booking confirmed.", "success")
        flash("That time was just taken.", "error")
        flash("Heads up.", "unknown-category")
        flash("<script>alert(1)</script>", "info")
        return redirect(url_for("pages.home"))

    return app.test_client()


def test_flash_messages_render_after_a_redirect(flash_client: FlaskClient) -> None:
    """Flashed messages appear on the next page, styled and announced by kind."""
    html = flash_client.get("/_test/flash", follow_redirects=True).get_data(as_text=True)

    assert 'class="flash flash-success" role="status"' in html
    assert "Booking confirmed." in html
    assert 'class="flash flash-error" role="alert"' in html
    assert "That time was just taken." in html


def test_unknown_flash_categories_fall_back_to_info(flash_client: FlaskClient) -> None:
    """Messages with an unknown or info category use the info style."""
    html = flash_client.get("/_test/flash", follow_redirects=True).get_data(as_text=True)

    assert html.count('class="flash flash-info"') == 2


def test_flash_messages_are_escaped(flash_client: FlaskClient) -> None:
    """HTML in a message is shown as text, never run."""
    html = flash_client.get("/_test/flash", follow_redirects=True).get_data(as_text=True)

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_flash_messages_show_only_once(flash_client: FlaskClient) -> None:
    """A message disappears after it has been shown."""
    flash_client.get("/_test/flash", follow_redirects=True)

    assert "Booking confirmed." not in flash_client.get("/").get_data(as_text=True)
