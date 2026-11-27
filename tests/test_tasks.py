"""The scheduled-task endpoint: POST /tasks/remove-personal-data with a bearer token."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from career_hub import create_app
from career_hub.booking.models import Booking, CallMethod
from career_hub.config import MIN_TASKS_TOKEN_LENGTH, ConfigError, Settings
from career_hub.db import Database
from career_hub.mail import MemoryMailer

TOKEN = "t" * MIN_TASKS_TOKEN_LENGTH
PATH = "/tasks/remove-personal-data"


@pytest.fixture
def task_client(settings: Settings, database: Database) -> FlaskClient:
    """A client for an app with TASKS_TOKEN set."""
    # dataclasses.replace copies the frozen settings with one field changed.
    app = create_app(replace(settings, tasks_token=TOKEN), database=database, mailer=MemoryMailer())
    return app.test_client()


def bearer(token: str) -> dict[str, str]:
    """The Authorization header a scheduler sends."""
    return {"Authorization": f"Bearer {token}"}


def test_clears_due_bookings_and_reports_how_many(
    task_client: FlaskClient, db_session: Session
) -> None:
    """With the right token, due bookings are cleared and the count comes back as JSON."""
    ended = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(days=2)
    # Round down to a quarter hour, as the booking table requires.
    ended -= timedelta(minutes=ended.minute % 15)
    booking = Booking(
        method=CallMethod.TEAMS, name="Ada Example", email="ada@example.com", company="Example"
    )
    booking.set_time(ended - timedelta(minutes=30), ended)
    db_session.add(booking)
    db_session.commit()

    response = task_client.post(PATH, headers=bearer(TOKEN))

    assert response.status_code == 200
    assert response.json == {"removed": 1}
    db_session.refresh(booking)
    assert booking.name is None
    assert booking.anonymised_at is not None


def test_nothing_due_reports_zero(task_client: FlaskClient) -> None:
    """A run with nothing to clear still succeeds."""
    response = task_client.post(PATH, headers=bearer(TOKEN))

    assert response.json == {"removed": 0}


@pytest.mark.parametrize(
    "headers",
    [
        {},  # no header at all
        bearer("wrong" * 10),
        bearer(TOKEN[:-1]),  # one character short
        {"Authorization": TOKEN},  # missing "Bearer "
        {"Authorization": f"Basic {TOKEN}"},
    ],
)
def test_wrong_or_missing_token_is_refused(
    task_client: FlaskClient, headers: dict[str, str]
) -> None:
    """Anything but the exact bearer token gets 401 Unauthorized."""
    response = task_client.post(PATH, headers=headers)

    assert response.status_code == 401


def test_endpoint_does_not_exist_without_a_token(client: FlaskClient) -> None:
    """Without TASKS_TOKEN the endpoint answers 404, whatever is sent."""
    response = client.post(PATH, headers=bearer(TOKEN))

    assert response.status_code == 404


def test_only_post_is_accepted(task_client: FlaskClient) -> None:
    """A GET (say, from a crawler following a link) doesn't run the job."""
    response = task_client.get(PATH, headers=bearer(TOKEN))

    assert response.status_code == 405


# --- the TASKS_TOKEN setting --------------------------------------------------------------


def test_tasks_token_setting() -> None:
    """TASKS_TOKEN is optional, trimmed, and must be long when set."""
    assert Settings.from_env({}).tasks_token is None
    assert Settings.from_env({"TASKS_TOKEN": "  "}).tasks_token is None
    assert Settings.from_env({"TASKS_TOKEN": f" {TOKEN} "}).tasks_token == TOKEN
    with pytest.raises(ConfigError, match="TASKS_TOKEN must be at least 32"):
        Settings.from_env({"TASKS_TOKEN": "short"})


# --- GET /tasks/client-ip -------------------------------------------------------------------


def test_client_ip_shows_the_address_the_limiter_counts(
    settings: Settings, database: Database
) -> None:
    """Behind two proxies, the visitor is the second address from the end.

    A made-up first entry (sent by the visitor) is ignored, so it can't be
    used to get a fresh rate limit.
    """
    app = create_app(
        replace(settings, tasks_token=TOKEN, trusted_proxies=2),
        database=database,
        mailer=MemoryMailer(),
    )
    chain = "198.51.100.66, 203.0.113.7, 104.16.0.1"  # made-up, visitor, Cloudflare

    response = app.test_client().get(
        "/tasks/client-ip", headers={**bearer(TOKEN), "X-Forwarded-For": chain}
    )

    assert response.json == {"client_ip": "203.0.113.7", "forwarded_for": chain}


def test_client_ip_needs_the_token(task_client: FlaskClient) -> None:
    """Without the token it's refused, like the other task endpoints."""
    assert task_client.get("/tasks/client-ip").status_code == 401
