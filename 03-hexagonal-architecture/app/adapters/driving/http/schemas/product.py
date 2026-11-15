"""Product HTTP schemas and command translation."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.application.commands import (
    CreateProduct,
    SetStock,
    UpdateProduct,
    UNSET,
)
from app.core.domain.entities.product import Product


class ProductCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    stock_quantity: int = Field(default=0, ge=0, le=1_000_000)

    def to_command(self) -> CreateProduct:
        return CreateProduct(
            name=self.name,
            description=self.description,
            price=self.price,
            stock_quantity=self.stock_quantity,
        )


class ProductUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_update(self) -> "ProductUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        for field in ("name", "price", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self

    def to_command(self, product_id: int) -> UpdateProduct:
        return UpdateProduct(
            product_id=product_id,
            name=self.name if "name" in self.model_fields_set else UNSET,
            description=(
                self.description
                if "description" in self.model_fields_set
                else UNSET
            ),
            price=self.price if "price" in self.model_fields_set else UNSET,
            is_active=(
                self.is_active if "is_active" in self.model_fields_set else UNSET
            ),
        )


class StockUpdate(BaseModel):
    stock_quantity: int = Field(ge=0, le=1_000_000)

    def to_command(self, product_id: int) -> SetStock:
        return SetStock(
            product_id=product_id, stock_quantity=self.stock_quantity
        )


class ProductRead(BaseModel):
    id: int
    name: str
    description: str | None
    price: Decimal
    stock_quantity: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(cls, product: Product) -> "ProductRead":
        if product.id is None:  # pragma: no cover - persisted entities have ids
            raise ValueError("Cannot serialise an unsaved product")
        return cls(
            id=product.id,
            name=product.name,
            description=product.description,
            price=product.price.amount,
            stock_quantity=product.stock_quantity,
            is_active=product.is_active,
            created_at=product.created_at,
            updated_at=product.updated_at,
        )
