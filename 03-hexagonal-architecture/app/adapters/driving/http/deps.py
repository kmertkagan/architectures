"""FastAPI dependency wiring: a driving adapter that speaks ports only.

Routers ask for a *port*, never a concrete use-case class. This module is the
only place in the HTTP adapter that knows the composition root exists.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request

from app.composition import Application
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


def get_application(request: Request) -> Application:
    return request.app.state.application


def get_uow(application: Application = Depends(get_application)) -> Iterator[UnitOfWork]:
    """One unit of work per request; closing it rolls back uncommitted work."""
    uow = application.unit_of_work()
    try:
        yield uow
    finally:
        uow.close()


# --- customers -------------------------------------------------------------


def get_create_customer_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> CreateCustomerPort:
    return application.create_customer(uow)


def get_get_customer_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> GetCustomerPort:
    return application.get_customer(uow)


def get_update_customer_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> UpdateCustomerPort:
    return application.update_customer(uow)


# --- products --------------------------------------------------------------


def get_create_product_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> CreateProductPort:
    return application.create_product(uow)


def get_list_products_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> ListProductsPort:
    return application.list_products(uow)


def get_get_product_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> GetProductPort:
    return application.get_product(uow)


def get_update_product_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> UpdateProductPort:
    return application.update_product(uow)


def get_set_stock_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> SetStockPort:
    return application.set_stock(uow)


# --- carts -----------------------------------------------------------------


def get_get_cart_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> GetCartPort:
    return application.get_cart(uow)


def get_add_cart_item_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> AddCartItemPort:
    return application.add_cart_item(uow)


def get_update_cart_item_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> UpdateCartItemPort:
    return application.update_cart_item(uow)


def get_remove_cart_item_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> RemoveCartItemPort:
    return application.remove_cart_item(uow)


# --- orders ----------------------------------------------------------------


def get_checkout_order_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> CheckoutPort:
    return application.checkout(uow)


def get_get_order_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> GetOrderPort:
    return application.get_order(uow)


def get_list_orders_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> ListOrdersPort:
    return application.list_orders(uow)


def get_cancel_order_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> CancelOrderPort:
    return application.cancel_order(uow)


def get_update_order_status_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> UpdateOrderStatusPort:
    return application.update_order_status(uow)


# --- notifications ---------------------------------------------------------


def get_list_notifications_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> ListNotificationsPort:
    return application.list_notifications(uow)
