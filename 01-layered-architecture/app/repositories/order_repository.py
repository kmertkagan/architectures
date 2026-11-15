"""Persistence queries for orders."""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.enums import OrderStatus
from app.models.order import Order


class OrderRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, order: Order) -> None:
        self.db.add(order)

    def get(self, order_id: int) -> Order | None:
        statement = (
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.payment))
            .where(Order.id == order_id)
            .execution_options(populate_existing=True)
        )
        return self.db.scalar(statement)

    def list_by_customer(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> tuple[list[Order], int]:
        filters = [Order.customer_id == customer_id]
        if status is not None:
            filters.append(Order.status == status)

        base = select(Order).where(*filters)
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        items = list(
            self.db.scalars(
                base.options(selectinload(Order.items), selectinload(Order.payment))
                .order_by(Order.created_at.desc(), Order.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return items, int(total)

    def try_transition(
        self,
        order_id: int,
        *,
        expected: OrderStatus,
        target: OrderStatus,
        cancelled_at: datetime | None = None,
    ) -> bool:
        """Compare-and-set the status so two concurrent requests cannot both win.

        Returns False when the order was not in ``expected`` anymore.
        """
        values: dict[str, object] = {"status": target}
        if cancelled_at is not None:
            values["cancelled_at"] = cancelled_at

        statement = (
            update(Order)
            .where(Order.id == order_id, Order.status == expected)
            .values(**values)
            .execution_options(synchronize_session="fetch")
        )
        result = self.db.execute(statement)
        return result.rowcount == 1
