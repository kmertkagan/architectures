"""Customer entity tests."""

from __future__ import annotations

import pytest

from app.modules.customers.domain import Customer
from app.shared.errors import ValidationError
from app.shared.money import Email
from tests.fakes import NOW


def _customer(name: str = "Ada Lovelace") -> Customer:
    return Customer.create(
        name=name, email=Email("ada@example.com"), phone=None, now=NOW
    )


def test_create_trims_name_and_keeps_normalised_email() -> None:
    customer = _customer("  Ada Lovelace  ")
    assert customer.name == "Ada Lovelace"
    assert customer.email.value == "ada@example.com"
    assert customer.phone is None
    assert customer.created_at == NOW
    assert customer.updated_at == NOW


def test_create_rejects_short_name() -> None:
    with pytest.raises(ValidationError):
        _customer("A")


def test_rename_changes_name_and_timestamp() -> None:
    customer = _customer()
    later = NOW.replace(year=2027)
    customer.rename("Grace Hopper", later)
    assert customer.name == "Grace Hopper"
    assert customer.updated_at == later


def test_rename_rejects_short_name() -> None:
    customer = _customer()
    with pytest.raises(ValidationError):
        customer.rename(" ", NOW)


def test_change_email_and_phone() -> None:
    customer = _customer()
    customer.change_email(Email("GRACE@example.com"), NOW)
    customer.change_phone("555-0100", NOW)
    assert customer.email.value == "grace@example.com"
    assert customer.phone == "555-0100"
    customer.change_phone("", NOW)
    assert customer.phone is None
