"""Application factory."""

from flask import Flask

from career_hub import accounts, cli, db, errors, health, owner, pages
from career_hub.config import SETTINGS_KEY, Settings


def create_app(settings: Settings | None = None, database: db.Database | None = None) -> Flask:
    """Create and configure the Flask app.

    Settings come from environment variables and the database from the
    settings, unless passed in. Tests pass both, so each test runs inside a
    transaction that is rolled back afterwards.
    """
    settings = settings or Settings.from_env()

    app = Flask(__name__)
    app.config.from_mapping(settings.flask_config())
    app.extensions[SETTINGS_KEY] = settings

    db.init_app(app, database or db.create_database(settings.database_url))
    cli.init_app(app)
    accounts.init_app(app)
    errors.init_app(app)
    app.register_blueprint(health.bp)
    app.register_blueprint(pages.bp)
    app.register_blueprint(owner.bp)

    return app
