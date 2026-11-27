"""How the app is served: the host's proxy headers, and cache-busting static URLs."""

import hashlib
from functools import cache
from pathlib import Path
from typing import Any

from flask import Flask

# ProxyFix rewrites the request from X-Forwarded-* headers set by a proxy in
# front of the app, so request.remote_addr is the visitor's IP (not the
# proxy's) and request.scheme is "https" when the visitor used HTTPS.
from werkzeug.middleware.proxy_fix import ProxyFix

from career_hub.config import Settings

# Characters of the content hash used as the version, e.g. ?v=3f2a9c1b7d4e.
VERSION_LENGTH = 12


@cache
def file_version(path: Path) -> str:
    """A short hash of a file's contents. It changes whenever the file does.

    @cache keeps each answer, so every file is read and hashed only once per
    process. A new deployment starts new processes, which hash the new files.
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()[:VERSION_LENGTH]


def init_app(app: Flask, settings: Settings) -> None:
    """Trust the configured proxies and version static URLs."""
    if settings.trusted_proxies:
        # wsgi_app is the function that actually handles requests; wrapping it
        # lets ProxyFix adjust each request before Flask sees it. x_for and
        # x_proto say how many proxies to trust for each header.
        # - X-Forwarded-For: each proxy adds the address it received the
        #   request from, so the visitor's address is `trusted_proxies`
        #   entries from the end (on Render, 3: Cloudflare, Render's edge, and
        #   Render's internal proxy).
        # - X-Forwarded-Proto: only the proxy next to the app sets it, so
        #   exactly one is trusted. With 2, ProxyFix would look for a second
        #   value that isn't there and leave the scheme as http.
        # `type: ignore[method-assign]`: mypy objects to replacing a method on an
        # object, but this is exactly how Flask documents adding middleware.
        app.wsgi_app = ProxyFix(  # type: ignore[method-assign]
            app.wsgi_app, x_for=settings.trusted_proxies, x_proto=1
        )

    # Type hint for the folder: Flask allows None, but the app always has one.
    static_folder = Path(app.static_folder or "static")

    # url_defaults runs for every url_for() call and may add values to it.
    # values is the dict of URL arguments, such as {"filename": "css/main.css"}.
    @app.url_defaults
    def add_static_version(endpoint: str, values: dict[str, Any]) -> None:
        """Add ?v=<hash> to static file URLs, so browsers can cache them for long."""
        if endpoint == "static" and "filename" in values:
            path = static_folder / values["filename"]
            # .is_file() avoids an error for a typo in a template; the URL
            # then simply 404s, as it would without versioning.
            if path.is_file():
                values["v"] = file_version(path)
