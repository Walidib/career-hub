"""Custom error pages."""

from flask import Flask, render_template
from werkzeug.exceptions import InternalServerError, NotFound

from career_hub.db import rollback_current_session


def not_found(_error: NotFound) -> tuple[str, int]:
    return render_template("errors/404.html"), 404


def internal_error(_error: InternalServerError) -> tuple[str, int]:
    # Undo anything half-written by the failed request before showing the page.
    rollback_current_session()
    return render_template("errors/500.html"), 500


def init_app(app: Flask) -> None:
    app.register_error_handler(NotFound, not_found)
    app.register_error_handler(InternalServerError, internal_error)
