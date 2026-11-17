"""Custom error pages."""

from flask import Flask, render_template
from werkzeug.exceptions import BadRequest, InternalServerError, NotFound

from career_hub.db import rollback_current_session


def bad_request(_error: BadRequest) -> tuple[str, int]:
    """Show the custom 400 page, for example when a form's CSRF token is missing."""
    return render_template("errors/400.html"), 400


def not_found(_error: NotFound) -> tuple[str, int]:
    """Show the custom 404 page for unknown URLs."""
    return render_template("errors/404.html"), 404


def internal_error(_error: InternalServerError) -> tuple[str, int]:
    # Undo anything half-written by the failed request before showing the page.
    """Show the custom 500 page when a request fails with an unhandled error."""
    rollback_current_session()
    return render_template("errors/500.html"), 500


def init_app(app: Flask) -> None:
    """Register the custom error pages on the app."""
    app.register_error_handler(BadRequest, bad_request)
    app.register_error_handler(NotFound, not_found)
    app.register_error_handler(InternalServerError, internal_error)
