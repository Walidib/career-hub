"""Health check used by Docker, the host and uptime monitoring."""

from flask import Blueprint

bp = Blueprint("health", __name__)


# Handles GET /healthz. Flask turns the returned dict into a JSON response.
@bp.get("/healthz")
def healthz() -> dict[str, str]:
    """Return {"status": "ok"} with status 200 while the app is running.

    It does not touch the database, so it reports whether the web process
    is alive, not whether every dependency is.
    """
    return {"status": "ok"}
