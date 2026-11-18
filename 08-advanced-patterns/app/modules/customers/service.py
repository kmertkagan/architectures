"""Customers module service.

The service is the module's implementation of its public contract. It never
commits: the request-scoped transaction in the composition root is the single
commit point for every module that participates in one request.
"""

from __future__ import annotations

from app.modules.customers.contract import CustomerSnapshot, Customers
from app.modules.customers.domain import Customer
from app.modules.customers.repository import CustomerRepository
from app.shared.clock import Clock
from app.shared.errors import ConflictError, NotFoundError
from app.shared.money import Email
from app.shared.updates import UNSET, UnsetType


class CustomerService(Customers):
    def __init__(self, repository: CustomerRepository, clock: Clock) -> None:
        self.repository = repository
        self.clock = clock

    def create(
        self,
        *,
        name: str,
        email: str,
        phone: str | None = None,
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
            name=name,
            email=address,
            phone=phone,
            now=self.clock.now(),
        )
        self.repository.add(customer)
        return self._snapshot(customer)

    def get(self, customer_id: int) -> CustomerSnapshot:
        customer = self.repository.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return self._snapshot(customer)

    def find(self, customer_id: int) -> CustomerSnapshot | None:
        customer = self.repository.get(customer_id)
        return self._snapshot(customer) if customer is not None else None

    def update(
        self,
        customer_id: int,
        *,
        name: str | UnsetType = UNSET,
        email: str | UnsetType = UNSET,
        phone: str | None | UnsetType = UNSET,
    ) -> CustomerSnapshot:
        customer = self.repository.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)

        now = self.clock.now()
        if not isinstance(name, UnsetType):
            customer.rename(name, now)

        if not isinstance(email, UnsetType):
            address = Email(email)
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

        if not isinstance(phone, UnsetType):
            customer.change_phone(phone, now)

        self.repository.save(customer)
        return self._snapshot(customer)

    @staticmethod
    def _snapshot(customer: Customer) -> CustomerSnapshot:
        if (
            customer.id is None
            or customer.created_at is None
            or customer.updated_at is None
        ):  # pragma: no cover - persisted entities always have these
            raise ValueError("Cannot snapshot an unsaved customer")
        return CustomerSnapshot(
            id=customer.id,
            name=customer.name,
            email=customer.email.value,
            phone=customer.phone,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )
