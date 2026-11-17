"""Public pages and the values every template needs."""

from datetime import UTC, datetime
from typing import Any

from flask import Blueprint, render_template

# A blueprint groups related routes. Its name ("pages") prefixes endpoint
# names, so the home page is url_for("pages.home").
bp = Blueprint("pages", __name__)

# Main navigation as (endpoint, label). Later tasks add the CV, portfolio and
# booking pages here.
# list[tuple[str, str]]: a list of pairs of strings, (endpoint, label).
NAV_ITEMS: list[tuple[str, str]] = [
    ("pages.home", "Home"),
]


# @bp.app_context_processor runs before every template is rendered, in the
# whole app (not only this blueprint), and adds the returned values to the
# template's variables. That's how base.html gets `nav_items`.
@bp.app_context_processor
def layout_context() -> dict[str, Any]:
    """Values every template can use: the navigation items and the current year."""
    return {
        "nav_items": NAV_ITEMS,
        # .year reads one part of the date.
        "current_year": datetime.now(UTC).year,
    }


# @bp.get("/") makes this function handle GET requests to "/". A GET route
# answers other methods, such as POST, with 405 Method Not Allowed.
@bp.get("/")
def home() -> str:
    """The home page."""
    return render_template("pages/home.html")
