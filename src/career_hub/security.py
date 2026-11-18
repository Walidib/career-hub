"""Security headers on every response, and the rate limiter.

The headers tell browsers to refuse things this site never needs: scripts or
styles from other sites, being shown inside another site's frame, guessing
file types, and access to the camera or location.
"""

from flask import Flask

# Limiter counts requests per visitor and answers 429 Too Many Requests once a
# limit is reached. get_remote_address identifies visitors by IP address.
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.wrappers import Response

from career_hub.config import Environment, Settings, get_settings

# Content Security Policy: where the browser may load each kind of content
# from. 'self' means this site only. Joined with "; " into one header value.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",  # anything not listed below: this site only
        "img-src 'self' data:",  # data: allows the inline favicon in base.html
        "object-src 'none'",  # no plugins (Flash, Java applets …)
        "base-uri 'self'",  # stops injected <base> tags redirecting relative links
        "form-action 'self'",  # forms can only submit to this site
        "frame-ancestors 'none'",  # no other site may show these pages in a frame
    ]
)

# Headers added to every response. A dict maps each header name to its value.
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    # Don't guess a file's type from its content; trust the Content-Type header.
    "X-Content-Type-Options": "nosniff",
    # Older browsers' version of frame-ancestors 'none'.
    "X-Frame-Options": "DENY",
    # When following a link to another site, send only this site's origin, not the full URL.
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # Turn off browser features the site never uses. () means "allowed for nobody".
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    # Keep this site's windows separate from windows opened by other sites.
    "Cross-Origin-Opener-Policy": "same-origin",
}

# HTTPS only, for two years, including subdomains. Sent only in production,
# because local development runs on plain HTTP.
HSTS = "max-age=63072000; includeSubDomains"

# One limiter for the whole app. Routes opt in with @limiter.limit(...).
# key_func decides who is "the same visitor": here, the same IP address.
limiter = Limiter(key_func=get_remote_address)


def add_security_headers(response: Response) -> Response:
    """Add the security headers to a response before it's sent."""
    # .items() gives (key, value) pairs; setdefault only sets a header that a
    # view hasn't already set, so a page can still override one if it must.
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if get_settings().environment is Environment.PRODUCTION:
        response.headers.setdefault("Strict-Transport-Security", HSTS)
    return response


def init_app(app: Flask, settings: Settings) -> None:
    """Turn on the headers and the rate limiter for this app."""
    # after_request: Flask calls the function with every response, including
    # error pages and static files, and sends what it returns.
    app.after_request(add_security_headers)
    limiter.init_app(app)
    if settings.is_production and settings.ratelimit_storage_uri.startswith("memory://"):
        # Each gunicorn worker would keep its own counts, so the real limit
        # would be several times higher. Not fatal, but worth fixing.
        app.logger.warning(
            "RATELIMIT_STORAGE_URI is memory:// in production: each worker counts "
            "separately. Set it to shared storage such as redis://host:6379."
        )
