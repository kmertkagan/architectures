"""Durable checkout saga tests.

Every test drives the saga with the same services/repositories that
``application.scope()`` wires, and checks the durable rows in ``saga_instances``
plus the resulting order, payment, stock and event state.
"""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.composition import build_application
from app.config import Settings
from app.main import create_app
from app.messaging.events import EventCollector, OrderPlaced
from app.modules.ordering.contract import OrderStatus, PaymentStatus
from app.modules.ordering.repository import (
    CartRepository,
    OrderRepository,
    PaymentRepository,
)
from app.saga.models import SagaInstanceModel, SagaStatus
from app.saga.orchestrator import CheckoutSaga, SagaPaused
from app.saga.repository import SagaRepository
from tests.fakes import FakePaymentGateway
from tests.helpers import add_cart_item, checkout, create_customer, create_product

CARD = "4242424242424242"
DECLINED_CARD = "4242424242420002"


class ExplodingGateway(FakePaymentGateway):
    """A gateway that dies after stock has already been reserved."""

    def charge(
        self,
        *,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ):
        raise RuntimeError("gateway exploded")


@pytest.fixture()
def saga_env(application, scope, clock, fake_gateway):
    customer = scope.customers.create(name="Ada Lovelace", email="ada@example.com")
    product = scope.catalog.create_product(
        name="Mechanical Keyboard",
        description="A noisy keyboard",
        price=Decimal("25.00"),
        stock_quantity=10,
    )
    scope.ordering.add_cart_item(customer.id, product.id, 2)
    scope.session.commit()

    sagas = SagaRepository(scope.session)

    def build(*, pause_after=None, gateway=None, collector=None) -> CheckoutSaga:
        return CheckoutSaga(
            session=scope.session,
            sagas=sagas,
            customers=scope.customers,
            catalog=scope.catalog,
            carts=CartRepository(scope.session),
            orders=OrderRepository(scope.session),
            payments=PaymentRepository(scope.session),
            events=collector if collector is not None else scope.events,
            gateway=gateway if gateway is not None else fake_gateway,
            clock=clock,
            pause_after=pause_after,
        )

    return SimpleNamespace(
        scope=scope,
        sagas=sagas,
        customer=customer,
        product=product,
        gateway=fake_gateway,
        build=build,
    )


def _latest_saga(scope) -> SagaInstanceModel:
    instance = scope.session.scalar(
        select(SagaInstanceModel).order_by(SagaInstanceModel.id.desc())
    )
    assert instance is not None
    return instance


def _steps(instance: SagaInstanceModel) -> dict:
    return json.loads(instance.payload_json)["steps"]


def _placed_events(collector: EventCollector) -> list[OrderPlaced]:
    return [event for event in collector.pending if isinstance(event, OrderPlaced)]


def _pause_at_charge(saga_env) -> str:
    saga = saga_env.build(pause_after="CHARGE_PAYMENT")
    with pytest.raises(SagaPaused) as exc_info:
        saga.execute(
            saga_env.customer.id, card_number=CARD, card_holder="Ada Lovelace"
        )
    assert exc_info.value.step == "CHARGE_PAYMENT"
    return exc_info.value.saga_id


def test_happy_path_records_every_step_and_emits_one_event(saga_env) -> None:
    saga = saga_env.build()

    result = saga.execute(
        saga_env.customer.id, card_number=CARD, card_holder="Ada Lovelace"
    )

    assert result.declined is False
    instance = _latest_saga(saga_env.scope)
    assert instance.status == SagaStatus.COMPLETED.value
    assert instance.current_step == "CONFIRM_ORDER"
    assert instance.order_id == result.order.id
    assert instance.completed_at is not None
    assert instance.failure_reason is None

    steps = _steps(instance)
    assert steps["RESERVE_STOCK"]["reserved"] is True
    assert steps["CREATE_ORDER"]["order_created"] is True
    assert steps["CREATE_ORDER"]["order_id"] == result.order.id
    assert steps["CHARGE_PAYMENT"]["charged"] is True
    assert steps["CHARGE_PAYMENT"]["success"] is True
    assert steps["CONFIRM_ORDER"]["confirmed"] is True

    # No card data is persisted anywhere in the durable payload.
    assert CARD not in instance.payload_json

    order = saga_env.scope.ordering.get_order(result.order.id)
    assert order.status == OrderStatus.CONFIRMED
    assert order.payment is not None
    assert order.payment.status == PaymentStatus.SUCCESS

    assert (
        saga_env.scope.catalog.get_product(saga_env.product.id).stock_quantity == 8
    )
    assert saga_env.scope.ordering.get_cart(saga_env.customer.id).items == []

    placed = _placed_events(saga_env.scope.events)
    assert len(placed) == 1
    assert placed[0].order_id == result.order.id
    assert placed[0].amount_cents == 5000


