import pytest
from flask.testing import FlaskCliRunner
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_hub.accounts.models import User
from career_hub.accounts.passwords import WeakPasswordError, verify_password
from career_hub.accounts.service import (
    InvalidEmailError,
    OwnerExistsError,
    OwnerNotFoundError,
    create_owner,
    normalise_email,
    set_owner_password,
)

PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "a different long passphrase"


# --- service -------------------------------------------------------------


def test_create_owner_stores_only_a_hash(db_session: Session) -> None:
    create_owner(db_session, email="owner@example.com", password=PASSWORD)

    user = db_session.scalars(select(User)).one()
    assert user.email == "owner@example.com"
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    assert verify_password(user.password_hash, PASSWORD)
    assert user.created_at is not None
    assert user.last_login_at is None


def test_only_one_owner_is_allowed(db_session: Session) -> None:
    create_owner(db_session, email="owner@example.com", password=PASSWORD)

    with pytest.raises(OwnerExistsError):
        create_owner(db_session, email="someone.else@example.com", password=PASSWORD)


def test_create_owner_rejects_a_weak_password(db_session: Session) -> None:
    with pytest.raises(WeakPasswordError):
        create_owner(db_session, email="owner@example.com", password="short")

    assert db_session.scalars(select(User)).first() is None


def test_create_owner_rejects_an_invalid_email(db_session: Session) -> None:
    with pytest.raises(InvalidEmailError):
        create_owner(db_session, email="not-an-email", password=PASSWORD)


@pytest.mark.parametrize("raw", ["Owner@Example.com", "  owner@example.com ", "OWNER@EXAMPLE.COM"])
def test_emails_are_normalised(raw: str) -> None:
    assert normalise_email(raw) == "owner@example.com"


def test_database_rejects_duplicate_emails(db_session: Session) -> None:
    db_session.add(User(email="owner@example.com", password_hash="x"))
    db_session.add(User(email="owner@example.com", password_hash="y"))

    with pytest.raises(IntegrityError, match="uq_users_email"):
        db_session.flush()


def test_set_owner_password_replaces_the_hash(db_session: Session) -> None:
    user = create_owner(db_session, email="owner@example.com", password=PASSWORD)
    old_hash = user.password_hash

    set_owner_password(db_session, email="Owner@Example.com", password=NEW_PASSWORD)

    assert user.password_hash != old_hash
    assert verify_password(user.password_hash, NEW_PASSWORD)
    assert not verify_password(user.password_hash, PASSWORD)


def test_set_owner_password_for_an_unknown_email(db_session: Session) -> None:
    with pytest.raises(OwnerNotFoundError):
        set_owner_password(db_session, email="nobody@example.com", password=NEW_PASSWORD)


def test_repr_does_not_include_the_hash(db_session: Session) -> None:
    user = create_owner(db_session, email="owner@example.com", password=PASSWORD)

    assert "argon2" not in repr(user)
    assert "owner@example.com" in repr(user)


# --- commands ------------------------------------------------------------


def _password_input(password: str, repeat: str | None = None) -> str:
    return f"{password}\n{repeat if repeat is not None else password}\n"


def test_create_owner_command(runner: FlaskCliRunner, db_session: Session) -> None:
    result = runner.invoke(
        args=["create-owner", "--email", "owner@example.com"],
        input=_password_input(PASSWORD),
    )

    assert result.exit_code == 0, result.output
    assert "Created owner account for owner@example.com." in result.output
    assert PASSWORD not in result.output  # the prompt hides what is typed
    user = db_session.scalars(select(User)).one()
    assert verify_password(user.password_hash, PASSWORD)


def test_create_owner_command_prompts_for_the_email(runner: FlaskCliRunner) -> None:
    result = runner.invoke(
        args=["create-owner"],
        input="owner@example.com\n" + _password_input(PASSWORD),
    )

    assert result.exit_code == 0, result.output


def test_create_owner_command_asks_again_when_passwords_differ(
    runner: FlaskCliRunner,
) -> None:
    result = runner.invoke(
        args=["create-owner", "--email", "owner@example.com"],
        input=_password_input(PASSWORD, "typo") + _password_input(PASSWORD),
    )

    assert result.exit_code == 0, result.output
    assert "do not match" in result.output.lower()


def test_create_owner_command_reports_errors(runner: FlaskCliRunner) -> None:
    result = runner.invoke(
        args=["create-owner", "--email", "owner@example.com"],
        input=_password_input("short"),
    )

    assert result.exit_code == 1
    assert "at least" in result.output


def test_create_owner_command_refuses_a_second_owner(runner: FlaskCliRunner) -> None:
    runner.invoke(
        args=["create-owner", "--email", "owner@example.com"],
        input=_password_input(PASSWORD),
    )
    result = runner.invoke(
        args=["create-owner", "--email", "other@example.com"],
        input=_password_input(PASSWORD),
    )

    assert result.exit_code == 1
    assert "already exists" in result.output


def test_set_owner_password_command(runner: FlaskCliRunner, db_session: Session) -> None:
    create_owner(db_session, email="owner@example.com", password=PASSWORD)

    result = runner.invoke(
        args=["set-owner-password", "--email", "owner@example.com"],
        input=_password_input(NEW_PASSWORD),
    )

    assert result.exit_code == 0, result.output
    assert "Password updated for owner@example.com." in result.output
    user = db_session.scalars(select(User)).one()
    assert verify_password(user.password_hash, NEW_PASSWORD)


def test_set_owner_password_command_for_unknown_email(runner: FlaskCliRunner) -> None:
    result = runner.invoke(
        args=["set-owner-password", "--email", "nobody@example.com"],
        input=_password_input(NEW_PASSWORD),
    )

    assert result.exit_code == 1
    assert "No account found" in result.output
