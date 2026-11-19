"""Sending email: one small interface, with an SMTP version and an in-memory one.

Code that sends email depends only on the Mailer interface (a Protocol), so
tests can swap in MemoryMailer and check what would have been sent, without
a mail server.
"""

from __future__ import annotations

import smtplib  # the standard library's SMTP client
from dataclasses import dataclass, field

# EmailMessage builds a correctly formatted email (headers, text, attachments).
from email.message import EmailMessage
from typing import Protocol

from flask import Flask, current_app

from career_hub.config import Settings

MAILER_KEY = "career_hub.mailer"


@dataclass(frozen=True, slots=True)
class Attachment:
    """A file attached to an email, such as a calendar invitation."""

    filename: str
    content: bytes
    # The MIME type as (main type, subtype), e.g. ("text", "calendar").
    mime_type: tuple[str, str]


@dataclass(frozen=True, slots=True, kw_only=True)
class Email:
    """One email, before it's turned into the SMTP format."""

    to: str
    subject: str
    text: str  # the body, as plain text
    reply_to: str | None = None
    attachments: tuple[Attachment, ...] = ()


class Mailer(Protocol):
    """Anything with a send(email) method.

    A Protocol describes a shape rather than a parent class: SmtpMailer and
    MemoryMailer don't inherit from it, but mypy accepts either wherever a
    Mailer is expected, because both have this method.
    """

    def send(self, email: Email) -> None:
        """Send one email, or raise an exception if it can't be sent."""


def to_message(email: Email, sender: str) -> EmailMessage:
    """Turn an Email into a standard email message."""
    message = EmailMessage()
    # Headers are set like dictionary keys.
    message["From"] = sender
    message["To"] = email.to
    message["Subject"] = email.subject
    if email.reply_to:
        message["Reply-To"] = email.reply_to
    message.set_content(email.text)
    for attachment in email.attachments:
        maintype, subtype = attachment.mime_type
        message.add_attachment(
            attachment.content, maintype=maintype, subtype=subtype, filename=attachment.filename
        )
    return message


@dataclass(frozen=True, slots=True)
class SmtpMailer:
    """Sends email through an SMTP server: Mailpit locally, a provider in production."""

    host: str
    port: int
    sender: str
    use_tls: bool = False
    username: str | None = None
    password: str | None = None
    timeout: float = 10.0  # seconds to wait for the server before giving up

    @classmethod
    def from_settings(cls, settings: Settings) -> SmtpMailer:
        """Build a mailer from the MAIL_* settings."""
        return cls(
            host=settings.mail_server,
            port=settings.mail_port,
            sender=settings.mail_from,
            use_tls=settings.mail_use_tls,
            username=settings.mail_username,
            password=settings.mail_password,
        )

    def send(self, email: Email) -> None:
        """Connect, optionally upgrade to TLS and log in, then send."""
        # `with` closes the connection when the block ends, even after an error.
        with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
            if self.use_tls:
                smtp.starttls()  # encrypt the connection before logging in
            if self.username and self.password:
                smtp.login(self.username, self.password)
            smtp.send_message(to_message(email, self.sender))


@dataclass
class MemoryMailer:
    """Keeps emails in a list instead of sending them, for tests."""

    sent: list[Email] = field(default_factory=list)

    def send(self, email: Email) -> None:
        """Record the email."""
        self.sent.append(email)


def init_app(app: Flask, mailer: Mailer) -> None:
    """Store the mailer on the app."""
    app.extensions[MAILER_KEY] = mailer


def get_mailer() -> Mailer:
    """The running app's mailer."""
    mailer: Mailer = current_app.extensions[MAILER_KEY]
    return mailer
