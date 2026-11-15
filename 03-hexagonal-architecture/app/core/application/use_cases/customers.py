"""Customer use cases."""

from __future__ import annotations

from app.core.application.commands import CreateCustomer, UpdateCustomer, UNSET
from app.core.application.exceptions import ConflictError, NotFoundError
from app.core.application.use_cases.base import UseCase
from app.core.domain.entities.customer import Customer
from app.core.domain.value_objects import Email


class CreateCustomerUseCase(UseCase):
    def execute(self, command: CreateCustomer) -> Customer:
        email = Email(command.email)
        if self.uow.customers.get_by_email(email) is not None:
            raise ConflictError(
                "A customer with this email already exists",
                details={"reason": "email_already_exists", "email": email.value},
            )

        now = self.clock.now()
        customer = Customer(
            id=None,
            name=command.name.strip(),
            email=email,
            phone=command.phone or None,
            created_at=now,
            updated_at=now,
        )
        self.uow.customers.add(customer)
        assert customer.id is not None
        # Every customer owns exactly one cart, so GET /cart never invents state.
        self.uow.carts.create_for_customer(customer.id)
        self.uow.commit()
        return self._reload(customer.id)

    def _reload(self, customer_id: int) -> Customer:
        customer = self.uow.customers.get(customer_id)
        if customer is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("customer", customer_id)
        return customer


class GetCustomerUseCase(UseCase):
    def execute(self, customer_id: int) -> Customer:
        customer = self.uow.customers.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return customer


class UpdateCustomerUseCase(UseCase):
    def execute(self, command: UpdateCustomer) -> Customer:
        customer = self.uow.customers.get(command.customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", command.customer_id)

        now = self.clock.now()

        if command.email is not UNSET:
            email = Email(str(command.email))
            existing = self.uow.customers.get_by_email(email)
            if existing is not None and existing.id != customer.id:
                raise ConflictError(
                    "A customer with this email already exists",
                    details={
                        "reason": "email_already_exists",
                        "email": email.value,
                    },
                )
            customer.change_email(email, now)

        if command.name is not UNSET:
            customer.rename(str(command.name), now)

        if command.phone is not UNSET:
            customer.change_phone(
                command.phone if isinstance(command.phone, str) else None, now
            )

        self.uow.customers.save(customer)
        self.uow.commit()
        return self._reload(command.customer_id)

    def _reload(self, customer_id: int) -> Customer:
        customer = self.uow.customers.get(customer_id)
        if customer is None:  # pragma: no cover - defensive
            raise NotFoundError.for_resource("customer", customer_id)
        return customer
