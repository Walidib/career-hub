"""Booking calls: availability, the booking flow and the owner's booking pages."""

from flask import Flask

from career_hub.booking import bookings_views, cli, manage_views, owner_views, public_views
from career_hub.booking.formatting import in_london, length_label, status_label
from career_hub.booking.links import manage_token


def init_app(app: Flask) -> None:
    """Register the booking pages and their template filters."""
    app.register_blueprint(owner_views.bp)
    app.register_blueprint(bookings_views.bp)
    app.register_blueprint(public_views.bp)
    app.register_blueprint(manage_views.bp)
    # {{ start | in_london }} and {{ length | length_label }} in templates.
    app.add_template_filter(in_london, "in_london")
    app.add_template_filter(length_label, "length_label")
    # {{ booking | status_label }}: "Confirmed", or who cancelled.
    app.add_template_filter(status_label, "status_label")
    # manage_token(id) in templates builds the signed link for a booking.
    app.add_template_global(manage_token, "manage_token")
    # `flask bookings remove-personal-data`.
    cli.init_app(app)
