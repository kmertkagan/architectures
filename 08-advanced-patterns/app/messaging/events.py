"""Integration events: the published language between modules.

An integration event is a fact about something that already happened. It is not
a command and it is not an ORM row: it is a frozen, serializable DTO that can
cross a process boundary unchanged.

The ordering module raises ``OrderPlaced`` and ``OrderCancelled``. The
notifications module (through its consumer adapter) subscribes to them. Neither
module imports the other's contract for this flow: they share this vocabulary
instead, which is exactly what lets Phase 6 split them into separate services.

``EventCollector`` is the request-scoped outbox-in-memory. A service appends
events while it works; the transaction boundary publishes them only after the
database commit succeeds. Phase 8 replaces this with a durable outbox table.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, TypeAlias


@dataclass(frozen=True, slots=True)
class OrderLinePayload:
    """One line of an ``OrderPlaced`` event.

    The line is copied into the event on purpose. A consumer must be able to
    understand the event without calling back into the ordering database.
    """

    product_id: int
    product_name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


@dataclass(frozen=True, slots=True)
class OrderPlaced:
    """The order was confirmed and the payment succeeded."""

    event_id: str
    occurred_at: datetime
    order_id: int
    customer_id: int
    customer_name: str
    recipient: str
    amount_cents: int
    items: tuple[OrderLinePayload, ...] = ()

    @property
    def event_type(self) -> str:
        return "order.placed"


@dataclass(frozen=True, slots=True)
class OrderCancelled:
    """A confirmed order was cancelled and its stock was released."""

    event_id: str
    occurred_at: datetime
    order_id: int
    customer_id: int
    customer_name: str
    recipient: str
    amount_cents: int
    refunded: bool

    @property
    def event_type(self) -> str:
        return "order.cancelled"


IntegrationEvent: TypeAlias = OrderPlaced | OrderCancelled

EVENT_TYPES: dict[str, type[IntegrationEvent]] = {
    "order.placed": OrderPlaced,
    "order.cancelled": OrderCancelled,
}


def to_message(event: IntegrationEvent) -> dict[str, Any]:
    """Convert an event to a transport-neutral JSON-compatible dictionary."""

    if isinstance(event, OrderPlaced):
        return {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "occurred_at": event.occurred_at.isoformat(),
            "data": {
                "order_id": event.order_id,
                "customer_id": event.customer_id,
                "customer_name": event.customer_name,
                "recipient": event.recipient,
                "amount_cents": event.amount_cents,
                "items": [
                    {
                        "product_id": item.product_id,
                        "product_name": item.product_name,
                        "quantity": item.quantity,
                        "unit_price_cents": item.unit_price_cents,
                        "line_total_cents": item.line_total_cents,
                    }
                    for item in event.items
                ],
            },
        }

    return {
        "event_id": event.event_id,
        "event_type": event.event_type,
        "occurred_at": event.occurred_at.isoformat(),
        "data": {
            "order_id": event.order_id,
            "customer_id": event.customer_id,
            "customer_name": event.customer_name,
            "recipient": event.recipient,
            "amount_cents": event.amount_cents,
            "refunded": event.refunded,
        },
    }


def from_message(message: dict[str, Any]) -> IntegrationEvent:
    """Rebuild an event from the dictionary produced by ``to_message``.

    A real broker adapter would validate the envelope with a schema. The lab
    keeps the parsing explicit so a reader can see exactly which wire shape is
    assumed.
    """

    event_type = message["event_type"]
    occurred_at = datetime.fromisoformat(message["occurred_at"])
    data = message["data"]
    event_id = message["event_id"]

    if event_type == "order.placed":
        return OrderPlaced(
            event_id=event_id,
            occurred_at=occurred_at,
            order_id=data["order_id"],
            customer_id=data["customer_id"],
            customer_name=data["customer_name"],
            recipient=data["recipient"],
            amount_cents=data["amount_cents"],
            items=tuple(
                OrderLinePayload(
                    product_id=item["product_id"],
                    product_name=item["product_name"],
                    quantity=item["quantity"],
                    unit_price_cents=item["unit_price_cents"],
                    line_total_cents=item["line_total_cents"],
                )
                for item in data.get("items", [])
            ),
        )

    if event_type == "order.cancelled":
        return OrderCancelled(
            event_id=event_id,
            occurred_at=occurred_at,
            order_id=data["order_id"],
            customer_id=data["customer_id"],
            customer_name=data["customer_name"],
            recipient=data["recipient"],
            amount_cents=data["amount_cents"],
            refunded=data["refunded"],
        )

    raise ValueError(f"Unknown event type: {event_type!r}")


@dataclass(slots=True)
class EventCollector:
    """Events raised inside one request, published after the commit.

    The collector is deliberately small. It is the seam that makes "publish
    after commit" explicit: a service never talks to a broker, it only records
    a fact. The composition root owns the transaction and the publisher.
    """

    _events: list[IntegrationEvent] = field(default_factory=list)

    @property
    def pending(self) -> tuple[IntegrationEvent, ...]:
        return tuple(self._events)

    def add(self, event: IntegrationEvent) -> None:
        self._events.append(event)

    def drain(self) -> list[IntegrationEvent]:
        """Return and clear the pending events.

        Draining before publishing is the direct-publish failure mode: if the
        broker is down, the events are gone. Phase 8's outbox exists to remove
        that gap.
        """

        events = self._events
        self._events = []
        return events


__all__ = [
    "EVENT_TYPES",
    "EventCollector",
    "IntegrationEvent",
    "OrderCancelled",
    "OrderLinePayload",
    "OrderPlaced",
    "from_message",
    "to_message",
]
