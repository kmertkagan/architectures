"""The projector: the only bridge between the write and read models.

A command records what changed. After the write transaction commits, the
projector loads the new state from the write database and rewrites the affected
read rows. This module is deliberately the **only** place that imports both
sides.

The lab runs the projector synchronously, in the same request. That makes
tests deterministic while still exposing the real trade-off: the write commits
first, so a projection failure leaves the read model stale.
"""

from __future__ import annotations

import json
from collections import deque
from typing import Iterable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker, selectinload

from app.read.models import (
    ReadCartViewModel,
    ReadCustomerModel,
    ReadNotificationModel,
    ReadOrderViewModel,
    ReadProductModel,
)
from app.schema import create_read_schema, drop_read_schema
from app.write.events import Aggregate, ProjectionEvent
from app.write.models import (
    CartItemModel,
    CartModel,
    CustomerModel,
    NotificationModel,
    OrderModel,
    ProductModel,
)


class Projector:
    """Translate changed write aggregates into denormalized read rows."""

    def __init__(
        self,
        write_session_factory: sessionmaker[Session],
        read_session_factory: sessionmaker[Session],
    ) -> None:
        self._write_session_factory = write_session_factory
        self._read_session_factory = read_session_factory

    def apply(self, events: Iterable[ProjectionEvent]) -> None:
        queue: deque[ProjectionEvent] = deque(events)
        if not queue:
            return

        seen: set[tuple[Aggregate, int]] = set()
        with (
            self._write_session_factory() as write,
            self._read_session_factory() as read,
        ):
            while queue:
                event = queue.popleft()
                marker = (event.aggregate, event.key)
                if marker in seen:
                    continue
                seen.add(marker)

                if event.aggregate is Aggregate.CUSTOMER:
                    self._project_customer(write, read, event.key)
                elif event.aggregate is Aggregate.PRODUCT:
                    self._project_product(write, read, event.key)
                    # A price or name change affects every cart that contains
                    # the product. Enqueue those carts so their denormalized
                    # totals are recomputed in the same projection batch.
                    for customer_id in self._cart_owners(write, event.key):
                        queue.append(ProjectionEvent(Aggregate.CART, customer_id))
                elif event.aggregate is Aggregate.CART:
                    self._project_cart(write, read, event.key)
                elif event.aggregate is Aggregate.ORDER:
                    self._project_order(write, read, event.key)
                elif event.aggregate is Aggregate.NOTIFICATION:
                    self._project_notification(write, read, event.key)

            read.commit()

    # ------------------------------------------------------------------
    # Per-aggregate projections
    # ------------------------------------------------------------------

    def _project_customer(
        self, write: Session, read: Session, customer_id: int
    ) -> None:
        row = write.get(CustomerModel, customer_id)
        if row is None:
            read.execute(delete(ReadCustomerModel).where(ReadCustomerModel.id == customer_id))
            return
        target = read.get(ReadCustomerModel, customer_id) or ReadCustomerModel(
            id=customer_id
        )
        target.name = row.name
        target.email = row.email
        target.phone = row.phone
        target.created_at = row.created_at
        target.updated_at = row.updated_at
        read.add(target)

    def _project_product(self, write: Session, read: Session, product_id: int) -> None:
        row = write.get(ProductModel, product_id)
        if row is None:
            read.execute(delete(ReadProductModel).where(ReadProductModel.id == product_id))
            return
        target = read.get(ReadProductModel, product_id) or ReadProductModel(
            id=product_id
        )
        target.name = row.name
        target.description = row.description
        target.price_cents = row.price_cents
        target.stock_quantity = row.stock_quantity
        target.is_active = row.is_active
        target.created_at = row.created_at
        target.updated_at = row.updated_at
        read.add(target)

    def _project_cart(self, write: Session, read: Session, customer_id: int) -> None:
        row = write.scalar(
            select(CartModel)
            .options(selectinload(CartModel.items))
            .where(CartModel.customer_id == customer_id)
        )
        if row is None:
            read.execute(
                delete(ReadCartViewModel).where(
                    ReadCartViewModel.customer_id == customer_id
                )
            )
            return

        items: list[dict[str, object]] = []
        total_cents = 0
        for item in row.items:
            product = write.get(ProductModel, item.product_id)
            if product is None:
                name = "(unavailable product)"
                unit_price_cents = 0
            else:
                name = product.name
                unit_price_cents = product.price_cents
            line_total_cents = unit_price_cents * item.quantity
            total_cents += line_total_cents
            items.append(
                {
                    "product_id": item.product_id,
                    "product_name": name,
                    "quantity": item.quantity,
                    "unit_price_cents": unit_price_cents,
                    "line_total_cents": line_total_cents,
                }
            )

        target = read.get(ReadCartViewModel, customer_id) or ReadCartViewModel(
            customer_id=customer_id
        )
        target.cart_id = row.id
        target.items_json = json.dumps(items, separators=(",", ":"))
        target.item_count = len(items)
        target.total_cents = total_cents
        target.created_at = row.created_at
        target.updated_at = row.updated_at
        read.add(target)

    def _project_order(self, write: Session, read: Session, order_id: int) -> None:
        row = write.scalar(
            select(OrderModel)
            .options(
                selectinload(OrderModel.items),
                selectinload(OrderModel.payment),
            )
            .where(OrderModel.id == order_id)
        )
        if row is None:
            read.execute(delete(ReadOrderViewModel).where(ReadOrderViewModel.id == order_id))
            return

        items = [
            {
                "product_id": item.product_id,
                "product_name": item.product_name,
                "quantity": item.quantity,
                "unit_price_cents": item.unit_price_cents,
                "line_total_cents": item.line_total_cents,
            }
            for item in row.items
        ]
        payment = row.payment

        target = read.get(ReadOrderViewModel, order_id) or ReadOrderViewModel(
            id=order_id
        )
        target.customer_id = row.customer_id
        target.status = row.status.value
        target.total_cents = row.total_cents
        target.items_json = json.dumps(items, separators=(",", ":"))
        target.item_count = len(items)
        target.payment_status = payment.status.value if payment is not None else None
        target.payment_provider = payment.provider if payment is not None else None
        target.payment_reference = (
            payment.provider_reference if payment is not None else None
        )
        target.payment_failure_reason = (
            payment.failure_reason if payment is not None else None
        )
        target.payment_amount_cents = (
            payment.amount_cents if payment is not None else None
        )
        target.payment_created_at = payment.created_at if payment is not None else None
        target.created_at = row.created_at
        target.updated_at = row.updated_at
        target.cancelled_at = row.cancelled_at
        read.add(target)

    def _project_notification(
        self, write: Session, read: Session, notification_id: int
    ) -> None:
        row = write.get(NotificationModel, notification_id)
        if row is None:
            read.execute(
                delete(ReadNotificationModel).where(
                    ReadNotificationModel.id == notification_id
                )
            )
            return
        target = read.get(
            ReadNotificationModel, notification_id
        ) or ReadNotificationModel(id=notification_id)
        target.customer_id = row.customer_id
        target.order_id = row.order_id
        target.type = row.type.value
        target.channel = row.channel
        target.recipient = row.recipient
        target.subject = row.subject
        target.body = row.body
        target.status = row.status.value
        target.created_at = row.created_at
        read.add(target)

    @staticmethod
    def _cart_owners(write: Session, product_id: int) -> list[int]:
        return list(
            write.scalars(
                select(CartModel.customer_id)
                .join(CartItemModel)
                .where(CartItemModel.product_id == product_id)
                .distinct()
            )
        )


