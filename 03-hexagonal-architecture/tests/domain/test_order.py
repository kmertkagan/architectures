"""Order and payment entity behaviour: snapshots and the state machine."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.core.domain.entities.order import Order
from app.core.domain.entities.payment import Payment
from app.core.domain.enums import OrderStatus, PaymentStatus
from app.core.domain.exceptions import BusinessRuleViolation
from app.core.domain.value_objects import Money
from tests.domain.builders import NOW, make_product


def _order() -> tuple[Order, object]:
    product = make_product(price="10.00", stock=5)
    order = Order.create(customer_id=1, lines=[(product, 2)], now=NOW)
    return order, product


def test_order_snapshot_and_total() -> None:
    order, product = _order()

    assert order.status == OrderStatus.PENDING
    assert order.total.amount == Decimal("20.00")
    assert order.items[0].product_name == "Widget"
    assert order.items[0].unit_price.amount == Decimal("10.00")
    assert order.items[0].line_total.amount == Decimal("20.00")

    product.price = Money.from_amount(Decimal("999.00"))

    assert order.total.amount == Decimal("20.00")
    assert order.items[0].unit_price.amount == Decimal("10.00")


def test_fulfilment_state_machine() -> None:
    order, _ = _order()
    order.mark_confirmed(NOW)

    order.transition_to(OrderStatus.SHIPPED, NOW + timedelta(seconds=1))
    order.transition_to(OrderStatus.DELIVERED, NOW + timedelta(seconds=2))

    assert order.status == OrderStatus.DELIVERED


def test_skipping_a_step_is_rejected_with_details() -> None:
    order, _ = _order()
    order.mark_confirmed(NOW)

    with pytest.raises(BusinessRuleViolation) as exc_info:
        order.transition_to(OrderStatus.DELIVERED, NOW)

    details = exc_info.value.details or {}
    assert details["reason"] == "invalid_transition"
    assert details["allowed_statuses"] == ["SHIPPED"]


def test_cancellation_is_separate_from_the_status_endpoint() -> None:
    order, _ = _order()
    order.mark_confirmed(NOW)

    with pytest.raises(BusinessRuleViolation):
        order.transition_to(OrderStatus.CANCELLED, NOW)


def test_cancelling_a_confirmed_order_sets_the_timestamp() -> None:
    order, _ = _order()
    order.mark_confirmed(NOW)

    order.cancel(NOW + timedelta(seconds=5))

    assert order.status == OrderStatus.CANCELLED
    assert order.cancelled_at == NOW + timedelta(seconds=5)


def test_cancelling_twice_is_a_conflict() -> None:
    order, _ = _order()
    order.mark_confirmed(NOW)
    order.cancel(NOW)

    with pytest.raises(BusinessRuleViolation) as exc_info:
        order.cancel(NOW)

    assert (exc_info.value.details or {})["reason"] == "already_cancelled"


def test_unpaid_order_cannot_be_cancelled() -> None:
    order, _ = _order()
    order.mark_payment_failed(NOW)

    with pytest.raises(BusinessRuleViolation) as exc_info:
        order.cancel(NOW)

    details = exc_info.value.details or {}
    assert details["current_status"] == "PAYMENT_FAILED"
    assert details["allowed_statuses"] == ["CONFIRMED"]


def test_payment_lifecycle() -> None:
    payment = Payment.create_pending(
        order_id=1,
        amount=Money.from_cents(2000),
        provider="simulated",
        now=NOW,
    )

    payment.mark_succeeded("SIM-1", NOW)
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.provider_reference == "SIM-1"

    payment.mark_refunded(NOW)
    assert payment.status == PaymentStatus.REFUNDED
