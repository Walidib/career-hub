"""A calendar file (.ics) for a booked call, so it opens in any calendar app.

The format is iCalendar (RFC 5545): plain text lines of NAME:value, with a
few rules this module follows:

- lines end with CRLF ("\\r\\n");
- lines longer than 75 bytes are "folded": continued on the next line,
  which starts with a space;
- in text values, backslash, semicolon, comma and newline are escaped.
"""

from datetime import UTC, datetime

MAX_LINE_BYTES = 75


def _escape(text: str) -> str:
    """Escape a text value. The backslash goes first, so later escapes aren't doubled."""
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _utc(moment: datetime) -> str:
    """A UTC timestamp in iCalendar form: 20310701T090000Z (the Z means UTC)."""
    return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _fold(line: str) -> str:
    """Split a line into pieces of at most 75 bytes, joined by CRLF and a space.

    Lengths count bytes in UTF-8, and a character is never split in half.
    """
    pieces: list[str] = []
    current = ""
    for character in line:
        # Continuation lines start with a space, which counts towards their 75.
        limit = MAX_LINE_BYTES if not pieces else MAX_LINE_BYTES - 1
        if len((current + character).encode()) > limit:
            pieces.append(current)
            current = character
        else:
            current += character
    pieces.append(current)
    return "\r\n ".join(pieces)


def calendar_event(
    *,
    uid: str,
    starts_at: datetime,
    ends_at: datetime,
    summary: str,
    description: str,
    created: datetime,
    sequence: int = 0,
    cancelled: bool = False,
) -> bytes:
    """An .ics file with one event, as UTF-8 bytes ready to attach to an email.

    METHOD:PUBLISH makes it a plain calendar entry, not a meeting invitation
    that asks the recipient to accept or decline. A later file with the same
    UID and a higher SEQUENCE replaces the entry (a moved call); with
    cancelled=True it removes it (METHOD:CANCEL, STATUS:CANCELLED).
    """
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//career-hub//booking//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:CANCEL" if cancelled else "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{_utc(created)}",
        f"DTSTART:{_utc(starts_at)}",
        f"DTEND:{_utc(ends_at)}",
        f"SUMMARY:{_escape(summary)}",
        f"DESCRIPTION:{_escape(description)}",
        f"SEQUENCE:{sequence}",
        "STATUS:CANCELLED" if cancelled else "STATUS:CONFIRMED",
        "TRANSP:OPAQUE",  # shows as busy in the calendar
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    # Every line, including the last, ends with CRLF.
    return "".join(_fold(line) + "\r\n" for line in lines).encode()
