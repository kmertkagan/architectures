"""Shared ORM helpers."""

from datetime import datetime, timezone

from sqlalchemy.orm import Mapped, mapped_column

from app.models.types import UTCDateTime


def utc_now() -> datetime:
    """Timezone-aware UTC timestamp. SQLite stores it as naive UTC text."""
    return datetime.now(timezone.utc)


class TimestampMixin:
    """created_at / updated_at columns repeated on every table."""

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, onupdate=utc_now, nullable=False
    )
