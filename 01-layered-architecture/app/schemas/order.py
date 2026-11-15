"""Order request/response DTOs."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from app.models.enums import OrderStatus
from app.schemas.payment import PaymentRead, PaymentRequest


class OrderCreate(BaseModel):
    payment: PaymentRequest


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class OrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int
    product_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    status: OrderStatus
    total: Decimal
    items: list[OrderItemRead]
    payment: PaymentRead | None
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None
