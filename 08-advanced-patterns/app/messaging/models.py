"""Idempotency store for event consumers.

A broker (or an outbox relay that crashed after publishing but before marking the
row) can deliver the same event more than once. Recording ``(event_id, consumer)``
in the consumer's own transaction turns redelivery into a no-op: the notification
and the processed-event marker either both commit or neither does.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column, Session

from app.shared.database import Base, TimestampMixin


class ProcessedEventModel(TimestampMixin, Base):
    """One event already handled by one named consumer."""

    __tablename__ = "processed_events"
    __table_args__ = (
        UniqueConstraint(
            "event_id", "consumer", name="uq_processed_events_event_consumer"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    consumer: Mapped[str] = mapped_column(String(64), nullable=False)


class ProcessedEventRepository:
    """Persistence for consumer idempotency markers; commits are caller-owned."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def exists(self, event_id: str, consumer: str) -> bool:
        """True when this consumer already handled the event."""

        found = self.session.scalar(
            select(ProcessedEventModel.id)
            .where(
                ProcessedEventModel.event_id == event_id,
                ProcessedEventModel.consumer == consumer,
            )
            .limit(1)
        )
        return found is not None

    def add(self, event_id: str, consumer: str, now: datetime) -> None:
        """Stage a processed marker in the caller's transaction."""

        self.session.add(
            ProcessedEventModel(
                event_id=event_id,
                consumer=consumer,
                created_at=now,
                updated_at=now,
            )
        )


__all__ = ["ProcessedEventModel", "ProcessedEventRepository"]
