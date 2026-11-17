"""Projection, consistency and recovery tests.

These tests make the CQRS trade-off explicit: a committed write is not the same
thing as a visible read, and the read model must always be rebuildable from the
write model alone.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import create_app
from app.projections import Projector, collect_rebuild_events
from app.read.models import (
    ReadCartViewModel,
    ReadCustomerModel,
    ReadOrderViewModel,
    ReadProductModel,
)
from app.schema import drop_read_schema
from app.shared.errors import NotFoundError
from app.write.events import Aggregate, ProjectionEvent
from app.write.models import CustomerModel, ProductModel
from tests.fakes import FailingProjector
from tests.helpers import add_cart_item, checkout, create_customer, create_product


def _seed_customer_and_product(command_scope):
    customer = command_scope.commands.create_customer(
        name="Ada Lovelace", email="ada@example.com"
    )
    command_scope.commit_and_project()
    product = command_scope.commands.create_product(
        name="Keyboard",
        description=None,
        price=Decimal("10.00"),
        stock_quantity=10,
    )
    command_scope.commit_and_project()
    return customer, product


def test_projector_creates_all_five_view_types(command_scope, read_db):
    customer, product = _seed_customer_and_product(command_scope)
    command_scope.commands.add_cart_item(customer.id, product.id, 2)
    command_scope.commit_and_project()
    order = command_scope.commands.checkout(
        customer.id, card_number="4242424242424242", card_holder="Ada Lovelace"
    ).order
    command_scope.commit_and_project()

    assert read_db.get(ReadCustomerModel, customer.id) is not None
    assert read_db.get(ReadProductModel, product.id) is not None
    assert read_db.get(ReadCartViewModel, customer.id) is not None
    assert read_db.get(ReadOrderViewModel, order.id) is not None
    assert read_db.scalar(select(func.count()).select_from(ReadProductModel)) == 1


def test_product_change_fans_out_to_every_affected_cart(command_scope, read_db):
    first, _ = _seed_customer_and_product(command_scope)
    second = command_scope.commands.create_customer(
        name="Grace Hopper", email="grace@example.com"
    )
    command_scope.commit_and_project()
    untouched = command_scope.commands.create_customer(
        name="Alan Turing", email="alan@example.com"
    )
    command_scope.commit_and_project()

    product_id = 1
    command_scope.commands.add_cart_item(first.id, product_id, 2)
    command_scope.commit_and_project()
    command_scope.commands.add_cart_item(second.id, product_id, 1)
    command_scope.commit_and_project()

    command_scope.commands.update_product(product_id, price=Decimal("12.50"))
    command_scope.commit_and_project()

    # The PRODUCT event fans out to CART events for both owners, so their
    # denormalized totals are recomputed without either cart being touched.
    assert read_db.get(ReadProductModel, product_id).price_cents == 1250
    assert read_db.get(ReadCartViewModel, first.id).total_cents == 2500
    assert read_db.get(ReadCartViewModel, second.id).total_cents == 1250
    assert read_db.get(ReadCartViewModel, untouched.id).total_cents == 0


def test_projector_deletes_a_view_when_its_write_row_is_gone(
    command_scope, write_db, read_db
):
    product = command_scope.commands.create_product(
        name="Disposable",
        description=None,
        price=Decimal("1.00"),
        stock_quantity=1,
    )
    command_scope.commit_and_project()
    assert read_db.get(ReadProductModel, product.id) is not None

    write_db.delete(write_db.get(ProductModel, product.id))
    write_db.commit()
    projector = Projector(
        command_scope.projector._write_session_factory,
        command_scope.projector._read_session_factory,
    )
    projector.apply([ProjectionEvent(Aggregate.PRODUCT, product.id)])

    read_db.expire_all()
    assert read_db.get(ReadProductModel, product.id) is None


def test_projection_events_are_deduplicated_within_a_batch(
    command_scope, read_db
):
    customer, product = _seed_customer_and_product(command_scope)
    projector = Projector(
        command_scope.projector._write_session_factory,
        command_scope.projector._read_session_factory,
    )
    projector.apply(
        [
            ProjectionEvent(Aggregate.PRODUCT, product.id),
            ProjectionEvent(Aggregate.PRODUCT, product.id),
            ProjectionEvent(Aggregate.CART, customer.id),
        ]
    )

    assert read_db.get(ReadProductModel, product.id).name == "Keyboard"
    assert read_db.get(ReadCartViewModel, customer.id) is not None


def test_disabling_projections_produces_stale_reads_then_rebuild_repairs_them(
    make_application,
):
    application = make_application(projections_enabled=False)
    write_scope = application.commands()
    try:
        customer = write_scope.commands.create_customer(
            name="Ada Lovelace", email="ada@example.com"
        )
        write_scope.commit_and_project()
    finally:
        write_scope.close()

    read_scope = application.queries()
    try:
        with pytest.raises(NotFoundError):
            read_scope.queries.get_customer(customer.id)
    finally:
        read_scope.close()

    rebuilt = application.rebuild_read_model()
    assert rebuilt >= 2  # the customer and its eagerly created cart

    read_scope = application.queries()
    try:
        assert read_scope.queries.get_customer(customer.id).email == "ada@example.com"
        assert read_scope.queries.get_cart(customer.id).items == []
    finally:
        read_scope.close()


def test_rebuild_is_idempotent(client, application, read_db):
    customer = create_customer(client)
    product = create_product(client)
    add_cart_item(client, customer["id"], product["id"], 2)
    checkout(client, customer["id"])

    first_count = application.rebuild_read_model()
    first_total = read_db.scalar(select(func.count()).select_from(ReadOrderViewModel))
    second_count = application.rebuild_read_model()
    second_total = read_db.scalar(select(func.count()).select_from(ReadOrderViewModel))

    assert first_count == second_count
    assert first_total == second_total == 1
    # Checkout cleared the cart, and the rebuild reflects that committed fact.
    assert read_db.get(ReadCartViewModel, customer["id"]).total_cents == 0
    assert read_db.get(ReadOrderViewModel, 1).total_cents == 25980


def test_rebuild_recreates_a_dropped_read_schema(client, application, read_engine, read_db):
    customer = create_customer(client)
    create_product(client)
    drop_read_schema(read_engine)

    with pytest.raises(Exception):
        read_db.scalar(select(func.count()).select_from(ReadCustomerModel))
    read_db.rollback()

    application.rebuild_read_model()
    assert read_db.get(ReadCustomerModel, customer["id"]) is not None


def test_collect_rebuild_events_returns_every_aggregate(application):
    # The application sees the rows committed by the HTTP client.
    client = TestClient(
        create_app(application=application, init_database_on_startup=False)
    )
    customer = create_customer(client)
    product = create_product(client, stock_quantity=20)
    add_cart_item(client, customer["id"], product["id"], 1)
    order = checkout(client, customer["id"]).json()

    events = [
        (event.aggregate, event.key)
        for event in collect_rebuild_events(application._write_session_factory)
    ]

    assert (Aggregate.CUSTOMER, customer["id"]) in events
    assert (Aggregate.PRODUCT, product["id"]) in events
    assert (Aggregate.CART, customer["id"]) in events
    assert (Aggregate.ORDER, order["id"]) in events
    assert (Aggregate.NOTIFICATION, 1) in events
    assert len(events) == 5


def test_projection_failure_returns_503_but_the_write_is_durable(
    make_application, write_db, read_session_factory
):
    failing = FailingProjector()
    application = make_application(projector=failing)
    client = TestClient(
        create_app(application=application, init_database_on_startup=False)
    )

    response = client.post(
        "/api/v1/customers",
        json={"name": "Ada Lovelace", "email": "ada@example.com"},
    )

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "projection_error"
    assert error["details"]["reason"] == "projection_failed"
    assert failing.batches
    assert write_db.scalar(select(func.count()).select_from(CustomerModel)) == 1
    with read_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ReadCustomerModel)) == 0

    application.rebuild_read_model()
    with read_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ReadCustomerModel)) == 1
