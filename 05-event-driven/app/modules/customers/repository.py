"""Customers module repository: load, map, write and flush."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.customers.domain import Customer
from app.modules.customers.models import CustomerModel
from app.shared.money import Email


def to_customer(row: CustomerModel) -> Customer:
    return Customer(
        id=row.id,
        name=row.name,
        email=Email(row.email),
        phone=row.phone,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class CustomerRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, customer_id: int) -> Customer | None:
        row = self.session.get(CustomerModel, customer_id)
        return to_customer(row) if row is not None else None

    def get_by_email(self, email: Email) -> Customer | None:
        row = self.session.scalar(
            select(CustomerModel).where(CustomerModel.email == email.value)
        )
        return to_customer(row) if row is not None else None

    def add(self, customer: Customer) -> None:
        row = CustomerModel(
            name=customer.name,
            email=customer.email.value,
            phone=customer.phone,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )
        self.session.add(row)
        self.session.flush()
        customer.id = row.id

    def save(self, customer: Customer) -> None:
        row = self.session.get(CustomerModel, customer.id)
        if row is None:  # pragma: no cover - callers only save loaded entities
            raise LookupError(f"Customer {customer.id} is not persisted")
        row.name = customer.name
        row.email = customer.email.value
        row.phone = customer.phone
        row.updated_at = customer.updated_at
        self.session.flush()
