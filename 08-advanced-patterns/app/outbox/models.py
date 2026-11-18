"""Persistence model for the transactional outbox.

The row is written in the *same* database transaction as the business data it
describes. That single commit is the whole point: there is no window in which an
order exists but the fact "order placed" has vanished because the broker was down.
The relay later reads the committed row and publishes it, so delivery becomes
retryable instead of best-effort.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.database import Base, TimestampMixin, UTCDateTime


class OutboxMessageModel(TimestampMixin, Base):
    """One integration event waiting to be published.

    ``payload_json`` stores the wire envelope produced by ``to_message`` so the
    relay never depends on live domain objects. The unique ``event_id`` makes a
    retry safe: the database itself rejects a second row for the same fact.
    """

    __tablename__ = "outbox_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    attempts: Mapped[int] = mapped_column(default=0, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


__all__ = ["OutboxMessageModel"]
