"""Request models the gateway validates before forwarding.

Validation at the edge fails fast and keeps the public contract in one place.
The service still validates the same body: the gateway is a convenience, not an
authority, and a second caller can reach a service directly inside the cluster.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

T = TypeVar("T")

__all__ = [
    "CartItemAdd",
    "CartItemUpdate",
    "CustomerCreate",
    "CustomerUpdate",
    "ErrorBody",
    "ErrorResponse",
    "OrderCreate",
    "OrderStatusUpdate",
    "Page",
    "PaymentRequest",
    "ProductCreate",
    "ProductUpdate",
    "StockUpdate",
]


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class CustomerCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=32)


class CustomerUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def validate_update(self) -> "CustomerUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        for field in ("name", "email"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ProductCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    stock_quantity: int = Field(default=0, ge=0, le=1_000_000)


class ProductUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_update(self) -> "ProductUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        for field in ("name", "price", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class StockUpdate(BaseModel):
    stock_quantity: int = Field(ge=0, le=1_000_000)


class CartItemAdd(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(default=1, ge=1, le=99)


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=1, le=99)


class PaymentRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    card_number: str = Field(min_length=13, max_length=19)
    card_holder: str = Field(min_length=2, max_length=120)

    @field_validator("card_number", mode="before")
    @classmethod
    def normalize_card_number(cls, value: object) -> object:
        if isinstance(value, str):
            return value.replace(" ", "").replace("-", "")
        return value

    @field_validator("card_number")
    @classmethod
    def validate_card_number(cls, value: str) -> str:
        if not value.isdigit():
            raise ValueError("card_number must contain digits only")
        return value


class OrderCreate(BaseModel):
    payment: PaymentRequest


class OrderStatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        allowed = {
            "PENDING",
            "CONFIRMED",
            "PAYMENT_FAILED",
            "SHIPPED",
            "DELIVERED",
            "CANCELLED",
        }
        if value not in allowed:
            raise ValueError("Unknown order status")
        return value


def body(payload: BaseModel) -> dict[str, Any]:
    """Serialize only fields the client actually sent.

    The services use ``model_fields_set`` to distinguish "absent" from
    "explicitly null", so the gateway must not fill defaults in.
    """
    return payload.model_dump(mode="json", exclude_unset=True)
