"""`flask bookings remove-personal-data`: the data-retention job.

Run it once (for a platform's cron, every 15 minutes), or with --repeat to keep
it running and repeat every 15 minutes (the `retention` service in the
compose files does this).
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime

import click
from flask import Flask, current_app
from flask.cli import AppGroup

from career_hub.booking.retention import RUN_EVERY, remove_personal_data
from career_hub.db import get_session

# A group of commands under `flask bookings`. Its commands run inside an app
# context automatically, so get_session() works in them.
bookings_cli = AppGroup("bookings", help="Booking maintenance.")


def _run_once() -> None:
    """Clear the details that are due, and report how many were cleared."""
    cleared = remove_personal_data(get_session(), now=datetime.now(UTC))
    # Log it as well as print it, so the count appears in the server's logs.
    current_app.logger.info("Removed personal data from %d booking(s).", cleared)
    click.echo(f"Removed personal data from {cleared} booking(s).")


def repeat_forever(task: Callable[[], None], *, sleep: Callable[[float], None]) -> None:
    """Run `task`, wait RUN_EVERY, and again, until the process is stopped.

    An error in one run is logged and the loop carries on, so a database that
    is briefly unreachable doesn't stop the job for good. `sleep` is passed in
    so tests can stop the loop instead of waiting.
    """
    while True:
        try:
            task()
        # Catch any error (database down, timeout …), log it with its
        # traceback, and try again next time.
        except Exception:
            current_app.logger.exception("The data-retention job failed; trying again later.")
            # Start the next run with a fresh session, not the failed one.
            get_session().rollback()
        sleep(RUN_EVERY.total_seconds())


# is_flag=True: --repeat takes no value; it's True when given, else False.
@bookings_cli.command("remove-personal-data")
@click.option(
    "--repeat",
    is_flag=True,
    help=f"Keep running, every {int(RUN_EVERY.total_seconds()) // 60} minutes.",
)
def remove_personal_data_command(repeat: bool) -> None:
    """Remove bookers' details 30 minutes after their call ends, or when it's cancelled."""
    if repeat:
        repeat_forever(_run_once, sleep=time.sleep)
    else:
        _run_once()


def init_app(app: Flask) -> None:
    """Add the `flask bookings` commands."""
    app.cli.add_command(bookings_cli)
