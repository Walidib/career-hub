"""Signed "manage your booking" links, sent only in the booker's emails.

A link's token is the booking's id, signed with SECRET_KEY by itsdangerous
(the library Flask uses to sign its session cookie). Anyone can read the id
inside, but changing it breaks the signature, so a token can't be guessed or
edited to reach someone else's booking.

The token itself never expires; the pages check the booking instead, so a
link stops working once the call has started (docs/booking.md, section 4).
"""

from itsdangerous import BadSignature, URLSafeSerializer

from career_hub.config import get_settings

# A salt keeps these signatures separate from others made with the same key,
# so a token signed for another purpose can't be used here.
SALT = "career-hub.booking.manage"


def _serializer() -> URLSafeSerializer:
    """A serializer that makes URL-safe signed tokens with the app's secret key."""
    return URLSafeSerializer(get_settings().secret_key, salt=SALT)


def manage_token(booking_id: int) -> str:
    """The signed token for a booking's manage link."""
    return _serializer().dumps(booking_id)


def booking_id_from(token: str) -> int | None:
    """The booking id inside a token, or None if the token is invalid or edited."""
    try:
        value = _serializer().loads(token)
    except BadSignature:
        return None
    # The signature is valid, but check the type too: only ints are ever signed.
    return value if isinstance(value, int) else None
