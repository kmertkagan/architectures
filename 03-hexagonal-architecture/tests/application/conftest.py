"""Use-case fixtures wired exclusively with in-memory fakes."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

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


@pytest.fixture()
def customer_uc(fake_uow, clock):
    return SimpleNamespace(
        create=CreateCustomerUseCase(fake_uow, clock),
        get=GetCustomerUseCase(fake_uow, clock),
        update=UpdateCustomerUseCase(fake_uow, clock),
    )


@pytest.fixture()
def product_uc(fake_uow, clock):
    return SimpleNamespace(
        create=CreateProductUseCase(fake_uow, clock),
        list=ListProductsUseCase(fake_uow, clock),
        get=GetProductUseCase(fake_uow, clock),
        update=UpdateProductUseCase(fake_uow, clock),
        set_stock=SetStockUseCase(fake_uow, clock),
    )


@pytest.fixture()
def cart_uc(fake_uow, clock):
    return SimpleNamespace(
        get=GetCartUseCase(fake_uow, clock),
        add=AddCartItemUseCase(fake_uow, clock),
        update=UpdateCartItemUseCase(fake_uow, clock),
        remove=RemoveCartItemUseCase(fake_uow, clock),
    )


@pytest.fixture()
def order_uc(fake_uow, clock, fake_gateway, fake_sender):
    return SimpleNamespace(
        checkout=CheckoutOrderUseCase(fake_uow, clock, fake_gateway, fake_sender),
        get=GetOrderUseCase(fake_uow, clock),
        list=ListOrdersUseCase(fake_uow, clock),
        cancel=CancelOrderUseCase(fake_uow, clock, fake_gateway, fake_sender),
        update_status=UpdateOrderStatusUseCase(fake_uow, clock),
    )


@pytest.fixture()
def notification_uc(fake_uow, clock):
    return ListNotificationsUseCase(fake_uow, clock)
