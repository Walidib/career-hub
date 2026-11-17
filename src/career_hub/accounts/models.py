"""The owner account."""

from datetime import datetime

# Column types (DateTime, String) and SQL functions (func.now()).
from sqlalchemy import DateTime, String, func

# Mapped[...] marks a class attribute as a database column of that Python type;
# mapped_column() sets the column's options.
from sqlalchemy.orm import Mapped, mapped_column

from career_hub.db import Base

EMAIL_MAX_LENGTH = 254  # the longest address SMTP allows


# Inheriting from Base registers the class as a table with SQLAlchemy.
class User(Base):
    """A person who can sign in. Only the site owner has an account."""

    # Double-underscore names ("dunder") have special meaning to libraries or
    # to Python. Here SQLAlchemy reads it as the table's name.
    __tablename__ = "users"

    # Mapped[int] = an integer column, NOT NULL. primary_key=True also makes
    # PostgreSQL number the rows automatically.
    id: Mapped[int] = mapped_column(primary_key=True)
    # Stored normalised (lower-case domain, see accounts.service), so the
    # unique constraint also catches the same address typed differently.
    # String(254) becomes VARCHAR(254).
    email: Mapped[str] = mapped_column(String(EMAIL_MAX_LENGTH), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # timezone=True stores the time zone too (TIMESTAMPTZ). server_default:
    # PostgreSQL fills in now() when a row is inserted without a value.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # `datetime | None` makes the column nullable: it's empty until first sign-in.
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # __repr__ is what Python shows for the object in logs and the debugger.
    # `self` is the object the method is called on.
    def __repr__(self) -> str:
        """A short description for logs and the debugger, without the password hash."""
        # {self.email!r} uses repr() of the value, which adds quotes around strings.
        return f"<User id={self.id} email={self.email!r}>"
