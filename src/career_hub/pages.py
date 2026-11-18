"""Public pages and the values every template needs."""

from datetime import UTC, datetime
from typing import Any

from flask import Blueprint, render_template

from career_hub.content import get_content

# A blueprint groups related routes. Its name ("pages") prefixes endpoint
# names, so the home page is url_for("pages.home").
bp = Blueprint("pages", __name__)

# Main navigation as (endpoint, label). Later tasks add the portfolio and
# booking pages here.
# list[tuple[str, str]]: a list of pairs of strings, (endpoint, label).
NAV_ITEMS: list[tuple[str, str]] = [
    ("pages.home", "Home"),
    ("pages.cv", "CV"),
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


@bp.get("/cv")
def cv() -> str:
    """The CV page, built from content/cv.yaml."""
    # `cv=` makes the validated CV model available as `cv` in the template,
    # so the template can write {{ cv.profile.name }}.
    return render_template("pages/cv.html", cv=get_content().cv)
