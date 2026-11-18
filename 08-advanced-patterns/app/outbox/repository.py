"""Repository for outbox rows.

No method commits. ``add`` only flushes, so an outbox row becomes durable exactly
when the caller commits the surrounding business transaction. Keeping the commit
at the edge is what makes the outbox transactional rather than a second write.
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.messaging.events import IntegrationEvent, to_message
from app.outbox.models import OutboxMessageModel

PENDING = "PENDING"
PUBLISHED = "PUBLISHED"
MAX_ERROR_LENGTH = 500


class OutboxRepository:
    """Data access for rows owned by the outbox."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, event: IntegrationEvent, now: datetime) -> OutboxMessageModel:
        """Stage an event for delivery in the caller's transaction.

        Duplicate detection is delegated to the unique constraint: a second row
        with the same ``event_id`` surfaces as ``IntegrityError`` on flush, so
        callers cannot accidentally "fix" it by writing another copy. The flush
        is intentional -- it makes constraint failures visible here instead of
        at an unrelated commit later in the request.
        """

        row = OutboxMessageModel(
            event_id=event.event_id,
            event_type=event.event_type,
            payload_json=json.dumps(to_message(event), sort_keys=True),
            status=PENDING,
            attempts=0,
            created_at=now,
            updated_at=now,
        )
        self.session.add(row)
        self.session.flush()
        return row

    def pending(self, limit: int) -> list[OutboxMessageModel]:
        """Return the oldest pending rows, in insertion order."""

        return list(
            self.session.scalars(
                select(OutboxMessageModel)
                .where(OutboxMessageModel.status == PENDING)
                .order_by(OutboxMessageModel.id)
                .limit(limit)
            )
        )

    def mark_published(self, message_id: int, now: datetime) -> None:
        """Record a successful publish; the row is now a durable audit record."""

        row = self._get(message_id)
        row.status = PUBLISHED
        row.published_at = now
        row.last_error = None
        row.updated_at = now

    def mark_failed(self, message_id: int, error: str, now: datetime) -> None:
        """Record a failed attempt while leaving the row eligible for retry."""

        row = self._get(message_id)
        row.status = PENDING
        row.attempts += 1
        row.last_error = error[:MAX_ERROR_LENGTH]
        row.updated_at = now

    def count_pending(self) -> int:
        """Number of rows still awaiting publication."""

        count = self.session.scalar(
            select(func.count())
            .select_from(OutboxMessageModel)
            .where(OutboxMessageModel.status == PENDING)
        )
        return int(count or 0)

    def _get(self, message_id: int) -> OutboxMessageModel:
        row = self.session.get(OutboxMessageModel, message_id)
        if row is None:
            raise ValueError(f"Unknown outbox message id: {message_id}")
        return row


__all__ = ["PENDING", "PUBLISHED", "OutboxRepository"]
