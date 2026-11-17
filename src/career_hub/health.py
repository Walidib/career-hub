"""Health check used by Docker, the host and uptime monitoring."""

from flask import Blueprint

# A blueprint named "health": its route is the endpoint "health.healthz".
bp = Blueprint("health", __name__)


# Handles GET /healthz. Flask turns the returned dict into a JSON response.
@bp.get("/healthz")
# dict[str, str]: a dictionary with string keys and string values.
def healthz() -> dict[str, str]:
    """Return {"status": "ok"} with status 200 while the app is running.

    It does not touch the database, so it reports whether the web process
    is alive, not whether every dependency is.
    """
    return {"status": "ok"}
