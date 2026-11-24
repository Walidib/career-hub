"""Application factory."""

from flask import Flask

# Importing modules (not names) lets us call accounts.init_app(app) and so on.
from career_hub import (
    accounts,
    booking,
    cli,
    content,
    db,
    errors,
    health,
    mail,
    owner,
    pages,
    security,
    serving,
    tasks,
)
from career_hub.config import SETTINGS_KEY, Settings


def create_app(
    settings: Settings | None = None,
    database: db.Database | None = None,
    mailer: mail.Mailer | None = None,
) -> Flask:
    """Create and configure the Flask app.

    Settings come from environment variables, and the database and mailer
    from the settings, unless passed in. Tests pass all three, so each test
    runs inside a rolled-back transaction and no email is really sent.
    """
    # Use the settings passed in, or read them from the environment.
    settings = settings or Settings.from_env()

    # __name__ is this module's name; Flask uses it to find templates and static files.
    app = Flask(__name__)
    # Copy the settings into Flask's own config dict (SECRET_KEY, DEBUG …).
    app.config.from_mapping(settings.flask_config())
    app.extensions[SETTINGS_KEY] = settings

    db.init_app(app, database or db.create_database(settings.database_url))
    # Tests pass a MemoryMailer; otherwise email goes out over SMTP.
    mail.init_app(app, mailer or mail.SmtpMailer.from_settings(settings))
    # Load and validate the CV and projects now, so mistakes stop the app at
    # start-up (with a clear ContentError) instead of breaking a page later.
    content.init_app(app, content.load_content(settings.content_dir or content.DEFAULT_CONTENT_DIR))
    cli.init_app(app)
    accounts.init_app(app)
    booking.init_app(app)
    errors.init_app(app)
    security.init_app(app, settings)
    serving.init_app(app, settings)
    # register_blueprint adds a blueprint's routes to the app.
    app.register_blueprint(health.bp)
    app.register_blueprint(pages.bp)
    app.register_blueprint(owner.bp)
    app.register_blueprint(tasks.bp)

    return app
