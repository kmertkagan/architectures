"""Projection events emitted by command handlers.

A command never writes the read database itself. It records *what changed* and
lets the projector translate that into denormalized read rows after the write
transaction commits. This mirrors an in-process outbox without pretending to
be durable yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Aggregate(str, Enum):
    CUSTOMER = "customer"
    PRODUCT = "product"
    CART = "cart"
    ORDER = "order"
    NOTIFICATION = "notification"


@dataclass(frozen=True, slots=True)
class ProjectionEvent:
    """One aggregate changed; ``key`` identifies it in its write table.

    Customers, products, orders and notifications use their primary key.
    Carts are keyed by ``customer_id`` because a customer has at most one cart.
    """

    aggregate: Aggregate
    key: int


__all__ = ["Aggregate", "ProjectionEvent"]
