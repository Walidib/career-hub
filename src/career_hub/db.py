"""Database setup: declarative base, engine, and one session per request."""

from __future__ import annotations

from dataclasses import dataclass

# g: storage that lasts for one request, used here for that request's session.
from flask import Flask, current_app, g

# Engine: manages a pool of database connections. MetaData: the set of tables.
from sqlalchemy import Engine, MetaData, create_engine

# DeclarativeBase: models inherit from it. sessionmaker: a factory that
# creates Session objects with the same settings each time.
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DATABASE_KEY = "career_hub.database"

# Predictable constraint names, so Alembic migrations can refer to them.
# %(table_name)s and the like are placeholders SQLAlchemy fills in, so a
# unique constraint on users.email is named uq_users_email.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class for all models."""

    # Every model shares this MetaData, so all tables use the naming convention.
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# @dataclass writes the boring class methods for us from the fields listed
# below: __init__ (so Name(a, b) works), __repr__ (a readable print-out) and
# __eq__ (two objects with equal fields compare equal).
# frozen=True: the object can't be changed after it's created; assigning to a
#   field raises an error. Safe to share between requests, and usable as a
#   dict key or in a set (as long as its fields can be too).
# slots=True: stores the fields in fixed "slots" instead of a per-object dict,
#   so objects use less memory, and a misspelled attribute raises an error
#   instead of silently creating a new one.
# Here it holds a read-only pair: the engine and its session factory.
@dataclass(frozen=True, slots=True)
class Database:
    """The engine (connection pool) and the factory that creates sessions from it."""

    engine: Engine
    # sessionmaker[Session]: a generic type, "a sessionmaker that makes Sessions".
    session_factory: sessionmaker[Session]


def create_database(database_url: str) -> Database:
    """Create the engine and session factory. No connection is made yet."""
    # pool_pre_ping checks a pooled connection still works before using it,
    # so a restarted database doesn't cause errors.
    engine = create_engine(database_url, pool_pre_ping=True)
    return Database(
        engine=engine,
        # expire_on_commit=False keeps objects readable after commit without
        # reloading them from the database.
        session_factory=sessionmaker(engine, expire_on_commit=False),
    )


def init_app(app: Flask, database: Database) -> None:
    """Store the database on the app and close each request's session when it ends."""
    app.extensions[DATABASE_KEY] = database
    # Flask calls _close_session at the end of every request (and CLI command).
    app.teardown_appcontext(_close_session)


def get_database() -> Database:
    """The Database (engine and session factory) of the running app."""
    database: Database = current_app.extensions[DATABASE_KEY]
    return database


def get_session() -> Session:
    """The session for the current request, created on first use."""
    # Create the session only on first use, so pages that don't need the
    # database never open one.
    if "db_session" not in g:
        g.db_session = get_database().session_factory()
    session: Session = g.db_session
    return session


def rollback_current_session() -> None:
    """Roll back the request's session, if the request opened one."""
    # g.get(name) returns None when nothing was stored, instead of raising.
    session: Session | None = g.get("db_session")
    if session is not None:
        session.rollback()


def _close_session(_exc: BaseException | None) -> None:
    """Close the request's session, if one was opened. Runs at the end of every request."""
    # g.pop(name, None) removes the value and returns it (None if absent).
    session: Session | None = g.pop("db_session", None)
    if session is not None:
        session.close()
