"""Saga-backed implementation of the ordering contract.

The modules stay unaware of the saga: ``OrderingService`` still owns carts,
queries, cancellation and fulfilment, while checkout is routed through the
durable orchestrator by the composition root. This adapter is the seam between
application workflow and module logic, so no module has to import saga code.
"""

from __future__ import annotations

from app.modules.ordering.contract import (
    CartSnapshot,
    CheckoutResult,
    Ordering,
    OrderSnapshot,
    OrderStatus,
)
from app.saga.orchestrator import CheckoutSaga
from app.shared.pagination import PageResult


class SagaOrdering(Ordering):
    """Delegate everything except checkout to the plain ordering service."""

    def __init__(self, delegate: Ordering, saga: CheckoutSaga) -> None:
        self._delegate = delegate
        self._saga = saga

    @property
    def delegate(self) -> Ordering:
        """The module service behind the workflow, for wiring assertions."""
        return self._delegate

    def checkout(
        self, customer_id: int, *, card_number: str, card_holder: str
    ) -> CheckoutResult:
        return self._saga.execute(
            customer_id, card_number=card_number, card_holder=card_holder
        )

    def get_cart(self, customer_id: int) -> CartSnapshot:
        return self._delegate.get_cart(customer_id)

    def add_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartSnapshot:
        return self._delegate.add_cart_item(customer_id, product_id, quantity)

    def update_cart_item(
        self, customer_id: int, product_id: int, quantity: int
    ) -> CartSnapshot:
        return self._delegate.update_cart_item(customer_id, product_id, quantity)

    def remove_cart_item(
        self, customer_id: int, product_id: int
    ) -> CartSnapshot:
        return self._delegate.remove_cart_item(customer_id, product_id)

    def get_order(self, order_id: int) -> OrderSnapshot:
        return self._delegate.get_order(order_id)

    def list_orders(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[OrderSnapshot]:
        return self._delegate.list_orders(
            customer_id, limit=limit, offset=offset, status=status
        )

    def cancel_order(self, order_id: int) -> OrderSnapshot:
        return self._delegate.cancel_order(order_id)

    def update_order_status(
        self, order_id: int, status: OrderStatus
    ) -> OrderSnapshot:
        return self._delegate.update_order_status(order_id, status)


__all__ = ["SagaOrdering"]
