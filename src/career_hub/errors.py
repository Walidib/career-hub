"""Custom error pages."""

from flask import Flask, render_template

# Werkzeug (Flask's foundation) has one exception class per HTTP error.
from werkzeug.exceptions import BadRequest, InternalServerError, NotFound, TooManyRequests

from career_hub.db import rollback_current_session


# The leading underscore in `_error` says the parameter is deliberately unused.
# tuple[str, int]: returns (html, status_code).
def bad_request(_error: BadRequest) -> tuple[str, int]:
    """Show the custom 400 page, for example when a form's CSRF token is missing."""
    return render_template("errors/400.html"), 400


def not_found(_error: NotFound) -> tuple[str, int]:
    """Show the custom 404 page for unknown URLs."""
    return render_template("errors/404.html"), 404


def too_many_requests(_error: TooManyRequests) -> tuple[str, int]:
    """Show the custom 429 page when a rate limit is reached."""
    return render_template("errors/429.html"), 429


def internal_error(_error: InternalServerError) -> tuple[str, int]:
    # Undo anything half-written by the failed request before showing the page.
    """Show the custom 500 page when a request fails with an unhandled error."""
    rollback_current_session()
    return render_template("errors/500.html"), 500


def init_app(app: Flask) -> None:
    """Register the custom error pages on the app."""
    # When a request ends in BadRequest (400), Flask calls bad_request for the page.
    app.register_error_handler(BadRequest, bad_request)
    app.register_error_handler(NotFound, not_found)
    app.register_error_handler(TooManyRequests, too_many_requests)
    app.register_error_handler(InternalServerError, internal_error)
