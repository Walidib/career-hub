"""Booking calls: availability, the booking flow and the owner's booking pages."""

from flask import Flask

from career_hub.booking import manage_views, owner_views, public_views
from career_hub.booking.formatting import in_london, length_label
from career_hub.booking.links import manage_token


def init_app(app: Flask) -> None:
    """Register the booking pages and their template filters."""
    app.register_blueprint(owner_views.bp)
    app.register_blueprint(public_views.bp)
    app.register_blueprint(manage_views.bp)
    # {{ start | in_london }} and {{ length | length_label }} in templates.
    app.add_template_filter(in_london, "in_london")
    app.add_template_filter(length_label, "length_label")
    # manage_token(id) in templates builds the signed link for a booking.
    app.add_template_global(manage_token, "manage_token")
