"""Who is signed in: the session, `current_user()` and `@owner_required`.

Flask keeps the session in a cookie signed with SECRET_KEY, so visitors can
read it but not change it. Signing in stores the user's id there, plus a
fingerprint of their password hash. Changing the password changes the
fingerprint, which signs out every existing session.
"""

import functools
import hashlib
from collections.abc import Callable
from urllib.parse import urlsplit

from flask import flash, g, redirect, request, session, url_for
from flask.typing import ResponseReturnValue

from career_hub.accounts.models import User
from career_hub.db import get_session

USER_ID_KEY = "user_id"
FINGERPRINT_KEY = "user_fingerprint"


def _fingerprint(user: User) -> str:
    """A short value derived from the password hash, which changes with the password."""
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:32]


def log_in(user: User) -> None:
    """Start a signed-in session for `user`.

    The old session is cleared first, so a session id planted before sign-in
    can't be reused afterwards (session fixation).
    """
    session.clear()
    session[USER_ID_KEY] = user.id
    session[FINGERPRINT_KEY] = _fingerprint(user)
    g.current_user = user


def log_out() -> None:
    """End the session, forgetting everything stored in it."""
    session.clear()
    g.current_user = None


def current_user() -> User | None:
    """The signed-in user, or None. Looked up once per request, then cached."""
    if "current_user" not in g:
        g.current_user = _load_user()
    user: User | None = g.current_user
    return user


def _load_user() -> User | None:
    user_id = session.get(USER_ID_KEY)
    if not isinstance(user_id, int):
        return None
    user = get_session().get(User, user_id)
    if user is None or session.get(FINGERPRINT_KEY) != _fingerprint(user):
        # The account is gone or its password changed: this session is no longer valid.
        session.clear()
        return None
    return user


def is_safe_redirect(target: str | None) -> bool:
    """True if `target` is a path on this site, so redirecting to it can't send
    the visitor to another site (an open redirect)."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return False
    parts = urlsplit(target)
    return not parts.scheme and not parts.netloc


def owner_required[**P](view: Callable[P, ResponseReturnValue]) -> Callable[P, ResponseReturnValue]:
    """Decorator for private pages: visitors who aren't signed in go to sign-in.

    The page they asked for is passed as `next`, so they come back to it
    after signing in. Only the owner has an account, so "signed in" means
    "is the owner".
    """

    # functools.wraps copies the view's name and docstring onto the wrapper,
    # which Flask needs to name the endpoint correctly.
    @functools.wraps(view)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
        if current_user() is None:
            flash("Please sign in to see that page.", "info")
            next_path = request.full_path.rstrip("?")
            return redirect(url_for("auth.sign_in", next=next_path))
        return view(*args, **kwargs)

    return wrapper
