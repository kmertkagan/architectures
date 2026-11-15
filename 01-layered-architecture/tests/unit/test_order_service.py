"""Order service tests: checkout, inventory, payment, cancellation, status."""

from decimal import Decimal

import pytest

from app.models.enums import NotificationType, OrderStatus, PaymentStatus
from app.schemas.cart import CartItemAdd
from app.schemas.customer import CustomerCreate
from app.schemas.order import OrderCreate, OrderStatusUpdate
from app.schemas.payment import PaymentRequest
from app.schemas.product import ProductCreate, ProductUpdate, StockUpdate
from app.services.exceptions import ConflictError, NotFoundError, PaymentDeclinedError


def _customer(customer_service, email: str = "buyer@example.com"):
    return customer_service.create(CustomerCreate(name="Buyer", email=email))


def _product(product_service, *, price: str = "10.00", stock: int = 5):
    return product_service.create(
        ProductCreate(
            name="Widget",
            price=Decimal(price),
            stock_quantity=stock,
        )
    )


def _payment(card_number: str = "4242424242424242") -> OrderCreate:
    return OrderCreate(
        payment=PaymentRequest(card_number=card_number, card_holder="Buyer")
    )


def _add(cart_service, customer, product, quantity: int = 2) -> None:
    cart_service.add_item(
        customer.id, CartItemAdd(product_id=product.id, quantity=quantity)
    )


def test_checkout_confirms_order_and_reserves_stock(
    customer_service,
    product_service,
    cart_service,
    order_service,
    notification_service,
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, stock=5)
    _add(cart_service, customer, product, 2)

    order = order_service.create(customer.id, _payment())

    assert order.status == OrderStatus.CONFIRMED
    assert order.total_cents == 2000
    assert [
        (item.product_name, item.quantity, item.unit_price_cents)
        for item in order.items
    ] == [("Widget", 2, 1000)]
    assert order.payment is not None
    assert order.payment.status == PaymentStatus.SUCCESS
    assert (order.payment.provider_reference or "").startswith("SIM-")

    assert product_service.get(product.id).stock_quantity == 3
    assert len(cart_service.get(customer.id).items) == 0

    notifications, total = notification_service.list_for_customer(
        customer.id, limit=10, offset=0
    )
    assert total == 1
    assert notifications[0].type == NotificationType.ORDER_CREATED
    assert notifications[0].recipient == "buyer@example.com"


def test_order_snapshot_survives_later_price_changes(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, price="10.00")
    _add(cart_service, customer, product, 1)
    order = order_service.create(customer.id, _payment())

    product_service.update(product.id, ProductUpdate(price=Decimal("999.00")))
    reloaded = order_service.get(order.id)

    assert reloaded.total_cents == 1000
    assert reloaded.items[0].unit_price_cents == 1000


def test_declined_payment_restores_stock_and_keeps_cart(
    customer_service, product_service, cart_service, order_service, notification_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, stock=5)
    _add(cart_service, customer, product, 2)

    with pytest.raises(PaymentDeclinedError) as exc_info:
        order_service.create(customer.id, _payment("4000000000000002"))

    order = order_service.get(exc_info.value.order_id)
    assert order.status == OrderStatus.PAYMENT_FAILED
    assert order.payment is not None
    assert order.payment.status == PaymentStatus.FAILED
    assert order.payment.failure_reason == "card_declined"
    assert order.payment.provider_reference is None

    assert product_service.get(product.id).stock_quantity == 5
    assert len(cart_service.get(customer.id).items) == 1

    _, total = notification_service.list_for_customer(
        customer.id, limit=10, offset=0
    )
    assert total == 0


def test_empty_cart_cannot_be_checked_out(
    customer_service, order_service
) -> None:
    customer = _customer(customer_service)

    with pytest.raises(ConflictError) as exc_info:
        order_service.create(customer.id, _payment())

    assert exc_info.value.details["reason"] == "empty_cart"


def test_stock_is_rechecked_at_checkout(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, stock=5)
    _add(cart_service, customer, product, 5)

    # An admin (or another checkout) reduces stock after the cart was filled.
    product_service.set_stock(product.id, StockUpdate(stock_quantity=2))

    with pytest.raises(ConflictError) as exc_info:
        order_service.create(customer.id, _payment())

    assert exc_info.value.details["reason"] == "insufficient_stock"
    assert product_service.get(product.id).stock_quantity == 2
    assert len(cart_service.get(customer.id).items) == 1
    _, total = order_service.list_for_customer(
        customer.id, limit=10, offset=0
    )
    assert total == 0


def test_two_customers_cannot_oversell_the_last_item(
    customer_service, product_service, cart_service, order_service
) -> None:
    first = _customer(customer_service, email="first@example.com")
    second = _customer(customer_service, email="second@example.com")
    product = _product(product_service, stock=1)

    _add(cart_service, first, product, 1)
    _add(cart_service, second, product, 1)

    order_service.create(first.id, _payment())
    assert product_service.get(product.id).stock_quantity == 0

    with pytest.raises(ConflictError) as exc_info:
        order_service.create(second.id, _payment())

    assert exc_info.value.details["reason"] == "insufficient_stock"
    _, total = order_service.list_for_customer(second.id, limit=10, offset=0)
    assert total == 0


