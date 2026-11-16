"""Deterministic in-memory event bus.

This adapter is the default for tests and for a laptop with no RabbitMQ. It
delivers synchronously inside ``publish``: the order transaction has already
committed, but the notification is written by the consumer's *own* session.

That is still eventual consistency in the architectural sense (the order and
the notification are separate transactions), even though the test does not have
to wait or poll. The RabbitMQ adapter is the realistic asynchronous path.
"""

from __future__ import annotations

import logging

from app.messaging.broker import EventPublishError, MessageHandler
from app.messaging.events import IntegrationEvent

logger = logging.getLogger(__name__)


class InMemoryEventBus:
    """A tiny publish/subscribe bus with no serialization and no threads."""

    def __init__(self) -> None:
        self.published: list[IntegrationEvent] = []
        self._handlers: dict[type[IntegrationEvent], list[MessageHandler]] = {}
        self.closed = False

    def subscribe(
        self,
        event_type: type[IntegrationEvent],
        handler: MessageHandler,
    ) -> None:
        self._handlers.setdefault(event_type, []).append(handler)

    def publish(self, event: IntegrationEvent) -> None:
        if self.closed:
            raise EventPublishError("The in-memory event bus is closed")

        self.published.append(event)
        for handler in list(self._handlers.get(type(event), ())):
            handler(event)

    def close(self) -> None:
        self.closed = True

    def reset(self) -> None:
        """Test helper: forget published events but keep subscriptions."""
        self.published.clear()


__all__ = ["InMemoryEventBus"]
