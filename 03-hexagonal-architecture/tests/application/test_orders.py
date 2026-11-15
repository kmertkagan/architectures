"""Order use cases on in-memory fakes: checkout, inventory and cancellation."""

from decimal import Decimal

import pytest

from app.core.application.commands import (
    AddCartItem,
    CancelOrder,
    Checkout,
    CreateCustomer,
    CreateProduct,
    ListNotifications,
    ListOrders,
    SetStock,
    UpdateOrderStatus,
    UpdateProduct,
)
from app.core.application.exceptions import (
    ConflictError,
    NotFoundError,
    PaymentDeclinedError,
)
from app.core.domain.enums import NotificationType, OrderStatus, PaymentStatus
from app.core.domain.exceptions import BusinessRuleViolation


def _customer(customer_uc, email: str = "buyer@example.com"):
    return customer_uc.create.execute(
        CreateCustomer(name="Buyer", email=email)
    )


def _product(product_uc, *, price: str = "10.00", stock: int = 5):
    return product_uc.create.execute(
        CreateProduct(
            name="Widget",
            description=None,
            price=Decimal(price),
            stock_quantity=stock,
        )
    )


def _add(cart_uc, customer, product, quantity: int = 2) -> None:
    cart_uc.add.execute(
        AddCartItem(
            customer_id=customer.id, product_id=product.id, quantity=quantity
        )
    )


def _checkout(order_uc, customer, card: str = "4242424242424242"):
    return order_uc.checkout.execute(
        Checkout(customer_id=customer.id, card_number=card, card_holder="Buyer")
    )


def test_checkout_confirms_order_and_reserves_stock(
    customer_uc, product_uc, cart_uc, order_uc, notification_uc, fake_gateway
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc, stock=5)
    _add(cart_uc, customer, product, 2)

    order = _checkout(order_uc, customer)

    assert order.status == OrderStatus.CONFIRMED
    assert order.total.cents == 2000
    assert [
        (item.product_name, item.quantity, item.unit_price.cents)
        for item in order.items
    ] == [("Widget", 2, 1000)]
    assert order.payment is not None
    assert order.payment.status == PaymentStatus.SUCCESS
    assert (order.payment.provider_reference or "").startswith("SIM-FAKE")
    assert len(fake_gateway.charges) == 1

    assert product_uc.get.execute(product.id).stock_quantity == 3
    assert cart_uc.get.execute(customer.id).items == []

    notifications = notification_uc.execute(
        ListNotifications(customer_id=customer.id)
    )
    assert notifications.total == 1
    assert notifications.items[0].type == NotificationType.ORDER_CREATED


def test_order_snapshot_survives_later_price_changes(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc, price="10.00")
    _add(cart_uc, customer, product, 1)
    order = _checkout(order_uc, customer)

    product_uc.update.execute(
        UpdateProduct(product_id=product.id, price=Decimal("999.00"))
    )
    reloaded = order_uc.get.execute(order.id)

    assert reloaded.total.cents == 1000
    assert reloaded.items[0].unit_price.cents == 1000


def test_declined_payment_restores_stock_and_keeps_cart(
    customer_uc, product_uc, cart_uc, order_uc, notification_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc, stock=5)
    _add(cart_uc, customer, product, 2)

    with pytest.raises(PaymentDeclinedError) as exc_info:
        _checkout(order_uc, customer, card="4000000000000002")

    order = order_uc.get.execute(exc_info.value.order_id)
    assert order.status == OrderStatus.PAYMENT_FAILED
    assert order.payment is not None
    assert order.payment.status == PaymentStatus.FAILED
    assert order.payment.failure_reason == "card_declined"
    assert order.payment.provider_reference is None

    assert product_uc.get.execute(product.id).stock_quantity == 5
    assert len(cart_uc.get.execute(customer.id).items) == 1
    assert (
        notification_uc.execute(ListNotifications(customer_id=customer.id)).total
        == 0
    )


def test_empty_cart_cannot_be_checked_out(customer_uc, order_uc) -> None:
    customer = _customer(customer_uc)

    with pytest.raises(ConflictError) as exc_info:
        _checkout(order_uc, customer)

    assert (exc_info.value.details or {})["reason"] == "empty_cart"


def test_stock_is_rechecked_at_checkout(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc, stock=5)
    _add(cart_uc, customer, product, 5)

    product_uc.set_stock.execute(
        SetStock(product_id=product.id, stock_quantity=2)
    )

    with pytest.raises(ConflictError) as exc_info:
        _checkout(order_uc, customer)

    assert (exc_info.value.details or {})["reason"] == "insufficient_stock"
    assert product_uc.get.execute(product.id).stock_quantity == 2
    assert len(cart_uc.get.execute(customer.id).items) == 1
    assert order_uc.list.execute(ListOrders(customer_id=customer.id)).total == 0


