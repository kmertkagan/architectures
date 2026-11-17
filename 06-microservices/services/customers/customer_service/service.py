"""Customers application service.

The service never commits. The HTTP dependency owns the request transaction, so
the same rules can be reused by a future consumer without importing FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from customer_service.clock import Clock
from customer_service.domain import Customer, Email
from customer_service.errors import ConflictError, NotFoundError
from customer_service.repository import CustomerRepository


@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    id: int
    name: str
    email: str
    phone: str | None
    created_at: datetime
    updated_at: datetime


class CustomerService:
    def __init__(self, repository: CustomerRepository, clock: Clock) -> None:
        self.repository = repository
        self.clock = clock

    def create(
        self, *, name: str, email: str, phone: str | None = None
    ) -> CustomerSnapshot:
        address = Email(email)
        if self.repository.get_by_email(address) is not None:
            raise ConflictError(
                "A customer with this email already exists",
                details={
                    "reason": "email_already_exists",
                    "email": address.value,
                },
            )
        customer = Customer.create(
            name=name, email=address, phone=phone, now=self.clock.now()
        )
        self.repository.add(customer)
        return self._snapshot(customer)

    def get(self, customer_id: int) -> CustomerSnapshot:
        customer = self.repository.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return self._snapshot(customer)

    def update(
        self,
        customer_id: int,
        *,
        name: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        set_name: bool = False,
        set_email: bool = False,
        set_phone: bool = False,
    ) -> CustomerSnapshot:
        customer = self.repository.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)

        now = self.clock.now()
        if set_name:
            customer.rename(name or "", now)
        if set_email:
            address = Email(email or "")
            existing = self.repository.get_by_email(address)
            if existing is not None and existing.id != customer_id:
                raise ConflictError(
                    "A customer with this email already exists",
                    details={
                        "reason": "email_already_exists",
                        "email": address.value,
                    },
                )
            customer.change_email(address, now)
        if set_phone:
            customer.change_phone(phone, now)

        self.repository.save(customer)
        return self._snapshot(customer)

    @staticmethod
    def _snapshot(customer: Customer) -> CustomerSnapshot:
        if (
            customer.id is None
            or customer.created_at is None
            or customer.updated_at is None
        ):  # pragma: no cover
            raise ValueError("Cannot snapshot an unsaved customer")
        return CustomerSnapshot(
            id=customer.id,
            name=customer.name,
            email=customer.email.value,
            phone=customer.phone,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )
