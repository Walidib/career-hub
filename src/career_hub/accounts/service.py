"""Creating the owner account and changing its password."""

# `from X import A, B` brings just those names into this file, so we can
# write `datetime.now(UTC)` instead of `datetime.datetime.now(datetime.UTC)`.
from datetime import UTC, datetime

from email_validator import EmailNotValidError, validate_email

# select(): starts a SQL SELECT query. func: SQL functions such as COUNT().
from sqlalchemy import func, select

# Session: SQLAlchemy's unit of work, which runs queries and saves changes.
from sqlalchemy.orm import Session

from career_hub.accounts.models import User

# Brackets let one import span several lines; one name per line keeps diffs small.
from career_hub.accounts.passwords import (
    dummy_hash,  # a throwaway hash, so failed sign-ins all take the same time
    hash_password,  # turns a password into a salted argon2id hash
    needs_rehash,  # True when a hash was made with older, weaker settings
    validate_password,  # checks length and "not the same as the email"
    verify_password,  # checks a password against a stored hash
)


# `class B(A)` makes B a subclass of A. These exceptions all inherit from
# AccountError, so `except AccountError` catches any of them in one place.
class AccountError(Exception):
    """Base class for account errors, with a message safe to show the user."""


class InvalidEmailError(AccountError):
    """The email address is not valid."""


class OwnerExistsError(AccountError):
    """An owner account already exists; only one is allowed."""


class OwnerNotFoundError(AccountError):
    """No account has the given email address."""


# `email: str` is a type hint: the parameter should be a string.
# `-> str` says the function returns a string. Python doesn't enforce hints
# at runtime; mypy checks them before the code runs.
def normalise_email(email: str) -> str:
    """Validated, with the domain lower-cased. No DNS lookup is made."""
    # try/except: run the `try` block; if it raises EmailNotValidError, run
    # the `except` block instead of crashing.
    try:
        # .strip() removes spaces at both ends. check_deliverability=False
        # skips looking up the domain on the internet.
        result = validate_email(email.strip(), check_deliverability=False)
    # `as exc` stores the caught exception in a variable.
    except EmailNotValidError as exc:
        # Re-raise as our own error type. `from None` hides the library's
        # original exception, so error output stays short.
        raise InvalidEmailError(str(exc)) from None
    # The domain is case-insensitive; lower-case the whole address too, so
    # sign-in doesn't depend on how the address was typed.
    return result.normalized.lower()


def owner_exists(session: Session) -> bool:
    """Return True if the owner account has already been created."""
    # select(func.count()).select_from(User) builds: SELECT count(*) FROM users.
    # session.scalar() runs it and returns the first column of the first row
    # (here, the number), or None if there are no rows.
    # `x or 0` gives 0 when x is None, so the comparison always gets a number.
    return (session.scalar(select(func.count()).select_from(User)) or 0) > 0


# A bare `*` in the parameters means everything after it must be passed by
# name: create_owner(session, email="…", password="…"). That stops the email
# and password being swapped by accident.
def create_owner(session: Session, *, email: str, password: str) -> User:
    """Create the one owner account. Raises if an owner already exists."""
    email = normalise_email(email)
    validate_password(password, email=email)
    if owner_exists(session):
        msg = "An owner account already exists. Use `flask set-owner-password` to change it."
        raise OwnerExistsError(msg)

    # Creating a User object doesn't touch the database yet.
    user = User(email=email, password_hash=hash_password(password))
    session.add(user)  # mark it to be inserted
    session.commit()  # run the INSERT and make it permanent
    return user


def set_owner_password(session: Session, *, email: str, password: str) -> User:
    """Replace the owner's password, after checking it against the rules.

    Raises OwnerNotFoundError if no account has that email, and
    WeakPasswordError if the new password breaks a rule.
    """
    email = normalise_email(email)
    # select(User).where(User.email == email) builds:
    #   SELECT * FROM users WHERE email = :email
    # `User.email == email` isn't a Python comparison here: SQLAlchemy turns it
    # into SQL and sends the value separately as a parameter (no SQL injection).
    # session.scalar() returns the first matching User object, or None.
    # (session.scalars() would return all matches, to loop over.)
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        # An f-string: {email} inside the quotes is replaced by its value.
        msg = f"No account found for {email}"
        raise OwnerNotFoundError(msg)
    validate_password(password, email=email)

    # Changing an attribute of a loaded object is enough: the session notices
    # and sends an UPDATE on commit.
    user.password_hash = hash_password(password)
    session.commit()
    return user


# `User | None` means "a User, or None": the function returns None on failure.
def authenticate(session: Session, *, email: str, password: str) -> User | None:
    """Return the user if the email and password match an account, otherwise None.

    Callers show one message for every failure, so visitors can't tell a wrong
    email from a wrong password. On success it records the sign-in time, and
    upgrades the stored hash if it was made with older, weaker settings.
    """
    # try/except/else: `else` runs only when the `try` block raised nothing.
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
    # datetime.now(UTC) is the current time with a time zone attached (UTC),
    # which the time-zone-aware database column expects.
    user.last_login_at = datetime.now(UTC)
    session.commit()
    return user
