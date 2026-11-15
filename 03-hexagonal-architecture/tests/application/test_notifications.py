"""Notification use cases on in-memory fakes."""

from decimal import Decimal

import pytest

from app.core.application.commands import (
    AddCartItem,
    Checkout,
    CreateCustomer,
    CreateProduct,
    ListNotifications,
)
from app.core.application.exceptions import NotFoundError


def test_notifications_are_listed_for_the_customer(
    customer_uc, product_uc, cart_uc, order_uc, notification_uc
) -> None:
    customer = customer_uc.create.execute(
        CreateCustomer(name="Buyer", email="buyer@example.com")
    )
    product = product_uc.create.execute(
        CreateProduct(
            name="Widget",
            description=None,
            price=Decimal("10.00"),
            stock_quantity=5,
        )
    )
    cart_uc.add.execute(
        AddCartItem(
            customer_id=customer.id, product_id=product.id, quantity=1
        )
    )
    order = order_uc.checkout.execute(
        Checkout(
            customer_id=customer.id,
            card_number="4242424242424242",
            card_holder="Buyer",
        )
    )

    result = notification_uc.execute(
        ListNotifications(customer_id=customer.id)
    )

    assert result.total == 1
    notification = result.items[0]
    assert notification.type.value == "ORDER_CREATED"
    assert notification.order_id == order.id
    assert notification.recipient.value == "buyer@example.com"
    assert str(order.id) in notification.subject
    assert notification.status.value == "SENT"


def test_unknown_customer_notifications_raise_not_found(notification_uc) -> None:
    with pytest.raises(NotFoundError):
        notification_uc.execute(ListNotifications(customer_id=999))
