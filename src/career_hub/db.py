"""Database setup: declarative base, engine, and one session per request."""

from __future__ import annotations

from dataclasses import dataclass

from flask import Flask, current_app, g
from sqlalchemy import Engine, MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DATABASE_KEY = "career_hub.database"

# Predictable constraint names, so Alembic migrations can refer to them.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class for all models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


@dataclass(frozen=True, slots=True)
class Database:
    engine: Engine
    session_factory: sessionmaker[Session]


def create_database(database_url: str) -> Database:
    """Create the engine and session factory. No connection is made yet."""
    engine = create_engine(database_url, pool_pre_ping=True)
    return Database(
        engine=engine,
        session_factory=sessionmaker(engine, expire_on_commit=False),
    )


def init_app(app: Flask, database: Database) -> None:
    app.extensions[DATABASE_KEY] = database
    app.teardown_appcontext(_close_session)


def get_database() -> Database:
    database: Database = current_app.extensions[DATABASE_KEY]
    return database


def get_session() -> Session:
    """The session for the current request, created on first use."""
    if "db_session" not in g:
        g.db_session = get_database().session_factory()
    session: Session = g.db_session
    return session


def rollback_current_session() -> None:
    """Roll back the request's session, if the request opened one."""
    session: Session | None = g.get("db_session")
    if session is not None:
        session.rollback()


def _close_session(_exc: BaseException | None) -> None:
    session: Session | None = g.pop("db_session", None)
    if session is not None:
        session.close()
