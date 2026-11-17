"""Public pages and the values every template needs."""

from datetime import UTC, datetime
from typing import Any

from flask import Blueprint, render_template

bp = Blueprint("pages", __name__)

# Main navigation as (endpoint, label). Later tasks add the CV, portfolio and
# booking pages here.
NAV_ITEMS: list[tuple[str, str]] = [
    ("pages.home", "Home"),
]


@bp.app_context_processor
def layout_context() -> dict[str, Any]:
    return {
        "nav_items": NAV_ITEMS,
        "current_year": datetime.now(UTC).year,
    }


@bp.get("/")
def home() -> str:
    return render_template("pages/home.html")
