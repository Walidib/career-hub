"""Application factory."""

from flask import Flask

from career_hub import cli, db, health
from career_hub.config import SETTINGS_KEY, Settings


def create_app(settings: Settings | None = None) -> Flask:
    """Create and configure the Flask app.

    Settings come from environment variables unless passed in, which lets
    tests build an app with exactly the settings they need.
    """
    settings = settings or Settings.from_env()

    app = Flask(__name__)
    app.config.from_mapping(settings.flask_config())
    app.extensions[SETTINGS_KEY] = settings

    db.init_app(app, db.create_database(settings.database_url))
    cli.init_app(app)
    app.register_blueprint(health.bp)

    return app