def test_declined_card_compensates_and_preserves_the_cart(saga_env) -> None:
    saga = saga_env.build()

    result = saga.execute(
        saga_env.customer.id,
        card_number=DECLINED_CARD,
        card_holder="Ada Lovelace",
    )

    assert result.declined is True
    assert result.reason == "card_declined"

    order = saga_env.scope.ordering.get_order(result.order.id)
    assert order.status == OrderStatus.PAYMENT_FAILED
    assert order.payment is not None
    assert order.payment.status == PaymentStatus.FAILED
    assert order.payment.failure_reason == "card_declined"

    assert (
        saga_env.scope.catalog.get_product(saga_env.product.id).stock_quantity == 10
    )
    cart_items = saga_env.scope.ordering.get_cart(saga_env.customer.id).items
    assert sum(item.quantity for item in cart_items) == 2

    instance = _latest_saga(saga_env.scope)
    assert instance.status == SagaStatus.COMPENSATED.value
    assert instance.failure_reason == "card_declined"
    assert _steps(instance)["RESERVE_STOCK"]["released"] is True
    assert _steps(instance)["CHARGE_PAYMENT"]["success"] is False
    assert _placed_events(saga_env.scope.events) == []


def test_pause_after_charge_is_resumed_without_recharging(saga_env) -> None:
    saga_id = _pause_at_charge(saga_env)

    paused = saga_env.sagas.get(saga_id)
    assert paused is not None
    assert paused.status == SagaStatus.PAUSED.value
    assert paused.current_step == "CHARGE_PAYMENT"
    assert _steps(paused)["CHARGE_PAYMENT"]["charged"] is True
    assert (
        saga_env.scope.catalog.get_product(saga_env.product.id).stock_quantity == 8
    )

    collector = EventCollector()
    recoverer = saga_env.build(collector=collector)

    assert recoverer.recover(saga_id) is True
    assert saga_env.sagas.get(saga_id).status == SagaStatus.COMPLETED.value
    order_id = paused.order_id
    assert order_id is not None
    order = saga_env.scope.ordering.get_order(order_id)
    assert order.status == OrderStatus.CONFIRMED
    assert order.payment is not None
    assert order.payment.status == PaymentStatus.SUCCESS

    placed = _placed_events(collector)
    assert len(placed) == 1
    assert placed[0].order_id == order_id
    assert len(saga_env.gateway.charges) == 1


def test_recover_is_idempotent(saga_env) -> None:
    saga_id = _pause_at_charge(saga_env)
    collector = EventCollector()
    recoverer = saga_env.build(collector=collector)

    assert recoverer.recover(saga_id) is True
    first_events = tuple(collector.pending)
    first_order = saga_env.scope.ordering.get_order(
        saga_env.sagas.get(saga_id).order_id
    )

    assert recoverer.recover(saga_id) is False
    assert recoverer.recover_all() == 0

    assert collector.pending == first_events
    assert len(_placed_events(collector)) == 1
    second_order = saga_env.scope.ordering.get_order(
        saga_env.sagas.get(saga_id).order_id
    )
    assert second_order.status == first_order.status == OrderStatus.CONFIRMED
    assert second_order.updated_at == first_order.updated_at
    assert len(saga_env.gateway.charges) == 1


def test_paused_checkout_returns_503_and_is_recovered_over_http(
    engine, session_factory, clock, fake_gateway
) -> None:
    """A simulated crash is visible to HTTP clients and recoverable later."""

    settings = Settings(saga_pause_after="CHARGE_PAYMENT")
    application = build_application(
        settings,
        engine=engine,
        session_factory=session_factory,
        gateway=fake_gateway,
        clock=clock,
    )
    http_app = create_app(application=application, init_database_on_startup=False)

    with TestClient(http_app, raise_server_exceptions=False) as client:
        customer = create_customer(client)
        product = create_product(client, stock_quantity=5)
        add_cart_item(client, customer["id"], product["id"], 2)

        response = checkout(client, customer["id"])

        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "saga_paused"
        saga_id = error["details"]["saga_id"]
        assert error["details"]["step"] == "CHARGE_PAYMENT"
        assert (
            client.get(
                f"/api/v1/customers/{customer['id']}/notifications"
            ).json()["total"]
            == 0
        )

    # A separate process would read only the saga row: that is the recovery CLI.
    with application.new_session() as session:
        saga = SagaRepository(session).get(saga_id)
        assert saga is not None
        assert saga.status == SagaStatus.PAUSED.value
        order_id = saga.order_id
        assert order_id is not None

    assert application.recover_sagas() == 1

    scope = application.scope()
    try:
        assert scope.ordering.get_order(order_id).status == OrderStatus.CONFIRMED
        assert (
            scope.notifications.list_for_customer(
                customer["id"], limit=10, offset=0
            ).total
            == 1
        )
    finally:
        scope.close()


def test_gateway_exception_after_reservation_compensates(saga_env) -> None:
    saga = saga_env.build(gateway=ExplodingGateway())

    with pytest.raises(RuntimeError, match="gateway exploded"):
        saga.execute(
            saga_env.customer.id, card_number=CARD, card_holder="Ada Lovelace"
        )

    instance = _latest_saga(saga_env.scope)
    assert instance.status in {
        SagaStatus.COMPENSATED.value,
        SagaStatus.FAILED.value,
    }
    assert _steps(instance)["RESERVE_STOCK"]["released"] is True
    assert (
        saga_env.scope.catalog.get_product(saga_env.product.id).stock_quantity == 10
    )

    assert saga_env.scope.ordering.get_order(instance.order_id).payment.status == (
        PaymentStatus.FAILED
    )
    assert _placed_events(saga_env.scope.events) == []
