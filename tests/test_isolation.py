"""Each test starts with a clean database, even after the code under test commits."""

import pytest
from flask import Flask
from sqlalchemy import Column, Connection, Integer, MetaData, Table, func, inspect, select
from sqlalchemy.orm import Session

from career_hub.db import get_session

# A throwaway table, separate from the app's models. Postgres DDL is
# transactional, so creating it inside the test transaction is rolled back too.
probe = Table("isolation_probe", MetaData(), Column("id", Integer, primary_key=True))


def _row_count(session: Session) -> int:
    """The number of rows in the probe table."""
    return session.scalar(select(func.count()).select_from(probe)) or 0


# Run twice: whichever run goes second only passes if the first was rolled back.
@pytest.mark.parametrize("run", [1, 2])
def test_committed_rows_do_not_leak_between_tests(
    run: int, connection: Connection, db_session: Session
) -> None:
    """A committed row and a created table are gone in the next test."""
    assert not inspect(connection).has_table(probe.name)
    probe.create(connection)

    db_session.execute(probe.insert().values(id=run))
    db_session.commit()

    assert _row_count(db_session) == 1


@pytest.mark.parametrize("run", [1, 2])
def test_request_sessions_are_rolled_back_too(run: int, app: Flask, connection: Connection) -> None:
    """Commits made through the app's request session are rolled back as well."""
    probe.create(connection)

    with app.app_context():
        session = get_session()
        assert _row_count(session) == 0
        session.execute(probe.insert().values(id=run))
        session.commit()
        assert _row_count(session) == 1
