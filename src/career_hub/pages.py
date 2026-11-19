"""Public pages and the values every template needs."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from flask import Blueprint, abort, render_template, request, url_for

from career_hub.config import get_settings
from career_hub.content import get_content

# A blueprint groups related routes. Its name ("pages") prefixes endpoint
# names, so the home page is url_for("pages.home").
bp = Blueprint("pages", __name__)


# @dataclass writes the boring class methods for us from the fields listed
# below: __init__ (so Name(a, b) works), __repr__ (a readable print-out) and
# __eq__ (two objects with equal fields compare equal).
# frozen=True: the object can't be changed after it's created; assigning to a
#   field raises an error. Safe to share between requests, and usable as a
#   dict key or in a set (as long as its fields can be too).
# slots=True: stores the fields in fixed "slots" instead of a per-object dict,
#   so objects use less memory, and a misspelled attribute raises an error
#   instead of silently creating a new one.
@dataclass(frozen=True, slots=True)
class NavItem:
    """One link in the main navigation."""

    endpoint: str  # the route it links to, e.g. "pages.cv"
    label: str  # the text shown
    # Other routes that count as "this section", so the link stays marked as
    # current on them too (a project page is part of Projects).
    # field(default_factory=frozenset) gives each item its own empty set;
    # frozenset is a set that can't be changed.
    also_current_on: frozenset[str] = field(default_factory=frozenset)

    def is_current(self, endpoint: str | None) -> bool:
        """True if `endpoint` (the page being shown) belongs to this item."""
        return endpoint == self.endpoint or endpoint in self.also_current_on


# Main navigation, in display order.
NAV_ITEMS: tuple[NavItem, ...] = (
    NavItem("pages.home", "Home"),
    NavItem("pages.cv", "CV"),
    NavItem("pages.projects", "Projects", also_current_on=frozenset({"pages.project"})),
    NavItem(
        "booking.page",
        "Book a call",
        also_current_on=frozenset({"booking.details", "booking.confirmed"}),
    ),
)


def absolute_url(path: str) -> str:
    """Turn a path such as "/cv" into a full URL, as link previews need.

    Uses SITE_URL when set; otherwise the address of the current request,
    e.g. "http://localhost:8000".
    """
    # request.url_root ends with "/"; rstrip removes it before adding the path.
    base = get_settings().site_url or request.url_root.rstrip("/")
    return base + path


# @bp.app_context_processor runs before every template is rendered, in the
# whole app (not only this blueprint), and adds the returned values to the
# template's variables. That's how base.html gets `nav_items`.
@bp.app_context_processor
def layout_context() -> dict[str, Any]:
    """Values every template can use: navigation, the year and absolute URLs."""
    return {
        "nav_items": NAV_ITEMS,
        # request.path is the path without the query string, e.g. "/cv".
        "canonical_url": absolute_url(request.path),
        "og_image_url": absolute_url(url_for("static", filename="img/og-default.png")),
        # .year reads one part of the date.
        "current_year": datetime.now(UTC).year,
    }


# @bp.get("/") makes this function handle GET requests to "/". A GET route
# answers other methods, such as POST, with 405 Method Not Allowed.
@bp.get("/")
def home() -> str:
    """The home page: an introduction, key facts, featured projects and links."""
    content = get_content()
    # A list comprehension: build a list from the projects whose `featured` is True.
    featured = [project for project in content.projects if project.meta.featured]
    return render_template("pages/home.html", cv=content.cv, featured=featured)


@bp.get("/cv")
def cv() -> str:
    """The CV page, built from content/cv.yaml."""
    # `cv=` makes the validated CV model available as `cv` in the template,
    # so the template can write {{ cv.profile.name }}.
    return render_template("pages/cv.html", cv=get_content().cv)


@bp.get("/projects")
def projects() -> str:
    """The portfolio: every project file in content/projects, in display order."""
    return render_template("pages/projects.html", projects=get_content().projects)


# <slug> is a URL variable: /projects/career-hub calls project(slug="career-hub").
# No route needs adding per project: any file in content/projects gets a page.
@bp.get("/projects/<slug>")
def project(slug: str) -> str:
    """One project's page, or 404 if no project file has this slug."""
    found = get_content().project(slug)
    if found is None:
        abort(404)
    return render_template("pages/project.html", project=found)
