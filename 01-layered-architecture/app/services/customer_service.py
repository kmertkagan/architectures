"""Customer use cases."""

from sqlalchemy.orm import Session

from app.models.cart import Cart
from app.models.customer import Customer
from app.repositories.customer_repository import CustomerRepository
from app.schemas.customer import CustomerCreate, CustomerUpdate
from app.services.exceptions import ConflictError, NotFoundError


class CustomerService:
    def __init__(self, db: Session, customers: CustomerRepository) -> None:
        self.db = db
        self.customers = customers

    def create(self, payload: CustomerCreate) -> Customer:
        email = payload.email.lower()
        if self.customers.get_by_email(email) is not None:
            raise ConflictError(
                "A customer with this email already exists",
                details={"reason": "email_already_exists", "email": email},
            )

        customer = Customer(
            name=payload.name,
            email=email,
            phone=payload.phone or None,
            cart=Cart(),
        )
        self.customers.add(customer)
        self.db.commit()
        return customer

    def get(self, customer_id: int) -> Customer:
        customer = self.customers.get(customer_id)
        if customer is None:
            raise NotFoundError.for_resource("customer", customer_id)
        return customer

    def update(self, customer_id: int, payload: CustomerUpdate) -> Customer:
        customer = self.get(customer_id)
        changes = payload.model_dump(exclude_unset=True)

        if "email" in changes:
            email = str(changes["email"]).lower()
            existing = self.customers.get_by_email(email)
            if existing is not None and existing.id != customer.id:
                raise ConflictError(
                    "A customer with this email already exists",
                    details={"reason": "email_already_exists", "email": email},
                )
            changes["email"] = email

        if "phone" in changes:
            changes["phone"] = changes["phone"] or None

        for field, value in changes.items():
            setattr(customer, field, value)

        self.db.commit()
        return customer
