"""Outbox relay: publish committed rows, one independent transaction per row.

The relay is the second half of the transactional-outbox pattern. Business code
never talks to a broker; it commits an outbox row instead. This worker reads that
row and publishes it. Each row gets its own commit so a single poison event (bad
JSON, unknown event type, a publisher that rejects one message) cannot block the
rest of the batch.
"""

from __future__ import annotations

import json
import logging

from app.messaging.broker import EventPublisher
from app.messaging.events import from_message
from app.outbox.repository import OutboxRepository
from app.shared.clock import Clock

logger = logging.getLogger(__name__)


class OutboxRelay:
    """Drain pending outbox rows into an event publisher."""

    def __init__(
        self,
        repository: OutboxRepository,
        publisher: EventPublisher,
        clock: Clock,
    ) -> None:
        self.repository = repository
        self.publisher = publisher
        self.clock = clock

    def publish_pending(self, limit: int = 50) -> int:
        """Publish up to ``limit`` rows and return the success count.

        A publish that succeeds but whose status commit fails is retried later,
        which is why consumers must be idempotent: the outbox gives at-least-once
        delivery, never exactly-once. Every failure is committed as an attempt
        record and skipped, so one broken message never stalls the batch.
        """

        published = 0
        # Snapshot the batch: a rollback on one row expires the ORM instances, so
        # later iterations must not depend on re-reading them.
        batch = [
            (message.id, message.payload_json)
            for message in self.repository.pending(limit)
        ]
        for message_id, payload in batch:
            try:
                event = from_message(json.loads(payload))
                self.publisher.publish(event)
                self.repository.mark_published(message_id, self.clock.now())
                self.repository.session.commit()
            except Exception as exc:
                logger.warning("Outbox message %s failed: %s", message_id, exc)
                self._record_failure(message_id, exc)
                continue

            published += 1

        return published

    def _record_failure(self, message_id: int, error: Exception) -> None:
        """Commit the attempt record, never letting a bad row abort the batch."""

        try:
            self.repository.session.rollback()
            reason = str(error) or type(error).__name__
            self.repository.mark_failed(message_id, reason, self.clock.now())
            self.repository.session.commit()
        except Exception:  # pragma: no cover - defensive, storage is broken
            self.repository.session.rollback()
            logger.exception(
                "Could not record failure for outbox message %s", message_id
            )


__all__ = ["OutboxRelay"]
