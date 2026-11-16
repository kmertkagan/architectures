"""Ordering module tests: carts, checkout, cancellation and fulfilment."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.modules.ordering.contract import OrderStatus, PaymentStatus
from app.shared.errors import (
    BusinessRuleViolation,
    ConflictError,
    NotFoundError,
)


def _customer(scope, *, email: str = "ada@example.com"):
    return scope.customers.create(name="Ada Lovelace", email=email)


def _product(scope, *, stock: int = 10, price: str = "129.90", active: bool = True):
    product = scope.catalog.create_product(
        name="Mechanical Keyboard",
        description=None,
        price=Decimal(price),
        stock_quantity=stock,
    )
    if not active:
        product = scope.catalog.update_product(product.id, is_active=False)
    return product


# --- cart ------------------------------------------------------------------


def test_get_cart_is_created_lazily(scope) -> None:
    customer = _customer(scope)

    cart = scope.ordering.get_cart(customer.id)

    assert cart.id is not None
    assert cart.customer_id == customer.id
    assert cart.items == []
    assert cart.total_cents == 0


def test_get_cart_requires_an_existing_customer(scope) -> None:
    with pytest.raises(NotFoundError):
        scope.ordering.get_cart(999)


def test_add_item_enriches_product_facts(scope) -> None:
    customer = _customer(scope)
    product = _product(scope)

    cart = scope.ordering.add_cart_item(customer.id, product.id, 2)

    assert len(cart.items) == 1
    assert cart.items[0].product_name == "Mechanical Keyboard"
    assert cart.items[0].unit_price_cents == 12990
    assert cart.items[0].line_total_cents == 25980
    assert cart.total_cents == 25980


def test_add_item_aggregates_duplicates(scope) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=10)

    scope.ordering.add_cart_item(customer.id, product.id, 2)
    cart = scope.ordering.add_cart_item(customer.id, product.id, 3)

    assert len(cart.items) == 1
    assert cart.items[0].quantity == 5


def test_add_item_rejects_missing_product(scope) -> None:
    customer = _customer(scope)
    with pytest.raises(NotFoundError):
        scope.ordering.add_cart_item(customer.id, 999, 1)


def test_add_item_rejects_more_than_stock(scope) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=2)

    with pytest.raises(BusinessRuleViolation) as error:
        scope.ordering.add_cart_item(customer.id, product.id, 3)
    assert error.value.details["reason"] == "insufficient_stock"


def test_add_item_rejects_inactive_product(scope) -> None:
    customer = _customer(scope)
    product = _product(scope, active=False)

    with pytest.raises(BusinessRuleViolation) as error:
        scope.ordering.add_cart_item(customer.id, product.id, 1)
    assert error.value.details["reason"] == "product_unavailable"


def test_update_and_remove_cart_item(scope) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=10)
    scope.ordering.add_cart_item(customer.id, product.id, 2)

    updated = scope.ordering.update_cart_item(customer.id, product.id, 4)
    assert updated.items[0].quantity == 4

    cleared = scope.ordering.remove_cart_item(customer.id, product.id)
    assert cleared.items == []


def test_update_rejects_missing_item_or_cart(scope) -> None:
    customer = _customer(scope)
    product = _product(scope)

    with pytest.raises(NotFoundError):
        scope.ordering.update_cart_item(customer.id, product.id, 1)

    scope.ordering.add_cart_item(customer.id, product.id, 1)
    with pytest.raises(NotFoundError):
        scope.ordering.update_cart_item(customer.id, 999, 1)


def test_update_validates_stock(scope) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=2)
    scope.ordering.add_cart_item(customer.id, product.id, 1)

    with pytest.raises(BusinessRuleViolation):
        scope.ordering.update_cart_item(customer.id, product.id, 3)


# --- checkout --------------------------------------------------------------


def test_checkout_confirms_order_and_clears_cart(scope, fake_gateway) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=10)
    scope.ordering.add_cart_item(customer.id, product.id, 2)

    result = scope.ordering.checkout(
        customer.id,
        card_number="4242424242424242",
        card_holder="Ada Lovelace",
    )

    assert result.declined is False
    assert result.order.status == OrderStatus.CONFIRMED
    assert result.order.total_cents == 25980
    assert result.order.payment is not None
    assert result.order.payment.status == PaymentStatus.SUCCESS
    assert result.order.payment.provider_reference == "SIM-FAKE-0001"

    assert scope.catalog.get_product(product.id).stock_quantity == 8
    assert scope.ordering.get_cart(customer.id).items == []
    assert len(fake_gateway.charges) == 1

    # The notification is no longer written by the order transaction. The
    # request scope commits the order first, then publishes ``OrderPlaced``.
    scope.commit()

    notifications = scope.notifications.list_for_customer(
        customer.id, limit=10, offset=0
    )
    assert notifications.total == 1
    assert notifications.items[0].type.value == "ORDER_CREATED"


def test_declined_checkout_returns_a_value(scope, fake_gateway) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=10)
    scope.ordering.add_cart_item(customer.id, product.id, 2)

    result = scope.ordering.checkout(
        customer.id,
        card_number="4000000000000002",
        card_holder="Ada Lovelace",
    )

    assert result.declined is True
    assert result.reason == "card_declined"
    assert result.order.status == OrderStatus.PAYMENT_FAILED
    assert result.order.payment is not None
    assert result.order.payment.status == PaymentStatus.FAILED
    assert result.order.payment.failure_reason == "card_declined"

    # The failure record stays, stock is returned and the cart is kept.
    assert scope.ordering.get_order(result.order.id).status == OrderStatus.PAYMENT_FAILED
    assert scope.catalog.get_product(product.id).stock_quantity == 10
    assert len(scope.ordering.get_cart(customer.id).items) == 1
    assert (
        scope.notifications.list_for_customer(customer.id, limit=10, offset=0).total
        == 0
    )
    assert len(fake_gateway.charges) == 1


def test_empty_cart_cannot_checkout(scope) -> None:
    customer = _customer(scope)
    with pytest.raises(ConflictError) as error:
        scope.ordering.checkout(
            customer.id,
            card_number="4242424242424242",
            card_holder="Ada",
        )
    assert error.value.details["reason"] == "empty_cart"


def test_checkout_detects_insufficient_stock(scope) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=2)
    scope.ordering.add_cart_item(customer.id, product.id, 2)

    # Another shopper wins the race between cart filling and checkout.
    assert scope.catalog.reserve_stock(product.id, 2) is True

    with pytest.raises(ConflictError) as error:
        scope.ordering.checkout(
            customer.id,
            card_number="4242424242424242",
            card_holder="Ada",
        )
    assert error.value.details["reason"] == "insufficient_stock"


def test_checkout_rejects_unavailable_product(scope) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=5)
    scope.ordering.add_cart_item(customer.id, product.id, 1)
    scope.catalog.update_product(product.id, is_active=False)

    with pytest.raises(ConflictError) as error:
        scope.ordering.checkout(
            customer.id,
            card_number="4242424242424242",
            card_holder="Ada",
        )
    assert error.value.details["reason"] == "product_unavailable"


# --- cancellation and fulfilment ------------------------------------------


def test_cancel_restores_stock_refunds_and_notifies(scope, fake_gateway) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=10)
    scope.ordering.add_cart_item(customer.id, product.id, 2)
    order = scope.ordering.checkout(
        customer.id,
        card_number="4242424242424242",
        card_holder="Ada",
    ).order

    cancelled = scope.ordering.cancel_order(order.id)

    assert cancelled.status == OrderStatus.CANCELLED
    assert cancelled.cancelled_at is not None
    assert cancelled.payment is not None
    assert cancelled.payment.status == PaymentStatus.REFUNDED
    assert scope.catalog.get_product(product.id).stock_quantity == 10
    assert len(fake_gateway.refunds) == 1

    # Checkout and cancellation recorded two events in this scope. The commit
    # publishes them together; the consumer writes each in its own transaction.
    scope.commit()

    notifications = scope.notifications.list_for_customer(
        customer.id, limit=10, offset=0
    )
    assert notifications.total == 2
    assert {item.type.value for item in notifications.items} == {
        "ORDER_CREATED",
        "ORDER_CANCELLED",
    }


def test_double_cancel_is_a_conflict(scope) -> None:
    customer = _customer(scope)
    product = _product(scope)
    scope.ordering.add_cart_item(customer.id, product.id, 1)
    order = scope.ordering.checkout(
        customer.id,
        card_number="4242424242424242",
        card_holder="Ada",
    ).order
    scope.ordering.cancel_order(order.id)

    with pytest.raises(BusinessRuleViolation) as error:
        scope.ordering.cancel_order(order.id)
    assert error.value.details["reason"] == "already_cancelled"


def test_status_transitions(scope) -> None:
    customer = _customer(scope)
    product = _product(scope)
    scope.ordering.add_cart_item(customer.id, product.id, 1)
    order = scope.ordering.checkout(
        customer.id,
        card_number="4242424242424242",
        card_holder="Ada",
    ).order

    shipped = scope.ordering.update_order_status(order.id, OrderStatus.SHIPPED)
    delivered = scope.ordering.update_order_status(
        order.id, OrderStatus.DELIVERED
    )
    assert shipped.status == OrderStatus.SHIPPED
    assert delivered.status == OrderStatus.DELIVERED

    with pytest.raises(BusinessRuleViolation):
        scope.ordering.update_order_status(order.id, OrderStatus.SHIPPED)


def test_list_orders_and_filter(scope) -> None:
    customer = _customer(scope)
    product = _product(scope, stock=10)

    first = None
    for quantity in (1, 2):
        scope.ordering.add_cart_item(customer.id, product.id, quantity)
        order = scope.ordering.checkout(
            customer.id,
            card_number="4242424242424242",
            card_holder="Ada",
        ).order
        first = first or order

    page = scope.ordering.list_orders(customer.id, limit=10, offset=0)
    assert page.total == 2
    assert [item.id for item in page.items][0] != first.id

    scope.ordering.cancel_order(first.id)
    cancelled = scope.ordering.list_orders(
        customer.id, limit=10, offset=0, status=OrderStatus.CANCELLED
    )
    assert cancelled.total == 1
    assert cancelled.items[0].id == first.id


def test_missing_order_or_customer(scope) -> None:
    with pytest.raises(NotFoundError):
        scope.ordering.get_order(999)
    with pytest.raises(NotFoundError):
        scope.ordering.list_orders(999, limit=10, offset=0)
    with pytest.raises(NotFoundError):
        scope.ordering.cancel_order(999)
    with pytest.raises(NotFoundError):
        scope.ordering.update_order_status(999, OrderStatus.SHIPPED)


def test_service_satisfies_its_contract(scope) -> None:
    from app.modules.ordering.contract import Ordering

    assert isinstance(scope.ordering, Ordering)
