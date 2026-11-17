"""Ordering repositories: load, map, write and flush.

The cart items table stores only a product ID and a quantity. Product facts
arrive from the catalog service when a snapshot is built.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from ordering_service.database import utc_now
from ordering_service.domain import (
    Cart,
    CartItem,
    Order,
    OrderItem,
    OrderStatus,
)
from ordering_service.models import (
    CartItemModel,
    CartModel,
    OrderItemModel,
    OrderModel,
)
from ordering_service.values import Money, PageResult


def to_cart(row: CartModel) -> Cart:
    return Cart(
        id=row.id,
        customer_id=row.customer_id,
        items=[
            CartItem(product_id=item.product_id, quantity=item.quantity)
            for item in row.items
        ],
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def to_order(row: OrderModel) -> Order:
    return Order(
        id=row.id,
        customer_id=row.customer_id,
        status=row.status,
        total=Money.from_cents(row.total_cents),
        items=[
            OrderItem(
                product_id=item.product_id,
                product_name=item.product_name,
                unit_price=Money.from_cents(item.unit_price_cents),
                quantity=item.quantity,
                line_total=Money.from_cents(item.line_total_cents),
            )
            for item in row.items
        ],
        created_at=row.created_at,
        updated_at=row.updated_at,
        cancelled_at=row.cancelled_at,
    )


class CartRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_customer(self, customer_id: int) -> Cart | None:
        statement = (
            select(CartModel)
            .options(selectinload(CartModel.items))
            .where(CartModel.customer_id == customer_id)
            .execution_options(populate_existing=True)
        )
        row = self.session.scalar(statement)
        return to_cart(row) if row is not None else None

    def create_for_customer(self, customer_id: int) -> Cart:
        row = CartModel(customer_id=customer_id)
        self.session.add(row)
        self.session.flush()
        return to_cart(row)

    def save(self, cart: Cart) -> None:
        row = self._row_with_items(cart.id)
        existing = {item.product_id: item for item in row.items}
        wanted = {item.product_id: item for item in cart.items}

        for product_id, row_item in list(existing.items()):
            if product_id not in wanted:
                row.items.remove(row_item)

        for product_id, entity_item in wanted.items():
            if product_id in existing:
                existing[product_id].quantity = entity_item.quantity
            else:
                row.items.append(
                    CartItemModel(
                        product_id=product_id, quantity=entity_item.quantity
                    )
                )

        row.updated_at = cart.updated_at or utc_now()
        self.session.flush()

    def _row_with_items(self, cart_id: int | None) -> CartModel:
        row = self.session.scalar(
            select(CartModel)
            .options(selectinload(CartModel.items))
            .where(CartModel.id == cart_id)
            .execution_options(populate_existing=True)
        )
        if row is None:  # pragma: no cover - callers only save loaded carts
            raise LookupError(f"Cart {cart_id} is not persisted")
        return row


class OrderRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, order: Order) -> None:
        row = OrderModel(
            customer_id=order.customer_id,
            status=order.status,
            total_cents=order.total.cents,
            cancelled_at=order.cancelled_at,
            created_at=order.created_at or utc_now(),
            updated_at=order.updated_at or utc_now(),
            items=[
                OrderItemModel(
                    product_id=item.product_id,
                    product_name=item.product_name,
                    unit_price_cents=item.unit_price.cents,
                    quantity=item.quantity,
                    line_total_cents=item.line_total.cents,
                )
                for item in order.items
            ],
        )
        self.session.add(row)
        self.session.flush()
        order.id = row.id

    def get(self, order_id: int) -> Order | None:
        row = self.session.scalar(
            self._with_items().where(OrderModel.id == order_id)
        )
        return to_order(row) if row is not None else None

    def list_by_customer(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[Order]:
        filters = [OrderModel.customer_id == customer_id]
        if status is not None:
            filters.append(OrderModel.status == status)

        base = select(OrderModel).where(*filters)
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.options(selectinload(OrderModel.items))
                .order_by(OrderModel.created_at.desc(), OrderModel.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return PageResult(items=[to_order(row) for row in rows], total=int(total))

    def try_transition(
        self,
        order_id: int,
        *,
        expected: OrderStatus,
        target: OrderStatus,
        cancelled_at: datetime | None = None,
    ) -> bool:
        values: dict[str, object] = {"status": target}
        if cancelled_at is not None:
            values["cancelled_at"] = cancelled_at

        statement = (
            update(OrderModel)
            .where(OrderModel.id == order_id, OrderModel.status == expected)
            .values(**values)
            .execution_options(synchronize_session="fetch")
        )
        result = self.session.execute(statement)
        return result.rowcount == 1

    def save(self, order: Order) -> None:
        row = self.session.get(OrderModel, order.id)
        if row is None:  # pragma: no cover - callers only save loaded entities
            raise LookupError(f"Order {order.id} is not persisted")
        row.status = order.status
        row.cancelled_at = order.cancelled_at
        row.updated_at = order.updated_at or utc_now()
        self.session.flush()

    @staticmethod
    def _with_items():
        return (
            select(OrderModel)
            .options(selectinload(OrderModel.items))
            .execution_options(populate_existing=True)
        )
