"""Creating the owner account and changing its password."""

from datetime import UTC, datetime

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from career_hub.accounts.models import User
from career_hub.accounts.passwords import (
    dummy_hash,
    hash_password,
    needs_rehash,
    validate_password,
    verify_password,
)


class AccountError(Exception):
    """Base class for account errors, with a message safe to show the user."""


class InvalidEmailError(AccountError):
    """The email address is not valid."""


class OwnerExistsError(AccountError):
    """An owner account already exists; only one is allowed."""


class OwnerNotFoundError(AccountError):
    """No account has the given email address."""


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
    """Return True if the owner account has already been created."""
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
    """Replace the owner's password, after checking it against the rules.

    Raises OwnerNotFoundError if no account has that email, and
    WeakPasswordError if the new password breaks a rule.
    """
    email = normalise_email(email)
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        msg = f"No account found for {email}"
        raise OwnerNotFoundError(msg)
    validate_password(password, email=email)

    user.password_hash = hash_password(password)
    session.commit()
    return user


def authenticate(session: Session, *, email: str, password: str) -> User | None:
    """Return the user if the email and password match an account, otherwise None.

    Callers show one message for every failure, so visitors can't tell a wrong
    email from a wrong password. On success it records the sign-in time, and
    upgrades the stored hash if it was made with older, weaker settings.
    """
    try:
        email = normalise_email(email)
    except InvalidEmailError:
        user = None
    else:
        user = session.scalar(select(User).where(User.email == email))

    if user is None:
        verify_password(dummy_hash(), password)  # same work as a real check
        return None
    if not verify_password(user.password_hash, password):
        return None

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = datetime.now(UTC)
    session.commit()
    return user
