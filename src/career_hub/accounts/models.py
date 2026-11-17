"""The owner account."""

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from career_hub.db import Base

EMAIL_MAX_LENGTH = 254  # the longest address SMTP allows


class User(Base):
    """A person who can sign in. Only the site owner has an account."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stored normalised (lower-case domain, see accounts.service), so the
    # unique constraint also catches the same address typed differently.
    email: Mapped[str] = mapped_column(String(EMAIL_MAX_LENGTH), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:
        # Never include the password hash in logs or error messages.
        """A short description for logs and the debugger, without the password hash."""
        return f"<User id={self.id} email={self.email!r}>"
