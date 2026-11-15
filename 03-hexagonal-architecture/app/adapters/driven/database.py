"""SQLAlchemy engine setup and schema creation.

This is an infrastructure detail: the domain and application never import it.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base shared by every persistence model."""


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    """SQLite ignores foreign keys unless this pragma is enabled per connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def build_engine(database_url: str, **engine_kwargs: Any) -> Engine:
    """Create an engine with the SQLite settings this project needs.

    Tests use this factory with an in-memory database, so production and test
    engines are configured exactly the same way.
    """
    connect_args = engine_kwargs.pop("connect_args", {})
    if database_url.startswith("sqlite"):
        # FastAPI runs sync endpoints in a thread pool, so one connection may be
        # used from a different thread than the one that created it.
        connect_args.setdefault("check_same_thread", False)

    engine = create_engine(database_url, connect_args=connect_args, **engine_kwargs)
    if database_url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


def init_db(engine: Engine) -> None:
    """Create tables for the lab.

    Production systems would use Alembic migrations; this phase keeps schema
    setup small so the focus stays on the dependency rule.
    """
    import app.adapters.driven.persistence.models  # noqa: F401  (register mappers)

    Base.metadata.create_all(bind=engine)
