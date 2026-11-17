"""Password hashing and the password rules."""

import pytest

from career_hub.accounts.passwords import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    WeakPasswordError,
    hash_password,
    needs_rehash,
    validate_password,
    verify_password,
)

GOOD_PASSWORD = "correct horse battery staple"


def test_hash_is_argon2id_and_does_not_contain_the_password() -> None:
    """Hashes use argon2id and never contain the password."""
    password_hash = hash_password(GOOD_PASSWORD)

    assert password_hash.startswith("$argon2id$")
    assert GOOD_PASSWORD not in password_hash


def test_same_password_hashes_differently_each_time() -> None:
    """Each hash has its own random salt."""
    assert hash_password(GOOD_PASSWORD) != hash_password(GOOD_PASSWORD)


def test_verify_accepts_the_right_password() -> None:
    """The right password matches its hash."""
    assert verify_password(hash_password(GOOD_PASSWORD), GOOD_PASSWORD)


def test_verify_rejects_the_wrong_password() -> None:
    """A wrong password doesn't match."""
    assert not verify_password(hash_password(GOOD_PASSWORD), "wrong password!!")


def test_verify_rejects_a_malformed_hash() -> None:
    """A corrupt hash fails verification instead of raising."""
    assert not verify_password("not-a-hash", GOOD_PASSWORD)


def test_fresh_hashes_do_not_need_rehashing() -> None:
    """Hashes made with the current settings are up to date."""
    assert not needs_rehash(hash_password(GOOD_PASSWORD))


def test_hashes_with_weaker_settings_need_rehashing() -> None:
    """Hashes made with weaker settings are flagged for replacement."""
    from argon2 import PasswordHasher

    weak_hash = PasswordHasher(time_cost=1, memory_cost=8 * 1024).hash(GOOD_PASSWORD)

    assert needs_rehash(weak_hash)


def test_a_good_password_is_accepted() -> None:
    """A long passphrase passes the rules."""
    validate_password(GOOD_PASSWORD, email="owner@example.com")


@pytest.mark.parametrize(
    ("password", "message"),
    [
        ("x" * (MIN_PASSWORD_LENGTH - 1), "at least"),
        ("x" * (MAX_PASSWORD_LENGTH + 1), "at most"),
        ("Owner.Address@Example.com", "same as the email"),
    ],
)
def test_weak_passwords_are_rejected(password: str, message: str) -> None:
    """Too short, too long, or the same as the email: each is refused."""
    with pytest.raises(WeakPasswordError, match=message):
        validate_password(password, email="owner.address@example.com")
