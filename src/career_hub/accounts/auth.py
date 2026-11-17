"""Who is signed in: the session, `current_user()` and `@owner_required`.

Flask keeps the session in a cookie signed with SECRET_KEY, so visitors can
read it but not change it. Signing in stores the user's id there, plus a
fingerprint of their password hash. Changing the password changes the
fingerprint, which signs out every existing session.
"""

import functools  # helpers for working with functions, such as wraps()
import hashlib  # standard library hash functions (SHA-256 here)
import time  # time.time(): seconds since 1 January 1970, as a float

# Callable is the type of "something you can call", such as a function.
from collections.abc import Callable
from urllib.parse import urlsplit  # splits a URL into scheme, host, path …

# flash: one-time messages. g: per-request storage. session: the signed cookie.
# redirect / url_for: send the browser elsewhere / build a URL from a route name.
from flask import flash, g, redirect, request, session, url_for

# ResponseReturnValue: any value a Flask view may return (str, Response, tuple …).
from flask.typing import ResponseReturnValue

from career_hub.accounts.models import User
from career_hub.config import SESSION_MAX_AGE
from career_hub.db import get_session

# The keys this module uses inside the session dictionary.
USER_ID_KEY = "user_id"
FINGERPRINT_KEY = "user_fingerprint"
SIGNED_IN_AT_KEY = "signed_in_at"


def _fingerprint(user: User) -> str:
    """A short value derived from the password hash, which changes with the password."""
    # .encode() turns the string into bytes, which hash functions need.
    # .hexdigest() gives the hash as text; [:32] keeps the first 32 characters.
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:32]


def log_in(user: User) -> None:
    """Start a signed-in session for `user`.

    The old session is cleared first, so a session id planted before sign-in
    can't be reused afterwards (session fixation).
    """
    session.clear()
    # The session works like a dictionary: session[key] = value stores a value.
    session[USER_ID_KEY] = user.id
    session[FINGERPRINT_KEY] = _fingerprint(user)
    # Stored as whole seconds; int() drops the fraction.
    session[SIGNED_IN_AT_KEY] = int(time.time())
    # permanent=True gives the cookie an expiry date (PERMANENT_SESSION_LIFETIME,
    # pushed back on each request) instead of lasting until the browser closes.
    session.permanent = True
    # g lives for one request only; caching the user there saves a query.
    g.current_user = user


def log_out() -> None:
    """End the session, forgetting everything stored in it."""
    session.clear()
    g.current_user = None


def current_user() -> User | None:
    """The signed-in user, or None. Looked up once per request, then cached."""
    # `"name" not in g` checks whether g has that attribute yet this request.
    if "current_user" not in g:
        g.current_user = _load_user()
    # Annotating the variable tells mypy its type; g itself is untyped.
    user: User | None = g.current_user
    return user


def _load_user() -> User | None:
    """Read the user id from the session and load that user, if still valid."""
    # .get() returns None when the key is missing, instead of raising KeyError.
    user_id = session.get(USER_ID_KEY)
    # isinstance(x, int) checks the type at runtime: ignore anything unexpected.
    if not isinstance(user_id, int):
        return None
    if _session_too_old():
        session.clear()
        return None
    # Session.get(Model, id) loads one row by its primary key (or returns None).
    user = get_session().get(User, user_id)
    if user is None or session.get(FINGERPRINT_KEY) != _fingerprint(user):
        # The account is gone or its password changed: this session is no longer valid.
        session.clear()
        return None
    return user


def _session_too_old() -> bool:
    """True when the session started more than SESSION_MAX_AGE ago, or has no start time."""
    signed_in_at = session.get(SIGNED_IN_AT_KEY)
    if not isinstance(signed_in_at, int):
        return True
    # .total_seconds() turns the timedelta into a number we can compare with.
    return time.time() - signed_in_at > SESSION_MAX_AGE.total_seconds()


def is_safe_redirect(target: str | None) -> bool:
    """True if `target` is a path on this site, so redirecting to it can't send
    the visitor to another site (an open redirect)."""
    # `not target` is True for None and for "" (both count as "empty").
    # "\\" is one backslash: inside quotes, a backslash must be written twice.
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return False
    parts = urlsplit(target)
    # A path on this site has no scheme ("https") and no host ("evil.example").
    return not parts.scheme and not parts.netloc


# A decorator is a function that takes a function and returns a new one.
# `owner_required[**P]` declares a type parameter P that stands for "whatever
# parameters the view has", so the wrapped view keeps the same signature.
# Callable[P, ResponseReturnValue]: a function taking P and returning a response.
def owner_required[**P](view: Callable[P, ResponseReturnValue]) -> Callable[P, ResponseReturnValue]:
    """Decorator for private pages: visitors who aren't signed in go to sign-in.

    The page they asked for is passed as `next`, so they come back to it
    after signing in. Only the owner has an account, so "signed in" means
    "is the owner".
    """

    # functools.wraps copies the view's name and docstring onto the wrapper,
    # which Flask needs to name the endpoint correctly.
    @functools.wraps(view)
    # *args collects positional arguments into a tuple and **kwargs collects
    # keyword arguments into a dict, so the wrapper accepts whatever the view does.
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
        if current_user() is None:
            flash("Please sign in to see that page.", "info")
            # full_path is the path plus query string; Flask adds a "?" even
            # when there's no query, so .rstrip("?") removes a trailing one.
            next_path = request.full_path.rstrip("?")
            # url_for builds "/sign-in?next=…"; extra arguments become the query.
            return redirect(url_for("auth.sign_in", next=next_path))
        # Signed in: call the real view with the same arguments it was given.
        return view(*args, **kwargs)

    return wrapper
