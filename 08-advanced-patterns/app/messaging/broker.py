"""Broker ports used by the application and its adapters.

These protocols are framework-free. The ordering module never sees them: it
only appends events to an ``EventCollector``. The composition root and the
worker depend on these ports, and concrete adapters live in ``memory.py`` and
``rabbitmq.py``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

from app.messaging.events import IntegrationEvent

MessageHandler = Callable[[IntegrationEvent], None]


class EventPublishError(RuntimeError):
    """The transaction committed but the event could not be published.

    This is the dual-write problem made visible. The database state is durable;
    the notification is not. An outbox (Phase 8) closes the gap by committing
    the event with the business data in the same transaction.
    """


@runtime_checkable
class EventPublisher(Protocol):
    """Anything the composition root can hand to a request scope."""

    def publish(self, event: IntegrationEvent) -> None: ...

    def close(self) -> None: ...


@runtime_checkable
class EventSubscriber(Protocol):
    """The in-process side of a broker, used by the deterministic test adapter."""

    def subscribe(
        self,
        event_type: type[IntegrationEvent],
        handler: MessageHandler,
    ) -> None: ...


__all__ = [
    "EventPublishError",
    "EventPublisher",
    "EventSubscriber",
    "MessageHandler",
]
