"""Health checks for Docker, the host and uptime monitoring.

- /healthz (liveness): is the web process running? Hosts use it to decide
  whether to restart the app, so it deliberately doesn't touch the database:
  a database outage shouldn't make the host restart a healthy app in a loop.
- /readyz (readiness): can the app serve real pages? Checks the database too,
  for monitoring and for hosts that only route traffic to ready instances.
"""

from http import HTTPStatus

from flask import Blueprint, current_app

# text() wraps a raw SQL string so SQLAlchemy can run it.
from sqlalchemy import text

# The base class of every SQLAlchemy error, such as "can't connect".
from sqlalchemy.exc import SQLAlchemyError

from career_hub.db import get_session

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


@bp.get("/readyz")
# tuple[dict[str, str], int]: a JSON body and the HTTP status code.
def readyz() -> tuple[dict[str, str], int]:
    """200 when the database answers, 503 Service Unavailable when it doesn't."""
    try:
        # The cheapest possible query: it only proves the database responds.
        get_session().execute(text("SELECT 1"))
    except SQLAlchemyError:
        # logger.exception logs the message plus the error's traceback.
        current_app.logger.exception("Readiness check: database unreachable")
        return {"status": "unavailable", "database": "unreachable"}, HTTPStatus.SERVICE_UNAVAILABLE
    return {"status": "ok", "database": "ok"}, HTTPStatus.OK
