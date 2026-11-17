"""Password hashing with argon2id, and the password rules for the owner account."""

import secrets  # standard library: cryptographically secure random values

# functools.cache remembers a function's result, so later calls return it
# without running the function again.
from functools import cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# UPPER_CASE names are constants by convention (Python doesn't enforce it).
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256

# argon2-cffi's defaults follow the RFC 9106 recommendations for argon2id.
# The leading underscore marks it as private to this module, by convention.
_hasher = PasswordHasher()


# Subclassing ValueError: code that catches ValueError also catches this.
class WeakPasswordError(ValueError):
    """Raised when a new password does not meet the rules."""


# `-> None`: the function returns nothing; it either passes or raises.
def validate_password(password: str, *, email: str) -> None:
    """Check a new password against the rules, raising WeakPasswordError if it fails.

    The rules: between MIN_PASSWORD_LENGTH and MAX_PASSWORD_LENGTH characters, and
    not the same as the account's email address (ignoring case and spaces).
    The upper limit stops very long inputs from making hashing slow.
    """
    # len() is the number of characters in the string.
    if len(password) < MIN_PASSWORD_LENGTH:
        msg = f"Password must be at least {MIN_PASSWORD_LENGTH} characters"
        raise WeakPasswordError(msg)
    if len(password) > MAX_PASSWORD_LENGTH:
        msg = f"Password must be at most {MAX_PASSWORD_LENGTH} characters"
        raise WeakPasswordError(msg)
    # .casefold() is a stronger .lower() for comparing text without case.
    if password.strip().casefold() == email.strip().casefold():
        msg = "Password must not be the same as the email address"
        raise WeakPasswordError(msg)


def hash_password(password: str) -> str:
    """A salted argon2id hash. The password itself is never stored."""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Return True if `password` matches `password_hash`.

    A wrong password and a malformed or unknown hash both return False, so
    callers never have to handle argon2's exceptions.
    """
    try:
        return _hasher.verify(password_hash, password)
    # Catches either exception type. Python 3.14 allows this form without
    # brackets; older versions need `except (VerificationError, InvalidHashError):`.
    except VerificationError, InvalidHashError:
        return False


# @cache: the first call hashes a random value (slow on purpose, like any
# argon2 hash); every later call returns that same string instantly.
@cache
def dummy_hash() -> str:
    """A hash of a random value, made once.

    Sign-in verifies against it when the email is unknown, so a wrong email
    takes as long as a wrong password and response times don't reveal which
    addresses have accounts.
    """
    # token_hex(16) is 16 random bytes written as 32 hexadecimal characters.
    return hash_password(secrets.token_hex(16))


def needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with older settings and should be replaced."""
    return _hasher.check_needs_rehash(password_hash)
