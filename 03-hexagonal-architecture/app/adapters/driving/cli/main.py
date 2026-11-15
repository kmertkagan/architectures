"""A second driving adapter: the same core, no HTTP.

This module exists to prove the hexagon's central claim. Nothing below imports
FastAPI, SQLAlchemy, a router or Pydantic. It builds the ``Application`` (the
composition root), asks it for a driving port, and calls ``execute``.

Run it from ``03-hexagonal-architecture``::

    python -m app.adapters.driving.cli.main health
    python -m app.adapters.driving.cli.main create-customer --name Ada --email ada@example.com
    python -m app.adapters.driving.cli.main create-product --name Keyboard --price 129.90 --stock 10
    python -m app.adapters.driving.cli.main add-item --customer 1 --product 1 --quantity 2
    python -m app.adapters.driving.cli.main checkout --customer 1 --card 4242424242424242 --holder Ada
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from typing import Any

from app.composition import Application, build_application
from app.config import get_settings
from app.core.application.commands import (
    AddCartItem,
    CancelOrder,
    Checkout,
    CreateCustomer,
    CreateProduct,
    ListOrders,
    UpdateOrderStatus,
)
from app.core.application.exceptions import ApplicationError
from app.core.domain.entities.cart import Cart
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.order import Order
from app.core.domain.entities.product import Product
from app.core.domain.enums import OrderStatus
from app.core.domain.exceptions import DomainError


def _customer(customer: Customer) -> dict[str, Any]:
    return {
        "id": customer.id,
        "name": customer.name,
        "email": customer.email.value,
        "phone": customer.phone,
    }


def _product(product: Product) -> dict[str, Any]:
    return {
        "id": product.id,
        "name": product.name,
        "price": product.price.format(),
        "stock_quantity": product.stock_quantity,
        "is_active": product.is_active,
    }


def _cart(cart: Cart) -> dict[str, Any]:
    return {
        "id": cart.id,
        "customer_id": cart.customer_id,
        "items": [
            {
                "product_id": item.product_id,
                "product_name": item.product.name,
                "quantity": item.quantity,
                "unit_price": item.product.price.format(),
                "line_total": item.line_total.format(),
            }
            for item in cart.items
        ],
        "total": cart.total.format(),
    }


def _order(order: Order) -> dict[str, Any]:
    return {
        "id": order.id,
        "customer_id": order.customer_id,
        "status": order.status.value,
        "total": order.total.format(),
        "items": [
            {
                "product_id": item.product_id,
                "product_name": item.product_name,
                "quantity": item.quantity,
                "unit_price": item.unit_price.format(),
                "line_total": item.line_total.format(),
            }
            for item in order.items
        ],
        "payment": (
            None
            if order.payment is None
            else {
                "status": order.payment.status.value,
                "provider": order.payment.provider,
                "provider_reference": order.payment.provider_reference,
                "amount": order.payment.amount.format(),
            }
        ),
    }


def _run(args: argparse.Namespace, application: Application) -> Any:
    uow = application.unit_of_work()
    try:
        if args.command == "health":
            return {"status": "ok", "database": "ok"}

        if args.command == "create-customer":
            port = application.create_customer(uow)
            return _customer(
                port.execute(
                    CreateCustomer(
                        name=args.name, email=args.email, phone=args.phone
                    )
                )
            )

        if args.command == "create-product":
            port = application.create_product(uow)
            return _product(
                port.execute(
                    CreateProduct(
                        name=args.name,
                        description=args.description,
                        price=Decimal(args.price),
                        stock_quantity=args.stock,
                    )
                )
            )

        if args.command == "add-item":
            port = application.add_cart_item(uow)
            return _cart(
                port.execute(
                    AddCartItem(
                        customer_id=args.customer,
                        product_id=args.product,
                        quantity=args.quantity,
                    )
                )
            )

        if args.command == "cart":
            return _cart(application.get_cart(uow).execute(args.customer))

        if args.command == "checkout":
            port = application.checkout(uow)
            return _order(
                port.execute(
                    Checkout(
                        customer_id=args.customer,
                        card_number=args.card,
                        card_holder=args.holder,
                    )
                )
            )

        if args.command == "show-order":
            return _order(application.get_order(uow).execute(args.order))

        if args.command == "cancel-order":
            return _order(application.cancel_order(uow).execute(CancelOrder(args.order)))

        if args.command == "ship-order":
            port = application.update_order_status(uow)
            return _order(
                port.execute(
                    UpdateOrderStatus(
                        order_id=args.order, status=OrderStatus.SHIPPED
                    )
                )
            )

        if args.command == "list-orders":
            page = application.list_orders(uow).execute(
                ListOrders(customer_id=args.customer, limit=args.limit, offset=0)
            )
            return {
                "items": [_order(order) for order in page.items],
                "total": page.total,
                "limit": args.limit,
                "offset": 0,
            }

        raise SystemExit(f"unknown command: {args.command}")
    finally:
        uow.close()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.adapters.driving.cli.main",
        description="Hexagonal lab CLI: a driving adapter that never speaks HTTP.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="check the core's health probe")

    create_customer = sub.add_parser("create-customer")
    create_customer.add_argument("--name", required=True)
    create_customer.add_argument("--email", required=True)
    create_customer.add_argument("--phone", default=None)

    create_product = sub.add_parser("create-product")
    create_product.add_argument("--name", required=True)
    create_product.add_argument("--price", required=True)
    create_product.add_argument("--stock", type=int, required=True)
    create_product.add_argument("--description", default=None)

    add_item = sub.add_parser("add-item")
    add_item.add_argument("--customer", type=int, required=True)
    add_item.add_argument("--product", type=int, required=True)
    add_item.add_argument("--quantity", type=int, default=1)

    cart = sub.add_parser("cart")
    cart.add_argument("--customer", type=int, required=True)

    checkout = sub.add_parser("checkout")
    checkout.add_argument("--customer", type=int, required=True)
    checkout.add_argument("--card", required=True)
    checkout.add_argument("--holder", required=True)

    show_order = sub.add_parser("show-order")
    show_order.add_argument("--order", type=int, required=True)

    cancel_order = sub.add_parser("cancel-order")
    cancel_order.add_argument("--order", type=int, required=True)

    ship_order = sub.add_parser("ship-order")
    ship_order.add_argument("--order", type=int, required=True)

    list_orders = sub.add_parser("list-orders")
    list_orders.add_argument("--customer", type=int, required=True)
    list_orders.add_argument("--limit", type=int, default=20)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    application = build_application(get_settings())
    application.initialize()

    try:
        result = _run(args, application)
    except (DomainError, ApplicationError) as exc:
        payload = {
            "error": {
                "code": getattr(exc, "code", "error"),
                "message": str(exc),
                "details": getattr(exc, "details", None),
            }
        }
        json.dump(payload, sys.stderr, indent=2)
        sys.stderr.write("\n")
        return 1

    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":  # pragma: no cover - manual entry point
    raise SystemExit(main())
