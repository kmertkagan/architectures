"""Customer HTTP schemas and their translation to application commands."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.core.application.commands import CreateCustomer, UpdateCustomer, UNSET
from app.core.domain.entities.customer import Customer


class CustomerCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=32)

    def to_command(self) -> CreateCustomer:
        return CreateCustomer(
            name=self.name,
            email=str(self.email),
            phone=self.phone,
        )


class CustomerUpdate(BaseModel):
    """PATCH payload: only fields sent by the client are changed."""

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

    def to_command(self, customer_id: int) -> UpdateCustomer:
        return UpdateCustomer(
            customer_id=customer_id,
            name=self.name if "name" in self.model_fields_set else UNSET,
            email=(
                str(self.email)
                if "email" in self.model_fields_set
                else UNSET
            ),
            phone=self.phone if "phone" in self.model_fields_set else UNSET,
        )


class CustomerRead(BaseModel):
    id: int
    name: str
    email: EmailStr
    phone: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(cls, customer: Customer) -> "CustomerRead":
        if customer.id is None:  # pragma: no cover - persisted entities have ids
            raise ValueError("Cannot serialise an unsaved customer")
        return cls(
            id=customer.id,
            name=customer.name,
            email=customer.email.value,
            phone=customer.phone,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )
