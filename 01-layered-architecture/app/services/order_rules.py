"""Order status rules, kept separate so they can be unit-tested without a DB."""

from app.models.enums import OrderStatus

# Deliberately small: the lab only models fulfilment progress here.
# Cancellation is a separate use case because it has side effects (stock, refund).
ALLOWED_STATUS_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.CONFIRMED: frozenset({OrderStatus.SHIPPED}),
    OrderStatus.SHIPPED: frozenset({OrderStatus.DELIVERED}),
}


def can_transition(current: OrderStatus, target: OrderStatus) -> bool:
    return target in ALLOWED_STATUS_TRANSITIONS.get(current, frozenset())
