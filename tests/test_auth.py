"""Signing in and out, @owner_required, CSRF protection and safe redirects."""

from datetime import UTC, datetime

import pytest
from argon2 import PasswordHasher
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from career_hub.accounts.auth import is_safe_redirect, owner_required
from career_hub.accounts.models import User
from career_hub.accounts.passwords import verify_password
from career_hub.accounts.service import authenticate, set_owner_password
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD, csrf_token, sign_in

# --- the done-when check: private pages ------------------------------------


def test_private_page_redirects_visitors_to_sign_in(client: FlaskClient) -> None:
    """A visitor who isn't signed in is sent to sign-in, remembering the page."""
    response = client.get("/owner/")

    assert response.status_code == 302
    assert response.headers["Location"] == "/sign-in?next=/owner/"


def test_private_page_loads_for_the_owner(owner_client: FlaskClient) -> None:
    """The signed-in owner sees the dashboard."""
    response = owner_client.get("/owner/")

    assert response.status_code == 200
    assert f"Signed in as <strong>{OWNER_EMAIL}</strong>" in response.get_data(as_text=True)


def test_private_pages_are_not_cached(owner_client: FlaskClient) -> None:
    """Private pages tell browsers not to store copies."""
    assert owner_client.get("/owner/").headers["Cache-Control"] == "no-store"


# --- signing in -------------------------------------------------------------


def test_sign_in_page_has_a_csrf_protected_form(client: FlaskClient) -> None:
    """The sign-in form carries a hidden CSRF token and the right autocomplete hints."""
    html = client.get("/sign-in").get_data(as_text=True)

    assert 'name="csrf_token" type="hidden"' in html
    assert 'autocomplete="username"' in html
    assert 'autocomplete="current-password"' in html


def test_sign_in_with_correct_details(
    client: FlaskClient, owner: User, db_session: Session
) -> None:
    """The right email and password sign in and go to the dashboard."""
    response = sign_in(client)

    assert response.status_code == 302
    assert response.headers["Location"] == "/owner/"
    # The app saved the sign-in time through its own session; reload our copy.
    db_session.refresh(owner)
    assert owner.last_login_at is not None
    assert "Signed in." in client.get("/owner/").get_data(as_text=True)


@pytest.mark.parametrize(
    ("email", "password"),
    [
        (OWNER_EMAIL, "wrong password entirely"),
        ("nobody@example.com", OWNER_PASSWORD),
        ("not-an-email", OWNER_PASSWORD),
    ],
)
def test_failed_sign_in_shows_one_generic_message(
    client: FlaskClient, owner: User, email: str, password: str
) -> None:
    """Wrong password, unknown email and invalid email all look the same to the visitor."""
    response = sign_in(client, email=email, password=password)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Email or password is incorrect." in html
    assert client.get("/owner/").status_code == 302  # still signed out


def test_empty_fields_are_reported(client: FlaskClient, owner: User) -> None:
    """Missing email or password shows field errors, not a sign-in attempt."""
    response = sign_in(client, email="", password="")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert html.count("This field is required.") == 2
    assert 'aria-invalid="true"' in html


def test_sign_in_without_csrf_token_is_rejected(client: FlaskClient, owner: User) -> None:
    """A form posted without a valid CSRF token, as another site would, is refused."""
    response = client.post(
        "/sign-in", data={"email": OWNER_EMAIL, "password": OWNER_PASSWORD, "csrf_token": "x"}
    )

    assert response.status_code == 400
    assert "The form expired" in response.get_data(as_text=True)
    assert client.get("/owner/").status_code == 302


def test_sign_in_returns_to_the_requested_page(client: FlaskClient, owner: User) -> None:
    """After signing in, the owner goes back to the page they asked for."""
    response = sign_in(client, next_path="/owner/?tab=bookings")

    assert response.headers["Location"] == "/owner/?tab=bookings"


@pytest.mark.parametrize(
    "next_path",
    ["https://evil.example/", "//evil.example/", "/\\evil.example", "javascript:alert(1)"],
)
def test_sign_in_ignores_unsafe_next(client: FlaskClient, owner: User, next_path: str) -> None:
    """A `next` that points to another site is ignored (no open redirect)."""
    response = sign_in(client, next_path=next_path)

    assert response.headers["Location"] == "/owner/"


def test_signed_in_owner_skips_the_sign_in_page(owner_client: FlaskClient) -> None:
    """Visiting sign-in while signed in goes straight to the dashboard."""
    response = owner_client.get("/sign-in")

    assert response.status_code == 302
    assert response.headers["Location"] == "/owner/"


