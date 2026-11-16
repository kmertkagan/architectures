"""Catalog module: the public contract.

Ordering needs product facts and atomic stock operations. It gets both through
this contract and never touches catalog tables.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

from app.shared.pagination import PageResult
from app.shared.updates import UNSET, UnsetType


@dataclass(frozen=True, slots=True)
class ProductSnapshot:
    """A read-only view of a product."""

    id: int
    name: str
    description: str | None
    price_cents: int
    stock_quantity: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


@runtime_checkable
class Catalog(Protocol):
    """The only way another module may read or reserve catalog data."""

    def create_product(
        self,
        *,
        name: str,
        description: str | None,
        price: Decimal,
        stock_quantity: int,
    ) -> ProductSnapshot: ...

    def get_product(self, product_id: int) -> ProductSnapshot:
        """Return a product or raise ``NotFoundError``."""
        ...

    def find_product(self, product_id: int) -> ProductSnapshot | None:
        """Return a product or ``None`` without raising."""
        ...

    def list_products(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> PageResult[ProductSnapshot]: ...

    def update_product(
        self,
        product_id: int,
        *,
        name: str | UnsetType = UNSET,
        description: str | None | UnsetType = UNSET,
        price: Decimal | UnsetType = UNSET,
        is_active: bool | UnsetType = UNSET,
    ) -> ProductSnapshot: ...

    def set_stock(self, product_id: int, stock_quantity: int) -> ProductSnapshot: ...

    def reserve_stock(self, product_id: int, quantity: int) -> bool:
        """Atomically decrement stock; False means somebody else won the race."""
        ...

    def release_stock(self, product_id: int, quantity: int) -> None: ...


__all__ = ["Catalog", "ProductSnapshot"]
