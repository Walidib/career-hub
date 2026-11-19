"""Booking calls: availability, the booking flow and the owner's booking pages."""

from flask import Flask

from career_hub.booking import owner_views


def init_app(app: Flask) -> None:
    """Register the booking pages."""
    app.register_blueprint(owner_views.bp)
