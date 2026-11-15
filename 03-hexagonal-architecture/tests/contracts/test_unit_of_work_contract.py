"""Contract tests: one expectation set, two real implementations.

The hexagon only works if an adapter can be swapped without the core noticing.
These tests take the same assertions and run them against:

* the real SQLAlchemy unit of work (in-memory SQLite), and
* the in-memory unit of work used by the application tests.

If the fake drifts from the adapter, this suite fails. That is the point.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.adapters.driven.database import Base, build_engine
from app.adapters.driven.persistence import models  # noqa: F401  (register mappings)
from app.adapters.driven.persistence.unit_of_work import SqlAlchemyUnitOfWork
from app.core.domain.entities.customer import Customer
from app.core.domain.entities.order import Order
from app.core.domain.entities.payment import Payment
from app.core.domain.entities.product import Product
from app.core.domain.enums import OrderStatus, PaymentStatus
from app.core.domain.value_objects import Email, Money
from app.core.ports.driven import UnitOfWork
from tests.fakes import InMemoryUnitOfWork

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _customer(email: str = "buyer@example.com") -> Customer:
    return Customer(
        id=None,
        name="Buyer",
        email=Email(email),
        phone=None,
        created_at=NOW,
        updated_at=NOW,
    )


def _product(*, stock: int = 5, price: str = "10.00", active: bool = True) -> Product:
    return Product(
        id=None,
        name="Widget",
        description=None,
        price=Money.from_amount(Decimal(price)),
        stock_quantity=stock,
        is_active=active,
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture(params=["sqlalchemy", "in_memory"])
def uow(request) -> Iterator[UnitOfWork]:
    if request.param == "sqlalchemy":
        engine = build_engine("sqlite://", poolclass=StaticPool)
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        work = SqlAlchemyUnitOfWork(factory())
        try:
            yield work
        finally:
            work.close()
            Base.metadata.drop_all(engine)
            engine.dispose()
    else:
        yield InMemoryUnitOfWork()


def test_customer_and_cart_round_trip(uow: UnitOfWork) -> None:
    customer = _customer()
    uow.customers.add(customer)
    assert customer.id is not None

    cart = uow.carts.create_for_customer(customer.id)
    assert cart.id is not None
    uow.commit()

    loaded = uow.customers.get(customer.id)
    assert loaded is not None
    assert loaded.email.value == "buyer@example.com"

    loaded_cart = uow.carts.get_by_customer(customer.id)
    assert loaded_cart is not None
    assert loaded_cart.items == []
    assert loaded_cart.total.cents == 0


def test_stock_reservation_is_atomic_and_releasable(uow: UnitOfWork) -> None:
    product = _product(stock=3)
    uow.products.add(product)
    uow.commit()

    assert uow.products.reserve_stock(product.id, 2) is True
    assert uow.products.reserve_stock(product.id, 2) is False
    uow.commit()

    reloaded = uow.products.get(product.id)
    assert reloaded is not None
    assert reloaded.stock_quantity == 1

    uow.products.release_stock(product.id, 2)
    uow.commit()
    assert uow.products.get(product.id).stock_quantity == 3


def test_inactive_products_cannot_be_reserved(uow: UnitOfWork) -> None:
    product = _product(stock=5, active=False)
    uow.products.add(product)
    uow.commit()

    assert uow.products.reserve_stock(product.id, 1) is False


def test_product_list_paginates_and_searches(uow: UnitOfWork) -> None:
    for name in ("Mechanical Keyboard", "Wireless Mouse", "USB Cable"):
        product = _product()
        product.name = name
        uow.products.add(product)
    uow.commit()

    page = uow.products.list(limit=2, offset=1)
    assert page.total == 3
    assert len(page.items) == 2

    search = uow.products.list(limit=10, offset=0, search="mouse")
    assert search.total == 1
    assert search.items[0].name == "Wireless Mouse"

    active = uow.products.list(limit=10, offset=0, is_active=False)
    assert active.total == 0


def test_order_and_payment_round_trip(uow: UnitOfWork) -> None:
    customer = _customer()
    product = _product(stock=5, price="10.00")
    uow.customers.add(customer)
    uow.products.add(product)
    uow.commit()

    order = Order.create(customer_id=customer.id, lines=[(product, 2)], now=NOW)
    uow.orders.add(order)
    assert order.id is not None

    payment = Payment.create_pending(
        order_id=order.id,
        amount=order.total,
        provider="simulated",
        now=NOW,
    )
    uow.payments.add(payment)
    order.attach_payment(payment)

    payment.mark_succeeded("SIM-CONTRACT", NOW)
    order.mark_confirmed(NOW)
    uow.orders.save(order)
    uow.payments.save(payment)
    uow.commit()

    loaded = uow.orders.get(order.id)
    assert loaded is not None
    assert loaded.status == OrderStatus.CONFIRMED
    assert loaded.total.cents == 2000
    assert loaded.items[0].product_name == "Widget"
    assert loaded.items[0].unit_price.cents == 1000
    assert loaded.payment is not None
    assert loaded.payment.status == PaymentStatus.SUCCESS
    assert loaded.payment.provider_reference == "SIM-CONTRACT"


def test_try_transition_is_compare_and_set(uow: UnitOfWork) -> None:
    customer = _customer()
    product = _product()
    uow.customers.add(customer)
    uow.products.add(product)
    uow.commit()

    order = Order.create(customer_id=customer.id, lines=[(product, 1)], now=NOW)
    order.mark_confirmed(NOW)
    uow.orders.add(order)
    uow.commit()

    assert (
        uow.orders.try_transition(
            order.id, expected=OrderStatus.CONFIRMED, target=OrderStatus.SHIPPED
        )
        is True
    )
    # The first transition already moved the order; a second attempt with the
    # same expectation must lose.
    assert (
        uow.orders.try_transition(
            order.id, expected=OrderStatus.CONFIRMED, target=OrderStatus.DELIVERED
        )
        is False
    )
    uow.commit()

    loaded = uow.orders.get(order.id)
    assert loaded is not None
    assert loaded.status == OrderStatus.SHIPPED


def test_rollback_discards_uncommitted_rows(uow: UnitOfWork) -> None:
    customer = _customer()
    uow.customers.add(customer)
    assert uow.customers.get(customer.id) is not None

    uow.rollback()

    assert uow.customers.get(customer.id) is None


def test_units_of_work_satisfy_the_same_port(uow: UnitOfWork) -> None:
    assert isinstance(uow, UnitOfWork)
