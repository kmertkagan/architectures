"""Customer service tests against a real (in-memory) database."""

import pytest
from pydantic import ValidationError

from app.schemas.customer import CustomerCreate, CustomerUpdate
from app.services.exceptions import ConflictError, NotFoundError


def test_create_normalizes_email_and_creates_a_cart(
    customer_service, cart_service
) -> None:
    customer = customer_service.create(
        CustomerCreate(name="Ada Lovelace", email="Ada@Example.COM")
    )

    assert customer.email == "ada@example.com"
    cart = cart_service.get(customer.id)
    assert cart.customer_id == customer.id
    assert len(cart.items) == 0


def test_duplicate_email_is_a_conflict(customer_service) -> None:
    customer_service.create(CustomerCreate(name="Ada", email="ada@example.com"))

    with pytest.raises(ConflictError) as exc_info:
        customer_service.create(
            CustomerCreate(name="Another Ada", email="ADA@example.com")
        )

    assert exc_info.value.details["reason"] == "email_already_exists"


def test_get_missing_customer_raises_not_found(customer_service) -> None:
    with pytest.raises(NotFoundError):
        customer_service.get(999)


def test_partial_update_changes_only_sent_fields(customer_service) -> None:
    customer = customer_service.create(
        CustomerCreate(name="Ada", email="ada@example.com", phone="555-0100")
    )

    updated = customer_service.update(customer.id, CustomerUpdate(name="Ada Byron"))

    assert updated.name == "Ada Byron"
    assert updated.email == "ada@example.com"
    assert updated.phone == "555-0100"


def test_phone_can_be_cleared_with_explicit_null(customer_service) -> None:
    customer = customer_service.create(
        CustomerCreate(name="Ada", email="ada@example.com", phone="555-0100")
    )

    updated = customer_service.update(customer.id, CustomerUpdate(phone=None))

    assert updated.phone is None


def test_update_email_must_remain_unique(customer_service) -> None:
    first = customer_service.create(
        CustomerCreate(name="Ada", email="ada@example.com")
    )
    customer_service.create(CustomerCreate(name="Grace", email="grace@example.com"))

    with pytest.raises(ConflictError):
        customer_service.update(first.id, CustomerUpdate(email="grace@example.com"))


def test_update_email_is_normalized(customer_service) -> None:
    customer = customer_service.create(
        CustomerCreate(name="Ada", email="ada@example.com")
    )

    updated = customer_service.update(
        customer.id, CustomerUpdate(email="ADA.BYRON@Example.com")
    )

    assert updated.email == "ada.byron@example.com"


def test_empty_patch_is_rejected_by_the_schema() -> None:
    with pytest.raises(ValidationError):
        CustomerUpdate()
