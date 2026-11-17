"""The owner account: model, password hashing and management commands."""

from flask import Flask

from career_hub.accounts import cli


def init_app(app: Flask) -> None:
    cli.init_app(app)
