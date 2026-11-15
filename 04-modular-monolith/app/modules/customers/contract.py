"""Customers module: the public contract.

Other modules and the HTTP edge may import this file and nothing else from
``app.modules.customers``. Snapshots are frozen DTOs, so a caller cannot mutate
module state by holding on to a returned object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from app.shared.updates import UNSET, UnsetType


@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    """A read-only view of a customer, safe to cross a module boundary."""

    id: int
    name: str
    email: str
    phone: str | None
    created_at: datetime
    updated_at: datetime


@runtime_checkable
class Customers(Protocol):
    """The only way another module may use customer data."""

    def create(
        self,
        *,
        name: str,
        email: str,
        phone: str | None = None,
    ) -> CustomerSnapshot: ...

    def get(self, customer_id: int) -> CustomerSnapshot:
        """Return a customer or raise ``NotFoundError``."""
        ...

    def find(self, customer_id: int) -> CustomerSnapshot | None:
        """Return a customer or ``None`` without raising."""
        ...

    def update(
        self,
        customer_id: int,
        *,
        name: str | UnsetType = UNSET,
        email: str | UnsetType = UNSET,
        phone: str | None | UnsetType = UNSET,
    ) -> CustomerSnapshot: ...


__all__ = ["CustomerSnapshot", "Customers"]
