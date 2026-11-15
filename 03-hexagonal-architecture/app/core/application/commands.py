"""Commands: immutable input objects for use cases.

PATCH requests need to distinguish "field was not sent" from "field was sent as
null". The UNSET sentinel models the first case without relying on a framework
model, so the application layer never imports Pydantic.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.core.domain.enums import OrderStatus


class _UnsetType:
    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"


UNSET: Final = _UnsetType()


@dataclass(frozen=True, slots=True)
class CreateCustomer:
    name: str
    email: str
    phone: str | None = None


@dataclass(frozen=True, slots=True)
class UpdateCustomer:
    customer_id: int
    name: str | _UnsetType = UNSET
    email: str | _UnsetType = UNSET
    phone: str | None | _UnsetType = UNSET


@dataclass(frozen=True, slots=True)
class CreateProduct:
    name: str
    description: str | None
    price: Decimal
    stock_quantity: int


@dataclass(frozen=True, slots=True)
class UpdateProduct:
    product_id: int
    name: str | _UnsetType = UNSET
    description: str | None | _UnsetType = UNSET
    price: Decimal | _UnsetType = UNSET
    is_active: bool | _UnsetType = UNSET


@dataclass(frozen=True, slots=True)
class SetStock:
    product_id: int
    stock_quantity: int


@dataclass(frozen=True, slots=True)
class ListProducts:
    limit: int = 20
    offset: int = 0
    search: str | None = None
    is_active: bool | None = None


@dataclass(frozen=True, slots=True)
class AddCartItem:
    customer_id: int
    product_id: int
    quantity: int = 1


@dataclass(frozen=True, slots=True)
class UpdateCartItem:
    customer_id: int
    product_id: int
    quantity: int


@dataclass(frozen=True, slots=True)
class RemoveCartItem:
    customer_id: int
    product_id: int


@dataclass(frozen=True, slots=True)
class Checkout:
    customer_id: int
    card_number: str
    card_holder: str


@dataclass(frozen=True, slots=True)
class ListOrders:
    customer_id: int
    limit: int = 20
    offset: int = 0
    status: OrderStatus | None = None


@dataclass(frozen=True, slots=True)
class UpdateOrderStatus:
    order_id: int
    status: OrderStatus


@dataclass(frozen=True, slots=True)
class CancelOrder:
    order_id: int


@dataclass(frozen=True, slots=True)
class ListNotifications:
    customer_id: int
    limit: int = 20
    offset: int = 0
