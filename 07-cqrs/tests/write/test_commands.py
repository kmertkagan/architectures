"""Command-handler tests: the write side owns state and emits projection events."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.contracts import NotificationType, OrderStatus, PaymentStatus
from app.read.models import ReadCartViewModel, ReadCustomerModel
from app.shared.errors import BusinessRuleViolation, ConflictError, NotFoundError
from app.shared.updates import UNSET
from app.write.events import Aggregate, ProjectionEvent
from app.write.models import (
    NotificationModel,
    OrderModel,
    PaymentModel,
    ProductModel,
)
from tests.fakes import RecordingProjector


def _commit(scope) -> None:
    scope.commit_and_project()


def _customer(scope, *, email: str = "ada@example.com", name: str = "Ada Lovelace"):
    view = scope.commands.create_customer(name=name, email=email)
    _commit(scope)
    return view


def _product(scope, *, price: str = "10.00", stock: int = 10):
    view = scope.commands.create_product(
        name="Keyboard",
        description=None,
        price=Decimal(price),
        stock_quantity=stock,
    )
    _commit(scope)
    return view


def _filled_cart(scope, *, quantity: int = 2, stock: int = 10):
    customer = _customer(scope)
    product = _product(scope, stock=stock)
    scope.commands.add_cart_item(customer.id, product.id, quantity)
    _commit(scope)
    return customer, product


def test_create_customer_records_two_events(make_application):
    recorder = RecordingProjector()
    application = make_application(projector=recorder)
    scope = application.commands()
    try:
        view = scope.commands.create_customer(
            name="Ada Lovelace", email="ada@example.com"
        )
        scope.commit_and_project()
    finally:
        scope.close()

    assert [(event.aggregate, event.key) for event in recorder.batches[0]] == [
        (Aggregate.CUSTOMER, view.id),
        (Aggregate.CART, view.id),
    ]


def test_create_customer_projects_an_empty_cart(command_scope, read_db):
    view = command_scope.commands.create_customer(
        name="Ada Lovelace", email="ada@example.com"
    )
    _commit(command_scope)

    cart = read_db.get(ReadCartViewModel, view.id)
    assert cart is not None
    assert json.loads(cart.items_json) == []
    assert cart.total_cents == 0


def test_duplicate_email_is_a_conflict(command_scope):
    _customer(command_scope)

    with pytest.raises(ConflictError) as error:
        _customer(command_scope, email="ADA@example.com")

    assert error.value.details["reason"] == "email_already_exists"


def test_update_customer_respects_unset_fields(command_scope, read_db):
    customer = _customer(command_scope, name="Ada Lovelace")

    updated = command_scope.commands.update_customer(
        customer.id, name="Ada Byron", email=UNSET, phone="555-0100"
    )
    _commit(command_scope)

    assert updated.name == "Ada Byron"
    assert updated.email == "ada@example.com"
    assert updated.phone == "555-0100"
    assert read_db.get(ReadCustomerModel, customer.id).name == "Ada Byron"


def test_update_missing_customer_raises_not_found(command_scope):
    with pytest.raises(NotFoundError):
        command_scope.commands.update_customer(999, name="Nobody")


def test_product_mutations_record_events(command_scope):
    product = command_scope.commands.create_product(
        name="Mouse",
        description="Wireless",
        price=Decimal("19.99"),
        stock_quantity=4,
    )
    _commit(command_scope)

    changed = command_scope.commands.update_product(product.id, price=Decimal("21.50"))
    _commit(command_scope)
    restocked = command_scope.commands.set_product_stock(product.id, 8)
    _commit(command_scope)

    assert product.price_cents == 1999
    assert changed.price_cents == 2150
    assert restocked.stock_quantity == 8


def test_cart_mutations_record_events_and_enforce_stock(command_scope):
    customer = _customer(command_scope)
    product = _product(command_scope, stock=2)

    command_scope.commands.add_cart_item(customer.id, product.id, 1)
    assert [e.aggregate for e in command_scope.commands.take_events()] == [Aggregate.CART]
    _commit(command_scope)

    with pytest.raises(BusinessRuleViolation) as error:
        command_scope.commands.add_cart_item(customer.id, product.id, 2)
    assert error.value.details["reason"] == "insufficient_stock"

    updated = command_scope.commands.update_cart_item(customer.id, product.id, 2)
    _commit(command_scope)
    assert updated.items[0].quantity == 2

    emptied = command_scope.commands.remove_cart_item(customer.id, product.id)
    _commit(command_scope)
    assert emptied.items == []


def test_cart_missing_item_and_missing_customer(command_scope):
    customer = _customer(command_scope)
    product = _product(command_scope)

    with pytest.raises(NotFoundError):
        command_scope.commands.remove_cart_item(customer.id, product.id)
    with pytest.raises(NotFoundError):
        command_scope.commands.add_cart_item(999, product.id, 1)


def test_checkout_commits_order_payment_stock_and_notification(
    command_scope, write_db, fake_gateway
):
    customer, product = _filled_cart(command_scope)

    result = command_scope.commands.checkout(
        customer.id, card_number="4242424242424242", card_holder="Ada Lovelace"
    )
    events = command_scope.commands.take_events()
    _commit(command_scope)

    assert result.declined is False
    assert result.order.status is OrderStatus.CONFIRMED
    assert result.order.payment.status is PaymentStatus.SUCCESS
    assert result.order.total_cents == 2000
    assert {e.aggregate for e in events} == {
        Aggregate.ORDER,
        Aggregate.PRODUCT,
        Aggregate.CART,
        Aggregate.NOTIFICATION,
    }
    assert write_db.scalar(select(func.count()).select_from(OrderModel)) == 1
    assert write_db.scalar(select(func.count()).select_from(PaymentModel)) == 1
    assert write_db.scalar(select(func.count()).select_from(NotificationModel)) == 1
    assert write_db.get(ProductModel, product.id).stock_quantity == 8
    assert fake_gateway.charges[0].amount_cents == 2000


def test_declined_checkout_commits_failed_order_without_notification(
    command_scope, write_db
):
    customer, product = _filled_cart(command_scope)

    result = command_scope.commands.checkout(
        customer.id, card_number="4000000000000002", card_holder="Ada Lovelace"
    )
    _commit(command_scope)

    assert result.declined is True
    assert result.reason == "card_declined"
    assert result.order.status is OrderStatus.PAYMENT_FAILED
    assert result.order.payment.status is PaymentStatus.FAILED
    assert write_db.scalar(select(func.count()).select_from(NotificationModel)) == 0
    assert write_db.get(ProductModel, product.id).stock_quantity == 10
    assert command_scope.commands.carts.get_by_customer(customer.id).items != []


def test_checkout_records_order_even_on_decline(command_scope, write_db):
    customer, _ = _filled_cart(command_scope)
    command_scope.commands.checkout(
        customer.id, card_number="4000000000000002", card_holder="Ada Lovelace"
    )
    _commit(command_scope)
    assert write_db.scalar(select(func.count()).select_from(OrderModel)) == 1


def test_cancel_order_refunds_restores_stock_and_notifies(command_scope, write_db, fake_gateway):
    customer, product = _filled_cart(command_scope)
    order = command_scope.commands.checkout(
        customer.id, card_number="4242424242424242", card_holder="Ada Lovelace"
    ).order
    _commit(command_scope)

    cancelled = command_scope.commands.cancel_order(order.id)
    events = command_scope.commands.take_events()
    _commit(command_scope)

    assert cancelled.status is OrderStatus.CANCELLED
    assert cancelled.payment.status is PaymentStatus.REFUNDED
    assert cancelled.cancelled_at is not None
    assert fake_gateway.refunds[0].amount_cents == 2000
    assert write_db.get(ProductModel, product.id).stock_quantity == 10
    assert {e.aggregate for e in events} == {
        Aggregate.ORDER,
        Aggregate.PRODUCT,
        Aggregate.NOTIFICATION,
    }
    notifications = write_db.scalars(select(NotificationModel)).all()
    assert [n.type for n in notifications] == [
        NotificationType.ORDER_CREATED,
        NotificationType.ORDER_CANCELLED,
    ]


def test_illegal_status_transition_does_not_emit_events(command_scope):
    customer, _ = _filled_cart(command_scope)
    order = command_scope.commands.checkout(
        customer.id, card_number="4242424242424242", card_holder="Ada Lovelace"
    ).order
    _commit(command_scope)
    command_scope.commands.update_order_status(order.id, OrderStatus.SHIPPED)
    _commit(command_scope)

    with pytest.raises(BusinessRuleViolation) as error:
        command_scope.commands.update_order_status(order.id, OrderStatus.CONFIRMED)

    assert error.value.details["reason"] == "invalid_transition"
    assert command_scope.commands.take_events() == []


def test_take_events_drains_the_buffer(application):
    scope = application.commands()
    try:
        scope.commands.create_customer(name="Ada Lovelace", email="ada@example.com")
        assert scope.commands.take_events() != []
        assert scope.commands.take_events() == []
        scope.rollback()
    finally:
        scope.close()


def test_rollback_discards_uncommitted_writes_and_events(command_scope, write_db):
    customer = _customer(command_scope)
    product = _product(command_scope)

    command_scope.commands.add_cart_item(customer.id, product.id, 2)
    assert command_scope.commands.take_events() == [
        ProjectionEvent(Aggregate.CART, customer.id)
    ]
    command_scope.rollback()

    assert command_scope.commands.carts.get_by_customer(customer.id).items == []
    assert write_db.get(ProductModel, product.id).stock_quantity == 10
