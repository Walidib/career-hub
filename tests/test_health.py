"""The /healthz endpoint."""

from flask.testing import FlaskClient


def test_healthz_returns_ok(client: FlaskClient) -> None:
    """The health check answers 200 with a JSON status."""
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_healthz_rejects_post(client: FlaskClient) -> None:
    """The health check only accepts GET requests."""
    response = client.post("/healthz")

    assert response.status_code == 405
