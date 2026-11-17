"""All database models.

Import every model module here, so Alembic's autogenerate sees each table.
"""

from career_hub.accounts.models import User

__all__ = ["User"]