def collect_rebuild_events(write_session_factory: sessionmaker[Session]) -> list[ProjectionEvent]:
    """Every write aggregate, ordered so dependent views can be rebuilt."""
    events: list[ProjectionEvent] = []
    with write_session_factory() as write:
        events.extend(
            ProjectionEvent(Aggregate.CUSTOMER, key)
            for key in write.scalars(select(CustomerModel.id))
        )
        events.extend(
            ProjectionEvent(Aggregate.PRODUCT, key)
            for key in write.scalars(select(ProductModel.id))
        )
        events.extend(
            ProjectionEvent(Aggregate.CART, key)
            for key in write.scalars(select(CartModel.customer_id))
        )
        events.extend(
            ProjectionEvent(Aggregate.ORDER, key)
            for key in write.scalars(select(OrderModel.id))
        )
        events.extend(
            ProjectionEvent(Aggregate.NOTIFICATION, key)
            for key in write.scalars(select(NotificationModel.id))
        )
    return events


def rebuild_read_model(
    *,
    write_session_factory: sessionmaker[Session],
    read_session_factory: sessionmaker[Session],
    read_engine,
) -> int:
    """Drop, recreate and repopulate the read database from the write model.

    The step is idempotent. It is the operational answer to a stale or corrupt
    projection, and it is why the read model must be derivable from the write
    model alone.
    """
    drop_read_schema(read_engine)
    create_read_schema(read_engine)
    events = collect_rebuild_events(write_session_factory)
    Projector(write_session_factory, read_session_factory).apply(events)
    return len(events)


__all__ = [
    "Projector",
    "collect_rebuild_events",
    "rebuild_read_model",
]
