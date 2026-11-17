"""Application factory."""

from flask import Flask, current_app

from career_hub import health
from career_hub.config import Settings

SETTINGS_KEY = "career_hub.settings"


def create_app(settings: Settings | None = None) -> Flask:
    """Create and configure the Flask app.

    Settings come from environment variables unless passed in, which lets
    tests build an app with exactly the settings they need.
    """
    settings = settings or Settings.from_env()

    app = Flask(__name__)
    app.config.from_mapping(settings.flask_config())
    app.extensions[SETTINGS_KEY] = settings

    app.register_blueprint(health.bp)

    return app


def get_settings() -> Settings:
    """The typed settings of the app handling the current request."""
    settings: Settings = current_app.extensions[SETTINGS_KEY]
    return settings
