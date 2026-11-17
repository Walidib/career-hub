"""Creating the owner account and changing its password."""

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from career_hub.accounts.models import User
from career_hub.accounts.passwords import hash_password, validate_password


class AccountError(Exception):
    """Base class for account errors, with a message safe to show the user."""


class InvalidEmailError(AccountError):
    pass


class OwnerExistsError(AccountError):
    pass


class OwnerNotFoundError(AccountError):
    pass


def normalise_email(email: str) -> str:
    """Validated, with the domain lower-cased. No DNS lookup is made."""
    try:
        result = validate_email(email.strip(), check_deliverability=False)
    except EmailNotValidError as exc:
        raise InvalidEmailError(str(exc)) from None
    # The domain is case-insensitive; lower-case the whole address too, so
    # sign-in doesn't depend on how the address was typed.
    return result.normalized.lower()


def owner_exists(session: Session) -> bool:
    return (session.scalar(select(func.count()).select_from(User)) or 0) > 0


def create_owner(session: Session, *, email: str, password: str) -> User:
    """Create the one owner account. Raises if an owner already exists."""
    email = normalise_email(email)
    validate_password(password, email=email)
    if owner_exists(session):
        msg = "An owner account already exists. Use `flask set-owner-password` to change it."
        raise OwnerExistsError(msg)

    user = User(email=email, password_hash=hash_password(password))
    session.add(user)
    session.commit()
    return user


def set_owner_password(session: Session, *, email: str, password: str) -> User:
    email = normalise_email(email)
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        msg = f"No account found for {email}"
        raise OwnerNotFoundError(msg)
    validate_password(password, email=email)

    user.password_hash = hash_password(password)
    session.commit()
    return user