def test_inactive_product_blocks_checkout(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    _add(cart_service, customer, product, 1)
    product_service.update(product.id, ProductUpdate(is_active=False))

    with pytest.raises(ConflictError) as exc_info:
        order_service.create(customer.id, _payment())

    assert exc_info.value.details["reason"] == "product_unavailable"


def test_cancel_restores_stock_refunds_and_notifies(
    customer_service, product_service, cart_service, order_service, notification_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, stock=5)
    _add(cart_service, customer, product, 2)
    order = order_service.create(customer.id, _payment())
    assert product_service.get(product.id).stock_quantity == 3

    cancelled = order_service.cancel(order.id)

    assert cancelled.status == OrderStatus.CANCELLED
    assert cancelled.cancelled_at is not None
    assert cancelled.payment is not None
    assert cancelled.payment.status == PaymentStatus.REFUNDED
    assert product_service.get(product.id).stock_quantity == 5

    notifications, total = notification_service.list_for_customer(
        customer.id, limit=10, offset=0
    )
    assert total == 2
    assert {item.type for item in notifications} == {
        NotificationType.ORDER_CREATED,
        NotificationType.ORDER_CANCELLED,
    }


def test_cancelling_twice_is_a_conflict(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    _add(cart_service, customer, product, 1)
    order = order_service.create(customer.id, _payment())
    order_service.cancel(order.id)

    with pytest.raises(ConflictError) as exc_info:
        order_service.cancel(order.id)

    assert exc_info.value.details["reason"] == "already_cancelled"
    assert product_service.get(product.id).stock_quantity == 5


def test_shipped_order_cannot_be_cancelled(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    _add(cart_service, customer, product, 1)
    order = order_service.create(customer.id, _payment())
    order_service.update_status(
        order.id, OrderStatusUpdate(status=OrderStatus.SHIPPED)
    )

    with pytest.raises(ConflictError) as exc_info:
        order_service.cancel(order.id)

    assert exc_info.value.details["reason"] == "invalid_transition"


def test_failed_payment_order_cannot_be_cancelled(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    _add(cart_service, customer, product, 1)
    with pytest.raises(PaymentDeclinedError) as exc_info:
        order_service.create(customer.id, _payment("4000000000000002"))

    with pytest.raises(ConflictError) as cancel_exc:
        order_service.cancel(exc_info.value.order_id)

    assert cancel_exc.value.details["current_status"] == "PAYMENT_FAILED"


def test_status_follows_the_fulfilment_state_machine(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    _add(cart_service, customer, product, 1)
    order = order_service.create(customer.id, _payment())

    shipped = order_service.update_status(
        order.id, OrderStatusUpdate(status=OrderStatus.SHIPPED)
    )
    assert shipped.status == OrderStatus.SHIPPED

    delivered = order_service.update_status(
        order.id, OrderStatusUpdate(status=OrderStatus.DELIVERED)
    )
    assert delivered.status == OrderStatus.DELIVERED


def test_invalid_status_transition_is_rejected(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    _add(cart_service, customer, product, 1)
    order = order_service.create(customer.id, _payment())

    with pytest.raises(ConflictError) as exc_info:
        order_service.update_status(
            order.id, OrderStatusUpdate(status=OrderStatus.DELIVERED)
        )

    assert exc_info.value.details["allowed_statuses"] == ["SHIPPED"]


def test_status_endpoint_cannot_cancel(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service)
    _add(cart_service, customer, product, 1)
    order = order_service.create(customer.id, _payment())

    with pytest.raises(ConflictError):
        order_service.update_status(
            order.id, OrderStatusUpdate(status=OrderStatus.CANCELLED)
        )


def test_orders_can_be_paginated_and_filtered(
    customer_service, product_service, cart_service, order_service
) -> None:
    customer = _customer(customer_service)
    product = _product(product_service, stock=10)

    _add(cart_service, customer, product, 1)
    first_order = order_service.create(customer.id, _payment())
    _add(cart_service, customer, product, 2)
    second_order = order_service.create(customer.id, _payment())

    orders, total = order_service.list_for_customer(
        customer.id, limit=10, offset=0
    )
    assert total == 2
    assert [order.id for order in orders] == [second_order.id, first_order.id]

    order_service.cancel(first_order.id)
    cancelled, cancelled_total = order_service.list_for_customer(
        customer.id, limit=10, offset=0, status=OrderStatus.CANCELLED
    )
    assert cancelled_total == 1
    assert cancelled[0].id == first_order.id

    page, page_total = order_service.list_for_customer(
        customer.id, limit=1, offset=1
    )
    assert page_total == 2
    assert [order.id for order in page] == [first_order.id]


def test_unknown_order_or_customer_raises_not_found(
    customer_service, order_service
) -> None:
    customer = _customer(customer_service)

    with pytest.raises(NotFoundError):
        order_service.get(999)

    with pytest.raises(NotFoundError):
        order_service.list_for_customer(customer.id + 999, limit=10, offset=0)
