"""Order status rules, testable with no database or framework in sight."""

from __future__ import annotations

from app.modules.ordering.contract import OrderStatus

# Deliberately small: the lab only models fulfilment progress here.
# Cancellation is a separate operation because it has side effects (stock, refund).
ALLOWED_STATUS_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.CONFIRMED: frozenset({OrderStatus.SHIPPED}),
    OrderStatus.SHIPPED: frozenset({OrderStatus.DELIVERED}),
}


def can_transition(current: OrderStatus, target: OrderStatus) -> bool:
    return target in ALLOWED_STATUS_TRANSITIONS.get(current, frozenset())


def allowed_targets(current: OrderStatus) -> list[str]:
    return sorted(
        status.value for status in ALLOWED_STATUS_TRANSITIONS.get(current, ())
    )
