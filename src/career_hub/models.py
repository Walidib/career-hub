"""All database models.

Import every model module here, so Alembic's autogenerate sees each table.
"""

# Importing a model registers its table on Base.metadata, which is how
# Alembic's autogenerate finds it.
from career_hub.accounts.models import User
from career_hub.booking.models import AvailabilityWindow, BlockedDate, Booking

__all__ = ["AvailabilityWindow", "BlockedDate", "Booking", "User"]
