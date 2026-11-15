"""The core's port conformance tests.

These tests are the honest version of the hexagon claim. A port defined with
``typing.Protocol`` is only useful if the real implementation is structurally
compatible with it. ``isinstance`` against a ``runtime_checkable`` Protocol
checks that at run time, without any inheritance in the core.
"""

from __future__ import annotations

import pytest

from app.composition import Application
from app.core.application.use_cases.carts import (
    AddCartItemUseCase,
    GetCartUseCase,
    RemoveCartItemUseCase,
    UpdateCartItemUseCase,
)
from app.core.application.use_cases.customers import (
    CreateCustomerUseCase,
    GetCustomerUseCase,
    UpdateCustomerUseCase,
)
from app.core.application.use_cases.notifications import ListNotificationsUseCase
from app.core.application.use_cases.orders import (
    CancelOrderUseCase,
    CheckoutOrderUseCase,
    GetOrderUseCase,
    ListOrdersUseCase,
    UpdateOrderStatusUseCase,
)
from app.core.application.use_cases.products import (
    CreateProductUseCase,
    GetProductUseCase,
    ListProductsUseCase,
    SetStockUseCase,
    UpdateProductUseCase,
)
from app.core.ports.driven import UnitOfWork
from app.core.ports.driving import (
    AddCartItemPort,
    CancelOrderPort,
    CheckoutPort,
    CreateCustomerPort,
    CreateProductPort,
    GetCartPort,
    GetCustomerPort,
    GetOrderPort,
    GetProductPort,
    ListNotificationsPort,
    ListOrdersPort,
    ListProductsPort,
    RemoveCartItemPort,
    SetStockPort,
    UpdateCartItemPort,
    UpdateCustomerPort,
    UpdateOrderStatusPort,
    UpdateProductPort,
)
from tests.fakes import (
    FakeClock,
    FakePaymentGateway,
    InMemoryUnitOfWork,
    RecordingNotificationSender,
)


@pytest.fixture()
def core_parts():
    clock = FakeClock()
    uow = InMemoryUnitOfWork()
    gateway = FakePaymentGateway()
    sender = RecordingNotificationSender(clock)
    return uow, clock, gateway, sender


@pytest.mark.parametrize(
    ("use_case_factory", "port"),
    [
        (lambda u, c, g, s: CreateCustomerUseCase(u, c), CreateCustomerPort),
        (lambda u, c, g, s: GetCustomerUseCase(u, c), GetCustomerPort),
        (lambda u, c, g, s: UpdateCustomerUseCase(u, c), UpdateCustomerPort),
        (lambda u, c, g, s: CreateProductUseCase(u, c), CreateProductPort),
        (lambda u, c, g, s: ListProductsUseCase(u, c), ListProductsPort),
        (lambda u, c, g, s: GetProductUseCase(u, c), GetProductPort),
        (lambda u, c, g, s: UpdateProductUseCase(u, c), UpdateProductPort),
        (lambda u, c, g, s: SetStockUseCase(u, c), SetStockPort),
        (lambda u, c, g, s: GetCartUseCase(u, c), GetCartPort),
        (lambda u, c, g, s: AddCartItemUseCase(u, c), AddCartItemPort),
        (lambda u, c, g, s: UpdateCartItemUseCase(u, c), UpdateCartItemPort),
        (lambda u, c, g, s: RemoveCartItemUseCase(u, c), RemoveCartItemPort),
        (
            lambda u, c, g, s: CheckoutOrderUseCase(u, c, g, s),
            CheckoutPort,
        ),
        (lambda u, c, g, s: GetOrderUseCase(u, c), GetOrderPort),
        (lambda u, c, g, s: ListOrdersUseCase(u, c), ListOrdersPort),
        (
            lambda u, c, g, s: CancelOrderUseCase(u, c, g, s),
            CancelOrderPort,
        ),
        (
            lambda u, c, g, s: UpdateOrderStatusUseCase(u, c),
            UpdateOrderStatusPort,
        ),
        (
            lambda u, c, g, s: ListNotificationsUseCase(u, c),
            ListNotificationsPort,
        ),
    ],
    ids=lambda value: getattr(value, "__name__", None),
)
def test_use_case_satisfies_its_driving_port(core_parts, use_case_factory, port) -> None:
    use_case = use_case_factory(*core_parts)

    assert isinstance(use_case, port), (
        f"{type(use_case).__name__} does not satisfy {port.__name__}"
    )


def test_in_memory_unit_of_work_satisfies_the_driven_port() -> None:
    assert isinstance(InMemoryUnitOfWork(), UnitOfWork)


def test_composition_exposes_only_driving_ports() -> None:
    """An adapter may call ``Application`` without importing a use case."""
    application = Application(
        _unit_of_work=InMemoryUnitOfWork,
        clock=FakeClock(),
        gateway=FakePaymentGateway(),
        notifications=RecordingNotificationSender(FakeClock()),
        health_probe=_HealthyProbe(),
        initialize=lambda: None,
    )
    uow = application.unit_of_work()

    ports = {
        "create_customer": CreateCustomerPort,
        "get_customer": GetCustomerPort,
        "update_customer": UpdateCustomerPort,
        "create_product": CreateProductPort,
        "list_products": ListProductsPort,
        "get_product": GetProductPort,
        "update_product": UpdateProductPort,
        "set_stock": SetStockPort,
        "get_cart": GetCartPort,
        "add_cart_item": AddCartItemPort,
        "update_cart_item": UpdateCartItemPort,
        "remove_cart_item": RemoveCartItemPort,
        "checkout": CheckoutPort,
        "get_order": GetOrderPort,
        "list_orders": ListOrdersPort,
        "cancel_order": CancelOrderPort,
        "update_order_status": UpdateOrderStatusPort,
        "list_notifications": ListNotificationsPort,
    }

    for method, port in ports.items():
        use_case = getattr(application, method)(uow)
        assert isinstance(use_case, port), method


class _HealthyProbe:
    def check(self) -> bool:
        return True
