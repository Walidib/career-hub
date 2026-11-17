"""Private pages for the site owner. Every route here needs @owner_required."""

from flask import Blueprint, render_template
from werkzeug.wrappers import Response

from career_hub.accounts.auth import current_user, owner_required

# url_prefix puts every route of this blueprint under /owner.
bp = Blueprint("owner", __name__, url_prefix="/owner")


@bp.after_request
def no_store(response: Response) -> Response:
    """Tell browsers and proxies not to keep copies of private pages."""
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.get("/")
@owner_required
def dashboard() -> str:
    """The owner's start page. The booking, tracker and flashcard tasks add to it."""
    return render_template("owner/dashboard.html", user=current_user())
