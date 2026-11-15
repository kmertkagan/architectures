"""SQLAlchemy primitives shared by every module's persistence layer.

Every module declares its own tables against this ``Base``. Sharing the base
class is a technical convenience, not a data-model coupling: a module may not
declare a foreign key to another module's table.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


class Base(DeclarativeBase):
    """Declarative base shared by every persistence model."""


def utc_now() -> datetime:
    """Timezone-aware UTC timestamp. SQLite stores it as naive UTC text."""
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator[datetime]):
    """SQLite-friendly timezone-aware datetime type.

    SQLite has no native timezone type. SQLAlchemy's DateTime drops the offset
    on write and returns naive values on read. This decorator normalizes the
    contract: always store naive UTC, always return timezone-aware UTC.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(
        self, value: datetime | None, dialect: object
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(
        self, value: datetime | None, dialect: object
    ) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, onupdate=utc_now, nullable=False
    )


def _enable_sqlite_foreign_keys(
    dbapi_connection: Any, _connection_record: Any
) -> None:
    """SQLite ignores foreign keys unless this pragma is enabled per connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def build_engine(database_url: str, **engine_kwargs: Any) -> Engine:
    """Create an engine with the SQLite settings this project needs."""
    connect_args = engine_kwargs.pop("connect_args", {})
    if database_url.startswith("sqlite"):
        # FastAPI runs sync endpoints in a thread pool, so one connection may be
        # used from a different thread than the one that created it.
        connect_args.setdefault("check_same_thread", False)

    engine = create_engine(database_url, connect_args=connect_args, **engine_kwargs)
    if database_url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine
