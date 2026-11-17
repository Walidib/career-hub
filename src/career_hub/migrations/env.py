"""Alembic environment, run by the `flask db` commands.

The database URL comes from the app's typed settings, so migrations always
target the same database as the app.
"""

from alembic import context
from sqlalchemy import create_engine

from career_hub import models  # noqa: F401  (registers every model on Base.metadata)
from career_hub.config import Settings
from career_hub.db import Base

target_metadata = Base.metadata


def _database_url() -> str:
    """The URL passed in by `flask db`, or the app settings' URL when run another way."""
    url = context.config.attributes.get("database_url")
    return url if isinstance(url, str) else Settings.from_env().database_url


def run_migrations_offline() -> None:
    """Print the SQL instead of running it (`flask db upgrade --sql`)."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and run the migrations inside one transaction."""
    engine = create_engine(_database_url())
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
