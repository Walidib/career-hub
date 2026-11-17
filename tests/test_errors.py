from unittest.mock import patch

import pytest
from flask import Flask, g
from flask.testing import FlaskClient

from career_hub.db import get_session, rollback_current_session


def test_unknown_url_shows_the_custom_404_page(client: FlaskClient) -> None:
    response = client.get("/this-page-does-not-exist")
    html = response.get_data(as_text=True)

    assert response.status_code == 404
    assert "<title>Page not found · Walid Ibrahim</title>" in html
    assert "<h1>Page not found</h1>" in html
    assert '<nav aria-label="Main">' in html  # the normal layout, not a bare error


@pytest.fixture
def failing_app(app: Flask) -> Flask:
    """An app with a route that crashes, showing the 500 page instead of raising."""
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.get("/_test/boom")
    def boom() -> str:
        get_session()  # the request opened a session before failing
        msg = "boom"
        raise RuntimeError(msg)

    return app


def test_unhandled_error_shows_the_custom_500_page(failing_app: Flask) -> None:
    response = failing_app.test_client().get("/_test/boom")
    html = response.get_data(as_text=True)

    assert response.status_code == 500
    assert "<h1>Something went wrong</h1>" in html
    assert "boom" not in html  # no internal details leak to visitors


def test_500_page_rolls_back_the_requests_session(failing_app: Flask) -> None:
    with patch("career_hub.errors.rollback_current_session") as rollback:
        failing_app.test_client().get("/_test/boom")

    rollback.assert_called_once_with()


def test_rollback_without_a_session_does_nothing(app: Flask) -> None:
    with app.app_context():
        rollback_current_session()  # must not create or fail on a missing session
        assert "db_session" not in g
