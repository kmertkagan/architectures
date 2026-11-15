"""Database engine, session factory and the FastAPI session dependency."""

from collections.abc import Iterator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Declarative base shared by every ORM model."""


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


settings = get_settings()
engine = build_engine(settings.database_url)

# expire_on_commit=False keeps loaded attributes usable after the service commits,
# so routers can serialize ORM objects without triggering surprise lazy loads.
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """One session per request. Closing it rolls back any uncommitted work."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(target_engine: Engine | None = None) -> None:
    """Create tables for the lab.

    Production systems would use Alembic migrations instead; Phase 1 keeps the
    schema setup deliberately small so the focus stays on the layers.
    """
    import app.models  # noqa: F401  (importing registers every mapper)

    Base.metadata.create_all(bind=target_engine or engine)
