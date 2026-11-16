"""Customers module tests through its public contract."""

from __future__ import annotations

import pytest

from app.shared.errors import ConflictError, NotFoundError
from app.shared.updates import UNSET


def test_create_and_get_customer(scope) -> None:
    created = scope.customers.create(
        name="  Ada Lovelace ", email=" ADA@example.com ", phone="555"
    )

    assert created.id is not None
    assert created.name == "Ada Lovelace"
    assert created.email == "ada@example.com"
    assert created.phone == "555"

    loaded = scope.customers.get(created.id)
    assert loaded == created
    assert scope.customers.find(created.id) == created


def test_duplicate_email_is_case_insensitive(scope) -> None:
    scope.customers.create(name="Ada", email="ada@example.com")
    with pytest.raises(ConflictError) as error:
        scope.customers.create(name="Grace", email="ADA@example.com")
    assert error.value.details["reason"] == "email_already_exists"


def test_missing_customer_raises_not_found(scope) -> None:
    with pytest.raises(NotFoundError):
        scope.customers.get(999)
    assert scope.customers.find(999) is None


def test_partial_update_only_changes_sent_fields(scope) -> None:
    customer = scope.customers.create(
        name="Ada", email="ada@example.com", phone="555"
    )

    updated = scope.customers.update(customer.id, name="Grace")

    assert updated.name == "Grace"
    assert updated.email == "ada@example.com"
    assert updated.phone == "555"


def test_update_can_clear_phone_and_change_email(scope) -> None:
    customer = scope.customers.create(
        name="Ada", email="ada@example.com", phone="555"
    )
    updated = scope.customers.update(
        customer.id, email="new@example.com", phone=None
    )
    assert updated.email == "new@example.com"
    assert updated.phone is None


def test_update_rejects_email_owned_by_another_customer(scope) -> None:
    first = scope.customers.create(name="Ada", email="ada@example.com")
    scope.customers.create(name="Grace", email="grace@example.com")

    with pytest.raises(ConflictError):
        scope.customers.update(first.id, email="grace@example.com")


def test_update_missing_customer_raises_not_found(scope) -> None:
    with pytest.raises(NotFoundError):
        scope.customers.update(999, name="Nobody")


def test_unset_fields_are_left_alone(scope) -> None:
    customer = scope.customers.create(name="Ada", email="ada@example.com")
    updated = scope.customers.update(customer.id, name=UNSET, email=UNSET)
    assert updated.name == "Ada"
    assert updated.email == "ada@example.com"


def test_service_satisfies_its_contract(scope) -> None:
    from app.modules.customers.contract import Customers

    assert isinstance(scope.customers, Customers)
