"""The owner account: model, password hashing and management commands."""

from flask import Flask

from career_hub.accounts import cli


def init_app(app: Flask) -> None:
    """Register the account commands (`flask create-owner`, `flask set-owner-password`)."""
    cli.init_app(app)
