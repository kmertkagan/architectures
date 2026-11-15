"""FastAPI dependency wiring.

Routers depend on use cases, use cases depend on ports, and this module is the
only place that knows which concrete adapters satisfy those ports.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request

from app.application.use_cases.carts import (
    AddCartItemUseCase,
    GetCartUseCase,
    RemoveCartItemUseCase,
    UpdateCartItemUseCase,
)
from app.application.use_cases.customers import (
    CreateCustomerUseCase,
    GetCustomerUseCase,
    UpdateCustomerUseCase,
)
from app.application.use_cases.notifications import ListNotificationsUseCase
from app.application.use_cases.orders import (
    CancelOrderUseCase,
    CheckoutOrderUseCase,
    GetOrderUseCase,
    ListOrdersUseCase,
    UpdateOrderStatusUseCase,
)
from app.application.use_cases.products import (
    CreateProductUseCase,
    GetProductUseCase,
    ListProductsUseCase,
    SetStockUseCase,
    UpdateProductUseCase,
)
from app.composition import Container
from app.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork


def get_container(request: Request) -> Container:
    return request.app.state.container


def get_uow(
    container: Container = Depends(get_container),
) -> Iterator[SqlAlchemyUnitOfWork]:
    """One UnitOfWork per request; closing it rolls back uncommitted work."""
    uow = container.unit_of_work()
    try:
        yield uow
    finally:
        uow.close()


# --- customers -------------------------------------------------------------


def get_create_customer_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> CreateCustomerUseCase:
    return CreateCustomerUseCase(uow, container.clock)


def get_get_customer_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> GetCustomerUseCase:
    return GetCustomerUseCase(uow, container.clock)


def get_update_customer_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> UpdateCustomerUseCase:
    return UpdateCustomerUseCase(uow, container.clock)


# --- products --------------------------------------------------------------


def get_create_product_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> CreateProductUseCase:
    return CreateProductUseCase(uow, container.clock)


def get_list_products_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> ListProductsUseCase:
    return ListProductsUseCase(uow, container.clock)


def get_get_product_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> GetProductUseCase:
    return GetProductUseCase(uow, container.clock)


def get_update_product_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> UpdateProductUseCase:
    return UpdateProductUseCase(uow, container.clock)


def get_set_stock_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> SetStockUseCase:
    return SetStockUseCase(uow, container.clock)


# --- carts -----------------------------------------------------------------


def get_get_cart_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> GetCartUseCase:
    return GetCartUseCase(uow, container.clock)


def get_add_cart_item_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> AddCartItemUseCase:
    return AddCartItemUseCase(uow, container.clock)


def get_update_cart_item_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> UpdateCartItemUseCase:
    return UpdateCartItemUseCase(uow, container.clock)


def get_remove_cart_item_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> RemoveCartItemUseCase:
    return RemoveCartItemUseCase(uow, container.clock)


# --- orders ----------------------------------------------------------------


def get_checkout_order_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> CheckoutOrderUseCase:
    return CheckoutOrderUseCase(
        uow,
        container.clock,
        container.gateway,
        container.notification_sender,
    )


def get_get_order_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> GetOrderUseCase:
    return GetOrderUseCase(uow, container.clock)


def get_list_orders_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> ListOrdersUseCase:
    return ListOrdersUseCase(uow, container.clock)


def get_cancel_order_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> CancelOrderUseCase:
    return CancelOrderUseCase(
        uow,
        container.clock,
        container.gateway,
        container.notification_sender,
    )


def get_update_order_status_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> UpdateOrderStatusUseCase:
    return UpdateOrderStatusUseCase(uow, container.clock)


# --- notifications ---------------------------------------------------------


def get_list_notifications_use_case(
    uow: SqlAlchemyUnitOfWork = Depends(get_uow),
    container: Container = Depends(get_container),
) -> ListNotificationsUseCase:
    return ListNotificationsUseCase(uow, container.clock)
