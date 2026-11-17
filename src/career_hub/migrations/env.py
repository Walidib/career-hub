"""Alembic environment, run by the `flask db` commands.

The database URL comes from the app's typed settings, so migrations always
target the same database as the app.
"""

# context: Alembic's view of the current run (its config, its connection …).
from alembic import context
from sqlalchemy import create_engine

# Imported only for its side effect. The noqa marker for rule F401 at the end
# of the line tells ruff not to report "imported but unused" for this line.
from career_hub import models  # noqa: F401  (registers every model on Base.metadata)
from career_hub.config import Settings
from career_hub.db import Base

# The tables the models describe; autogenerate compares them with the database.
target_metadata = Base.metadata


def _database_url() -> str:
    """The URL passed in by `flask db`, or the app settings' URL when run another way."""
    url = context.config.attributes.get("database_url")
    # Use the URL from `flask db` if one was passed, else read the settings.
    return url if isinstance(url, str) else Settings.from_env().database_url


def run_migrations_offline() -> None:
    """Print the SQL instead of running it (`flask db upgrade --sql`)."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        # Write values straight into the printed SQL instead of as parameters.
        literal_binds=True,
        # Let autogenerate notice column type changes, not only new or removed columns.
        compare_type=True,
    )
    # `with` opens a block that cleans up after itself: the transaction is committed
    # at the end of the block, or rolled back if something inside raises.
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and run the migrations inside one transaction."""
    engine = create_engine(_database_url())
    # `as connection` names the opened connection; it's closed when the block ends.
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


# This code runs when Alembic loads the file: offline mode prints SQL (--sql).
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