def test_two_customers_cannot_oversell_the_last_item(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    first = _customer(customer_uc, email="first@example.com")
    second = _customer(customer_uc, email="second@example.com")
    product = _product(product_uc, stock=1)

    _add(cart_uc, first, product, 1)
    _add(cart_uc, second, product, 1)

    _checkout(order_uc, first)
    assert product_uc.get.execute(product.id).stock_quantity == 0

    with pytest.raises(ConflictError) as exc_info:
        _checkout(order_uc, second)

    assert (exc_info.value.details or {})["reason"] == "insufficient_stock"
    assert order_uc.list.execute(ListOrders(customer_id=second.id)).total == 0


def test_inactive_product_blocks_checkout(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc)
    _add(cart_uc, customer, product, 1)
    product_uc.update.execute(
        UpdateProduct(product_id=product.id, is_active=False)
    )

    with pytest.raises(ConflictError) as exc_info:
        _checkout(order_uc, customer)

    assert (exc_info.value.details or {})["reason"] == "product_unavailable"


def test_cancel_restores_stock_refunds_and_notifies(
    customer_uc,
    product_uc,
    cart_uc,
    order_uc,
    notification_uc,
    fake_gateway,
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc, stock=5)
    _add(cart_uc, customer, product, 2)
    order = _checkout(order_uc, customer)
    assert product_uc.get.execute(product.id).stock_quantity == 3

    cancelled = order_uc.cancel.execute(CancelOrder(order_id=order.id))

    assert cancelled.status == OrderStatus.CANCELLED
    assert cancelled.cancelled_at is not None
    assert cancelled.payment is not None
    assert cancelled.payment.status == PaymentStatus.REFUNDED
    assert product_uc.get.execute(product.id).stock_quantity == 5
    assert len(fake_gateway.refunds) == 1

    notifications = notification_uc.execute(
        ListNotifications(customer_id=customer.id)
    )
    assert notifications.total == 2
    assert {item.type for item in notifications.items} == {
        NotificationType.ORDER_CREATED,
        NotificationType.ORDER_CANCELLED,
    }


def test_cancelling_twice_is_a_conflict(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc)
    _add(cart_uc, customer, product, 1)
    order = _checkout(order_uc, customer)
    order_uc.cancel.execute(CancelOrder(order_id=order.id))

    with pytest.raises(BusinessRuleViolation) as exc_info:
        order_uc.cancel.execute(CancelOrder(order_id=order.id))

    assert (exc_info.value.details or {})["reason"] == "already_cancelled"
    assert product_uc.get.execute(product.id).stock_quantity == 5


def test_shipped_order_cannot_be_cancelled(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc)
    _add(cart_uc, customer, product, 1)
    order = _checkout(order_uc, customer)
    order_uc.update_status.execute(
        UpdateOrderStatus(order_id=order.id, status=OrderStatus.SHIPPED)
    )

    with pytest.raises(BusinessRuleViolation) as exc_info:
        order_uc.cancel.execute(CancelOrder(order_id=order.id))

    details = exc_info.value.details or {}
    assert details["reason"] == "invalid_transition"
    assert details["current_status"] == OrderStatus.SHIPPED.value


def test_failed_payment_order_cannot_be_cancelled(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc)
    _add(cart_uc, customer, product, 1)
    with pytest.raises(PaymentDeclinedError) as exc_info:
        _checkout(order_uc, customer, card="4000000000000002")

    with pytest.raises(BusinessRuleViolation) as cancel_exc:
        order_uc.cancel.execute(CancelOrder(order_id=exc_info.value.order_id))

    details = cancel_exc.value.details or {}
    assert details["current_status"] == OrderStatus.PAYMENT_FAILED.value


def test_status_follows_the_fulfilment_state_machine(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc)
    _add(cart_uc, customer, product, 1)
    order = _checkout(order_uc, customer)

    shipped = order_uc.update_status.execute(
        UpdateOrderStatus(order_id=order.id, status=OrderStatus.SHIPPED)
    )
    assert shipped.status == OrderStatus.SHIPPED

    delivered = order_uc.update_status.execute(
        UpdateOrderStatus(order_id=order.id, status=OrderStatus.DELIVERED)
    )
    assert delivered.status == OrderStatus.DELIVERED


def test_invalid_status_transition_is_rejected(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc)
    _add(cart_uc, customer, product, 1)
    order = _checkout(order_uc, customer)

    with pytest.raises(BusinessRuleViolation) as exc_info:
        order_uc.update_status.execute(
            UpdateOrderStatus(order_id=order.id, status=OrderStatus.DELIVERED)
        )

    assert (exc_info.value.details or {})["reason"] == "invalid_transition"


def test_status_endpoint_cannot_cancel(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc)
    _add(cart_uc, customer, product, 1)
    order = _checkout(order_uc, customer)

    with pytest.raises(BusinessRuleViolation):
        order_uc.update_status.execute(
            UpdateOrderStatus(order_id=order.id, status=OrderStatus.CANCELLED)
        )


def test_orders_can_be_paginated_and_filtered(
    customer_uc, product_uc, cart_uc, order_uc
) -> None:
    customer = _customer(customer_uc)
    product = _product(product_uc, stock=10)

    _add(cart_uc, customer, product, 1)
    first = _checkout(order_uc, customer)
    _add(cart_uc, customer, product, 2)
    second = _checkout(order_uc, customer)

    page = order_uc.list.execute(
        ListOrders(customer_id=customer.id, limit=10, offset=0)
    )
    assert page.total == 2
    assert [order.id for order in page.items] == [second.id, first.id]

    order_uc.cancel.execute(CancelOrder(order_id=first.id))
    cancelled = order_uc.list.execute(
        ListOrders(customer_id=customer.id, status=OrderStatus.CANCELLED)
    )
    assert cancelled.total == 1
    assert cancelled.items[0].id == first.id

    paged = order_uc.list.execute(
        ListOrders(customer_id=customer.id, limit=1, offset=1)
    )
    assert paged.total == 2
    assert [order.id for order in paged.items] == [first.id]


def test_unknown_order_or_customer_raises_not_found(
    customer_uc, order_uc
) -> None:
    customer = _customer(customer_uc)

    with pytest.raises(NotFoundError):
        order_uc.get.execute(999)
    with pytest.raises(NotFoundError):
        order_uc.list.execute(ListOrders(customer_id=customer.id + 999))
    with pytest.raises(NotFoundError):
        order_uc.cancel.execute(CancelOrder(order_id=999))