def test_signing_in_replaces_the_session(client: FlaskClient, owner: User) -> None:
    """Values stored before sign-in are dropped, which prevents session fixation."""
    with client.session_transaction() as session:
        session["planted"] = "by an attacker"

    sign_in(client)

    with client.session_transaction() as session:
        assert "planted" not in session


def test_header_shows_dashboard_and_sign_out_when_signed_in(owner_client: FlaskClient) -> None:
    """The navigation offers the dashboard and a sign-out button to the owner."""
    html = owner_client.get("/").get_data(as_text=True)

    assert 'href="/owner/"' in html
    assert 'action="/sign-out"' in html


def test_header_hides_owner_links_from_visitors(client: FlaskClient) -> None:
    """Visitors see neither the dashboard link nor a sign-out button."""
    html = client.get("/").get_data(as_text=True)

    assert 'href="/owner/"' not in html
    assert "Sign out" not in html


# --- signing out ------------------------------------------------------------


def test_sign_out(owner_client: FlaskClient) -> None:
    """Signing out ends the session and goes to the home page."""
    token = csrf_token(owner_client, "/owner/")
    response = owner_client.post("/sign-out", data={"csrf_token": token})

    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    assert owner_client.get("/owner/").status_code == 302


def test_sign_out_without_csrf_token_is_rejected(owner_client: FlaskClient) -> None:
    """Another site can't sign the owner out: the request needs a CSRF token."""
    response = owner_client.post("/sign-out")

    assert response.status_code == 400
    assert owner_client.get("/owner/").status_code == 200  # still signed in


def test_sign_out_only_accepts_post(owner_client: FlaskClient) -> None:
    """A plain link (GET) can't sign the owner out."""
    assert owner_client.get("/sign-out").status_code == 405


# --- sessions and passwords -------------------------------------------------


def test_changing_the_password_signs_out_existing_sessions(
    owner_client: FlaskClient, db_session: Session
) -> None:
    """A new password invalidates every session started with the old one."""
    set_owner_password(db_session, email=OWNER_EMAIL, password="a brand new passphrase")

    assert owner_client.get("/owner/").status_code == 302


def test_deleted_account_signs_out_its_session(
    owner_client: FlaskClient, owner: User, db_session: Session
) -> None:
    """A session for an account that no longer exists is treated as signed out."""
    db_session.delete(owner)
    db_session.commit()

    assert owner_client.get("/owner/").status_code == 302


def test_authenticate_upgrades_weak_hashes(db_session: Session, owner: User) -> None:
    """Signing in replaces a hash made with older, weaker settings."""
    owner.password_hash = PasswordHasher(time_cost=1, memory_cost=8 * 1024).hash(OWNER_PASSWORD)
    weak_hash = owner.password_hash
    db_session.commit()

    user = authenticate(db_session, email=OWNER_EMAIL, password=OWNER_PASSWORD)

    assert user is owner
    assert owner.password_hash != weak_hash
    assert verify_password(owner.password_hash, OWNER_PASSWORD)


def test_authenticate_records_the_sign_in_time(db_session: Session, owner: User) -> None:
    """A successful sign-in sets last_login_at to now, in UTC."""
    before = datetime.now(UTC)

    authenticate(db_session, email="Owner@Example.com", password=OWNER_PASSWORD)

    assert owner.last_login_at is not None
    assert owner.last_login_at >= before


# --- helpers ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("target", "safe"),
    [
        ("/owner/", True),
        ("/owner/?tab=1", True),
        (None, False),
        ("", False),
        ("owner/", False),
        ("//evil.example", False),
        ("/\\evil.example", False),
        ("https://evil.example/", False),
    ],
)
def test_is_safe_redirect(target: str | None, safe: bool) -> None:
    """Only paths on this site count as safe redirect targets."""
    assert is_safe_redirect(target) is safe


def test_owner_required_protects_any_view(app: Flask, owner: User) -> None:
    """The decorator works on any route, not only the dashboard."""

    @app.get("/_test/private")
    @owner_required
    def private() -> str:
        """A test-only private page."""
        return "secret"

    client = app.test_client()
    assert client.get("/_test/private").status_code == 302
    sign_in(client)
    assert client.get("/_test/private").get_data(as_text=True) == "secret"
    assert private.__name__ == "private"  # functools.wraps kept the name
