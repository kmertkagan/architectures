"""Order, payment and status-rule tests."""

from __future__ import annotations

import pytest

from app.modules.ordering.contract import OrderStatus, PaymentStatus
from app.modules.ordering.domain import (
    Order,
    OrderLineInput,
    Payment,
)
from app.modules.ordering.rules import allowed_targets, can_transition
from app.shared.errors import BusinessRuleViolation
from app.shared.money import Money
from tests.fakes import NOW


def _lines() -> list[OrderLineInput]:
    return [
        OrderLineInput(
            product_id=1,
            product_name="Keyboard",
            unit_price_cents=12990,
            quantity=2,
        ),
        OrderLineInput(
            product_id=2,
            product_name="Mouse",
            unit_price_cents=4990,
            quantity=1,
        ),
    ]


def _order() -> Order:
    return Order.create(customer_id=7, lines=_lines(), now=NOW)


def test_order_create_freezes_lines_and_totals() -> None:
    order = _order()
    assert order.status == OrderStatus.PENDING
    assert order.total.cents == 2 * 12990 + 4990
    assert order.items[0].product_name == "Keyboard"
    assert order.items[0].line_total.cents == 25980
    assert order.created_at == NOW


def test_confirmed_and_failed_markers() -> None:
    order = _order()
    order.mark_confirmed(NOW)
    assert order.status == OrderStatus.CONFIRMED

    failed = _order()
    failed.mark_payment_failed(NOW)
    assert failed.status == OrderStatus.PAYMENT_FAILED


def test_cancel_only_from_confirmed() -> None:
    order = _order()
    with pytest.raises(BusinessRuleViolation) as error:
        order.cancel(NOW)
    assert error.value.details["reason"] == "invalid_transition"

    order.mark_confirmed(NOW)
    order.cancel(NOW)
    assert order.status == OrderStatus.CANCELLED
    assert order.cancelled_at == NOW


def test_double_cancel_is_rejected() -> None:
    order = _order()
    order.mark_confirmed(NOW)
    order.cancel(NOW)
    with pytest.raises(BusinessRuleViolation) as error:
        order.cancel(NOW)
    assert error.value.details["reason"] == "already_cancelled"


def test_transition_rules() -> None:
    assert can_transition(OrderStatus.CONFIRMED, OrderStatus.SHIPPED) is True
    assert can_transition(OrderStatus.SHIPPED, OrderStatus.DELIVERED) is True
    assert can_transition(OrderStatus.DELIVERED, OrderStatus.SHIPPED) is False
    assert can_transition(OrderStatus.CANCELLED, OrderStatus.SHIPPED) is False
    assert allowed_targets(OrderStatus.CONFIRMED) == ["SHIPPED"]
    assert allowed_targets(OrderStatus.CANCELLED) == []


def test_transition_to_valid_and_invalid() -> None:
    order = _order()
    order.mark_confirmed(NOW)
    order.transition_to(OrderStatus.SHIPPED, NOW)
    assert order.status == OrderStatus.SHIPPED

    with pytest.raises(BusinessRuleViolation) as error:
        order.transition_to(OrderStatus.SHIPPED, NOW)
    assert error.value.details["reason"] == "invalid_transition"


def test_payment_state_machine() -> None:
    payment = Payment.create_pending(
        order_id=1, amount=Money.from_cents(1000), provider="simulated", now=NOW
    )
    assert payment.status == PaymentStatus.PENDING

    payment.mark_succeeded("SIM-1", NOW)
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.provider_reference == "SIM-1"

    payment.mark_refunded(NOW)
    assert payment.status == PaymentStatus.REFUNDED

    failed = Payment.create_pending(
        order_id=2, amount=Money.from_cents(1000), provider="simulated", now=NOW
    )
    failed.mark_failed("card_declined", NOW)
    assert failed.status == PaymentStatus.FAILED
    assert failed.failure_reason == "card_declined"
