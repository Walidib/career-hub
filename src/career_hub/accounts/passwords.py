"""Password hashing with argon2id, and the password rules for the owner account."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256

# argon2-cffi's defaults follow the RFC 9106 recommendations for argon2id.
_hasher = PasswordHasher()


class WeakPasswordError(ValueError):
    """Raised when a new password does not meet the rules."""


def validate_password(password: str, *, email: str) -> None:
    """Check a new password against the rules, raising WeakPasswordError if it fails.

    The rules: between MIN_PASSWORD_LENGTH and MAX_PASSWORD_LENGTH characters, and
    not the same as the account's email address (ignoring case and spaces).
    The upper limit stops very long inputs from making hashing slow.
    """
    if len(password) < MIN_PASSWORD_LENGTH:
        msg = f"Password must be at least {MIN_PASSWORD_LENGTH} characters"
        raise WeakPasswordError(msg)
    if len(password) > MAX_PASSWORD_LENGTH:
        msg = f"Password must be at most {MAX_PASSWORD_LENGTH} characters"
        raise WeakPasswordError(msg)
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
    except VerificationError, InvalidHashError:
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with older settings and should be replaced."""
    return _hasher.check_needs_rehash(password_hash)
