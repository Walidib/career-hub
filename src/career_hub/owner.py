"""Private pages for the site owner. Every route here needs @owner_required."""

from flask import Blueprint, render_template

# Response: the object Flask sends back, with status, headers and body.
from werkzeug.wrappers import Response

from career_hub.accounts.auth import current_user, owner_required

# url_prefix puts every route of this blueprint under /owner.
bp = Blueprint("owner", __name__, url_prefix="/owner")


# @bp.after_request runs after every request handled by this blueprint,
# and can change the response before it's sent.
@bp.after_request
def no_store(response: Response) -> Response:
    """Tell browsers and proxies not to keep copies of private pages."""
    # Headers behave like a dict: assigning a key sets that header.
    response.headers["Cache-Control"] = "no-store"
    return response


# Decorators apply bottom-up: @owner_required wraps dashboard first, then
# @bp.get registers the protected version as the route for GET /owner/.
@bp.get("/")
@owner_required
def dashboard() -> str:
    """The owner's start page. The booking, tracker and flashcard tasks add to it."""
    # Keyword arguments to render_template become template variables (`user`).
    return render_template("owner/dashboard.html", user=current_user())
