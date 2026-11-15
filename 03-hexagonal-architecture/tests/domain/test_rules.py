"""Order status rules can be tested without FastAPI, SQLAlchemy or a database."""

from app.core.domain.enums import OrderStatus
from app.core.domain.rules import allowed_targets, can_transition


def test_confirmed_can_ship() -> None:
    assert can_transition(OrderStatus.CONFIRMED, OrderStatus.SHIPPED)


def test_shipped_can_be_delivered() -> None:
    assert can_transition(OrderStatus.SHIPPED, OrderStatus.DELIVERED)


def test_cannot_skip_fulfilment_steps() -> None:
    assert not can_transition(OrderStatus.CONFIRMED, OrderStatus.DELIVERED)
    assert not can_transition(OrderStatus.PENDING, OrderStatus.DELIVERED)


def test_terminal_states_cannot_transition() -> None:
    for terminal in (
        OrderStatus.CANCELLED,
        OrderStatus.DELIVERED,
        OrderStatus.PAYMENT_FAILED,
    ):
        assert not can_transition(terminal, OrderStatus.SHIPPED)
        assert not can_transition(terminal, OrderStatus.CONFIRMED)


def test_status_endpoint_cannot_cancel() -> None:
    # Cancellation is a separate use case with stock and refund side effects.
    assert not can_transition(OrderStatus.CONFIRMED, OrderStatus.CANCELLED)


def test_allowed_targets_are_sorted_strings() -> None:
    assert allowed_targets(OrderStatus.CONFIRMED) == ["SHIPPED"]
    assert allowed_targets(OrderStatus.CANCELLED) == []
