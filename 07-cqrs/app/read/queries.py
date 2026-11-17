"""Query handlers: the read side of CQRS.

Every method reads only the denormalized read model. No query imports a write
entity, a write repository or the write session. That is the invariant the
architecture tests enforce.
"""

from __future__ import annotations

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.contracts import (
    CartItemView,
    CartView,
    CustomerView,
    NotificationStatus,
    NotificationType,
    NotificationView,
    OrderItemView,
    OrderStatus,
    OrderView,
    PaymentStatus,
    PaymentView,
    ProductView,
)
from app.read.models import (
    ReadCartViewModel,
    ReadCustomerModel,
    ReadNotificationModel,
    ReadOrderViewModel,
    ReadProductModel,
)
from app.shared.errors import NotFoundError
from app.shared.pagination import PageResult


class QueryHandlers:
    """All read operations in one place, wired to one read session."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Customers
    # ------------------------------------------------------------------

    def get_customer(self, customer_id: int) -> CustomerView:
        row = self.session.get(ReadCustomerModel, customer_id)
        if row is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return CustomerView(
            id=row.id,
            name=row.name,
            email=row.email,
            phone=row.phone,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    # ------------------------------------------------------------------
    # Catalog
    # ------------------------------------------------------------------

    def get_product(self, product_id: int) -> ProductView:
        row = self.session.get(ReadProductModel, product_id)
        if row is None:
            raise NotFoundError.for_resource("product", product_id)
        return self._product_view(row)

    def list_products(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> PageResult[ProductView]:
        filters = []
        if search:
            filters.append(ReadProductModel.name.ilike(f"%{search}%"))
        if is_active is not None:
            filters.append(ReadProductModel.is_active.is_(is_active))

        base = select(ReadProductModel).where(*filters)
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.order_by(ReadProductModel.id).limit(limit).offset(offset)
            )
        )
        return PageResult(
            items=[self._product_view(row) for row in rows], total=int(total)
        )

    # ------------------------------------------------------------------
    # Cart
    # ------------------------------------------------------------------

    def get_cart(self, customer_id: int) -> CartView:
        self._require_customer(customer_id)
        row = self.session.get(ReadCartViewModel, customer_id)
        if row is None:
            raise NotFoundError.for_resource("cart", customer_id)
        return CartView(
            id=row.cart_id,
            customer_id=row.customer_id,
            items=_parse_items(row.items_json, CartItemView),
            total_cents=row.total_cents,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    def get_order(self, order_id: int) -> OrderView:
        row = self.session.get(ReadOrderViewModel, order_id)
        if row is None:
            raise NotFoundError.for_resource("order", order_id)
        return self._order_view(row)

    def list_orders(
        self,
        customer_id: int,
        *,
        limit: int,
        offset: int,
        status: OrderStatus | None = None,
    ) -> PageResult[OrderView]:
        self._require_customer(customer_id)

        filters = [ReadOrderViewModel.customer_id == customer_id]
        if status is not None:
            filters.append(ReadOrderViewModel.status == status.value)

        base = select(ReadOrderViewModel).where(*filters)
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.order_by(
                    ReadOrderViewModel.created_at.desc(),
                    ReadOrderViewModel.id.desc(),
                )
                .limit(limit)
                .offset(offset)
            )
        )
        return PageResult(items=[self._order_view(row) for row in rows], total=int(total))

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------

    def list_notifications(
        self, customer_id: int, *, limit: int, offset: int
    ) -> PageResult[NotificationView]:
        # The read model is the only source. If a customer exists in the write
        # database but has not been projected yet, this correctly returns 404:
        # the read side cannot answer questions about a state it has not seen.
        self._require_customer(customer_id)

        base = select(ReadNotificationModel).where(
            ReadNotificationModel.customer_id == customer_id
        )
        total = self.session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = list(
            self.session.scalars(
                base.order_by(
                    ReadNotificationModel.created_at.desc(),
                    ReadNotificationModel.id.desc(),
                )
                .limit(limit)
                .offset(offset)
            )
        )
        return PageResult(
            items=[
                NotificationView(
                    id=row.id,
                    customer_id=row.customer_id,
                    order_id=row.order_id,
                    type=NotificationType(row.type),
                    channel=row.channel,
                    recipient=row.recipient,
                    subject=row.subject,
                    body=row.body,
                    status=NotificationStatus(row.status),
                    created_at=row.created_at,
                )
                for row in rows
            ],
            total=int(total),
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _require_customer(self, customer_id: int) -> ReadCustomerModel:
        row = self.session.get(ReadCustomerModel, customer_id)
        if row is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return row

    @staticmethod
    def _product_view(row: ReadProductModel) -> ProductView:
        return ProductView(
            id=row.id,
            name=row.name,
            description=row.description,
            price_cents=row.price_cents,
            stock_quantity=row.stock_quantity,
            is_active=row.is_active,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    @staticmethod
    def _order_view(row: ReadOrderViewModel) -> OrderView:
        payment = None
        if row.payment_status is not None:
            assert row.payment_provider is not None
            assert row.payment_amount_cents is not None
            assert row.payment_created_at is not None
            payment = PaymentView(
                status=PaymentStatus(row.payment_status),
                provider=row.payment_provider,
                provider_reference=row.payment_reference,
                failure_reason=row.payment_failure_reason,
                amount_cents=row.payment_amount_cents,
                created_at=row.payment_created_at,
            )
        return OrderView(
            id=row.id,
            customer_id=row.customer_id,
            status=OrderStatus(row.status),
            total_cents=row.total_cents,
            items=_parse_items(row.items_json, OrderItemView),
            payment=payment,
            created_at=row.created_at,
            updated_at=row.updated_at,
            cancelled_at=row.cancelled_at,
        )


def _parse_items(raw: str, cls):
    return [
        cls(
            product_id=item["product_id"],
            product_name=item["product_name"],
            quantity=item["quantity"],
            unit_price_cents=item["unit_price_cents"],
            line_total_cents=item["line_total_cents"],
        )
        for item in json.loads(raw)
    ]
