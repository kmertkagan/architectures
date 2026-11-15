"""Driving (input) ports: what the outside world may ask the core to do.

A driving adapter (HTTP, CLI, a worker, a test) depends on these Protocols, not
on concrete use-case classes. The core implements them structurally: the use
cases already have the right ``execute`` signatures, so no inheritance is
required. ``tests/core/test_ports.py`` proves the substitution actually holds.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.core.application.commands import (
    AddCartItem,
    CancelOrder,
    Checkout,
    CreateCustomer,
    CreateProduct,
    ListNotifications,
    ListOrders,
    ListProducts,
    RemoveCartItem,
    SetStock,
    UpdateCartItem,
    UpdateCustomer,
    UpdateOrderStatus,
    UpdateProduct,
)
from app.core.application.common import PageResult
from app.core.domain.entities.cart import Cart
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.notification import Notification
from app.core.domain.entities.order import Order
from app.core.domain.entities.product import Product


@runtime_checkable
class CreateCustomerPort(Protocol):
    def execute(self, command: CreateCustomer) -> Customer: ...


@runtime_checkable
class GetCustomerPort(Protocol):
    def execute(self, customer_id: int) -> Customer: ...


@runtime_checkable
class UpdateCustomerPort(Protocol):
    def execute(self, command: UpdateCustomer) -> Customer: ...


@runtime_checkable
class CreateProductPort(Protocol):
    def execute(self, command: CreateProduct) -> Product: ...


@runtime_checkable
class ListProductsPort(Protocol):
    def execute(self, command: ListProducts) -> PageResult[Product]: ...


@runtime_checkable
class GetProductPort(Protocol):
    def execute(self, product_id: int) -> Product: ...


@runtime_checkable
class UpdateProductPort(Protocol):
    def execute(self, command: UpdateProduct) -> Product: ...


@runtime_checkable
class SetStockPort(Protocol):
    def execute(self, command: SetStock) -> Product: ...


@runtime_checkable
class GetCartPort(Protocol):
    def execute(self, customer_id: int) -> Cart: ...


@runtime_checkable
class AddCartItemPort(Protocol):
    def execute(self, command: AddCartItem) -> Cart: ...


@runtime_checkable
class UpdateCartItemPort(Protocol):
    def execute(self, command: UpdateCartItem) -> Cart: ...


@runtime_checkable
class RemoveCartItemPort(Protocol):
    def execute(self, command: RemoveCartItem) -> Cart: ...


@runtime_checkable
class CheckoutPort(Protocol):
    def execute(self, command: Checkout) -> Order: ...


@runtime_checkable
class GetOrderPort(Protocol):
    def execute(self, order_id: int) -> Order: ...


@runtime_checkable
class ListOrdersPort(Protocol):
    def execute(self, command: ListOrders) -> PageResult[Order]: ...


@runtime_checkable
class CancelOrderPort(Protocol):
    def execute(self, command: CancelOrder) -> Order: ...


@runtime_checkable
class UpdateOrderStatusPort(Protocol):
    def execute(self, command: UpdateOrderStatus) -> Order: ...


@runtime_checkable
class ListNotificationsPort(Protocol):
    def execute(self, command: ListNotifications) -> PageResult[Notification]: ...
