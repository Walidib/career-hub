"""Scheduled tasks that an outside scheduler starts over HTTP.

Some hosts (such as Render's free tier) have no cron jobs or background
workers, so the data-retention job (docs/booking.md, section 9) can't run as
its own process there. Instead, a scheduler such as cron-job.org sends

    POST /tasks/remove-personal-data
    Authorization: Bearer <TASKS_TOKEN>

every 10 minutes, and the web app does the work. Without TASKS_TOKEN the
endpoint answers 404, so it only exists where it's configured. On hosts that
can run processes, `flask bookings remove-personal-data --repeat` does the
same job without HTTP.
"""

# hmac.compare_digest compares two strings in constant time: it takes as
# long whether the first or the last character differs, so an attacker can't
# guess the token one character at a time by measuring response times.
import hmac
from datetime import UTC, datetime
from http import HTTPStatus

# abort(404) stops the request and sends that error page.
from flask import Blueprint, abort, current_app, request

from career_hub.booking.retention import remove_personal_data
from career_hub.config import get_settings
from career_hub.db import get_session
from career_hub.security import limiter

bp = Blueprint("tasks", __name__, url_prefix="/tasks")

# A scheduler calls a few times an hour; anything far beyond that is someone
# else knocking on the door.
TASK_LIMIT = "30 per hour"


def _check_token() -> None:
    """Stop the request unless it carries the right "Authorization: Bearer" token."""
    expected = get_settings().tasks_token
    if expected is None:
        # Not configured: behave exactly like a page that doesn't exist.
        abort(HTTPStatus.NOT_FOUND)
    # request.headers.get returns "" here when the header is missing.
    header = request.headers.get("Authorization", "")
    # str.partition splits at the first space: "Bearer abc" -> ("Bearer", " ", "abc").
    scheme, _, token = header.partition(" ")
    # .encode() turns each string into bytes: compare_digest needs both
    # sides to be the same type, and bytes work for any characters.
    if scheme != "Bearer" or not hmac.compare_digest(token.encode(), expected.encode()):
        abort(HTTPStatus.UNAUTHORIZED)


@bp.get("/client-ip")
@limiter.limit(TASK_LIMIT)
def client_ip() -> dict[str, str]:
    """Show which address the app sees for the caller, for checking TRUSTED_PROXIES.

    `client_ip` is what the rate limiter counts by. `forwarded_for` is the raw
    X-Forwarded-For header: the addresses the proxies added, oldest first.
    Sending a made-up X-Forwarded-For and checking that `client_ip` is still
    the real address shows the proxies are counted correctly (docs/deploy.md).
    """
    _check_token()
    return {
        # remote_addr is the address ProxyFix picked (or the direct peer).
        "client_ip": request.remote_addr or "",
        "forwarded_for": request.headers.get("X-Forwarded-For", ""),
    }


@bp.post("/remove-personal-data")
@limiter.limit(TASK_LIMIT)
def remove_personal_data_task() -> dict[str, int]:
    """Clear bookers' details that are due, and report how many were cleared."""
    _check_token()
    cleared = remove_personal_data(get_session(), now=datetime.now(UTC))
    current_app.logger.info("Removed personal data from %d booking(s).", cleared)
    # Flask turns the dict into a JSON response: {"removed": 2}.
    return {"removed": cleared}
