"""Notifications module: the public contract.

The module deliberately accepts a small, self-contained message request instead
of importing the customers or ordering contracts. That keeps the dependency
graph acyclic and lets the module run as an independent consumer: it receives
integration events, not live calls into another module's aggregate.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol, runtime_checkable

from app.shared.pagination import PageResult


class NotificationType(str, Enum):
    ORDER_CREATED = "ORDER_CREATED"
    ORDER_CANCELLED = "ORDER_CANCELLED"


class NotificationStatus(str, Enum):
    SENT = "SENT"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class OrderEmail:
    """Everything the notifications module needs to compose one message."""

    kind: NotificationType
    customer_id: int
    customer_name: str
    recipient: str
    order_id: int
    amount_cents: int


@dataclass(frozen=True, slots=True)
class NotificationSnapshot:
    id: int
    customer_id: int
    order_id: int | None
    type: NotificationType
    channel: str
    recipient: str
    subject: str
    body: str
    status: NotificationStatus
    created_at: datetime


@runtime_checkable
class Notifications(Protocol):
    """The only way another module may send or read notifications."""

    def send_order_created(self, email: OrderEmail) -> None: ...

    def send_order_cancelled(self, email: OrderEmail) -> None: ...

    def list_for_customer(
        self, customer_id: int, *, limit: int, offset: int
    ) -> PageResult[NotificationSnapshot]: ...


__all__ = [
    "NotificationSnapshot",
    "NotificationStatus",
    "NotificationType",
    "Notifications",
    "OrderEmail",
]
