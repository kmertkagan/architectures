"""Customer use cases on in-memory fakes; no database or web server."""

import pytest

from app.core.application.commands import CreateCustomer, UpdateCustomer, UNSET
from app.core.application.exceptions import ConflictError, NotFoundError


def _create(customer_uc, email: str = "buyer@example.com"):
    return customer_uc.create.execute(
        CreateCustomer(name="Buyer", email=email, phone="555-0100")
    )


def test_create_customer_normalises_email_and_creates_a_cart(
    customer_uc, fake_uow
) -> None:
    customer = _create(customer_uc, email="Buyer@Example.COM")

    assert customer.id == 1
    assert customer.email.value == "buyer@example.com"

    cart = fake_uow.carts.get_by_customer(customer.id)
    assert cart is not None
    assert cart.items == []


def test_duplicate_email_is_rejected_case_insensitively(customer_uc) -> None:
    _create(customer_uc)

    with pytest.raises(ConflictError) as exc_info:
        _create(customer_uc, email="BUYER@example.com")

    assert (exc_info.value.details or {})["reason"] == "email_already_exists"


def test_get_customer_and_missing(customer_uc) -> None:
    customer = _create(customer_uc)

    assert customer_uc.get.execute(customer.id).email.value == "buyer@example.com"
    with pytest.raises(NotFoundError):
        customer_uc.get.execute(999)


def test_update_name_and_clear_phone(customer_uc) -> None:
    customer = _create(customer_uc)

    updated = customer_uc.update.execute(
        UpdateCustomer(customer_id=customer.id, name="Ada Byron", phone=None)
    )

    assert updated.name == "Ada Byron"
    assert updated.phone is None
    assert updated.email.value == "buyer@example.com"


def test_update_keeps_unsent_fields(customer_uc) -> None:
    customer = _create(customer_uc)

    updated = customer_uc.update.execute(
        UpdateCustomer(customer_id=customer.id, name="Renamed")
    )

    assert updated.name == "Renamed"
    assert updated.phone == "555-0100"
    assert updated.email.value == "buyer@example.com"


def test_update_cannot_take_another_customers_email(customer_uc) -> None:
    first = _create(customer_uc)
    _create(customer_uc, email="grace@example.com")

    with pytest.raises(ConflictError):
        customer_uc.update.execute(
            UpdateCustomer(
                customer_id=first.id,
                email="grace@example.com",
                name=UNSET,
            )
        )


def test_updating_the_same_email_is_allowed(customer_uc) -> None:
    customer = _create(customer_uc)

    updated = customer_uc.update.execute(
        UpdateCustomer(customer_id=customer.id, email="BUYER@example.com")
    )

    assert updated.email.value == "buyer@example.com"
