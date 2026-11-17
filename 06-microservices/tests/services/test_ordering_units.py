"""Unit tests for the value object, domain rules and HTTP adapters.

The API tests already cover the happy paths. These tests pin the small pieces
that are easy to break silently: exact money arithmetic, order transitions and
the mapping from an upstream status code to an application error.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest

from ordering_service.domain import (
    Cart,
    Order,
    OrderLineInput,
    OrderStatus,
    allowed_targets,
    can_transition,
)
from ordering_service.errors import (
    BusinessRuleViolation,
    NotFoundError,
    RemoteUnavailableError,
    ValidationError,
)
from ordering_service.http_clients import (
    HttpCatalog,
    HttpCustomers,
    HttpNotifications,
    HttpPayments,
)
from ordering_service.remotes import PaymentStatus
from ordering_service.values import Money

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)


# --- value object ----------------------------------------------------------


def test_money_is_exact_and_adds_in_cents() -> None:
    price = Money.from_cents(12990)
    assert price.amount == Decimal("129.90")
    assert str(price) == "129.90"
    assert (price + price).cents == 25980
    assert (price * 3).cents == 38970
    assert Money.zero().cents == 0


def test_money_rejects_negative_and_non_integer_values() -> None:
    with pytest.raises(ValidationError):
        Money(-1)
    with pytest.raises(ValidationError):
        Money(1.5)  # type: ignore[arg-type]


# --- order rules -----------------------------------------------------------


def _order() -> Order:
    return Order.create(
        customer_id=1,
        lines=[
            OrderLineInput(
                product_id=1,
                product_name="Keyboard",
                unit_price_cents=12990,
                quantity=2,
            )
        ],
        now=NOW,
    )


def test_order_create_snapshots_lines_and_totals() -> None:
    order = _order()

    assert order.status == OrderStatus.PENDING
    assert order.total.cents == 25980
    assert order.items[0].product_name == "Keyboard"
    assert order.items[0].line_total.cents == 25980


def test_status_transition_table_is_small_and_explicit() -> None:
    assert can_transition(OrderStatus.CONFIRMED, OrderStatus.SHIPPED)
    assert can_transition(OrderStatus.SHIPPED, OrderStatus.DELIVERED)
    assert not can_transition(OrderStatus.PENDING, OrderStatus.SHIPPED)
    assert allowed_targets(OrderStatus.CONFIRMED) == ["SHIPPED"]
    assert allowed_targets(OrderStatus.DELIVERED) == []


def test_invalid_transition_names_the_current_status() -> None:
    order = _order()

    with pytest.raises(BusinessRuleViolation) as caught:
        order.transition_to(OrderStatus.DELIVERED, NOW)

    assert caught.value.details["current_status"] == "PENDING"
    assert caught.value.details["target_status"] == "DELIVERED"


def test_cancel_requires_confirmed_and_records_the_time() -> None:
    order = _order()
    with pytest.raises(BusinessRuleViolation) as pending:
        order.cancel(NOW)
    assert pending.value.details["reason"] == "invalid_transition"

    order.mark_confirmed(NOW)
    order.cancel(NOW)
    assert order.status == OrderStatus.CANCELLED
    assert order.cancelled_at == NOW

    with pytest.raises(BusinessRuleViolation) as again:
        order.cancel(NOW)
    assert again.value.details["reason"] == "already_cancelled"


def test_cart_merges_duplicates_and_rejects_bad_quantity() -> None:
    cart = Cart(id=1, customer_id=1)
    cart.add_item(1, 2, NOW)
    cart.add_item(1, 3, NOW)

    assert len(cart.items) == 1
    assert cart.items[0].quantity == 5

    cart.change_quantity(1, 1, NOW)
    assert cart.items[0].quantity == 1

    with pytest.raises(BusinessRuleViolation):
        cart.change_quantity(99, 1, NOW)

    cart.clear(NOW)
    assert cart.items == []

    with pytest.raises(ValidationError):
        cart.add_item(1, 0, NOW)


# --- HTTP adapters ---------------------------------------------------------


def _transport(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def test_customers_adapter_reads_the_projection() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/api/v1/customers/7"
        return httpx.Response(
            200,
            json={"id": 7, "name": "Ada", "email": "ada@example.com"},
        )

    port = HttpCustomers("http://service.test", 5, _transport(handler))
    customer = port.get(7)

    assert customer.name == "Ada"
    assert customer.email == "ada@example.com"
    port.close()


def test_catalog_adapter_converts_decimal_price_and_reserves() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/internal/products/3/reserve":
            assert request.content == b'{"quantity":2}'
            return httpx.Response(200, json={"reserved": True})
        return httpx.Response(
            200,
            json={
                "id": 3,
                "name": "Mouse",
                "price": "49.90",
                "stock_quantity": 8,
                "is_active": True,
            },
        )

    port = HttpCatalog("http://service.test", 5, _transport(handler))
    product = port.get_product(3)
    reserved = port.reserve(3, 2)

    assert product.price_cents == 4990
    assert reserved is True
    assert seen == [
        "/api/v1/products/3",
        "/internal/products/3/reserve",
    ]
    port.close()


def test_payments_adapter_maps_the_provider_payload() -> None:
    body = {
        "order_id": 12,
        "status": "SUCCESS",
        "provider": "simulated",
        "provider_reference": "SIM-000012",
        "failure_reason": None,
        "amount": "259.80",
        "created_at": "2026-01-15T12:00:00+00:00",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/internal/payments/charge"
        return httpx.Response(200, json=body)

    port = HttpPayments("http://service.test", 5, _transport(handler))
    payment = port.charge(
        order_id=12,
        amount_cents=25980,
        card_number="4242424242424242",
        card_holder="Ada",
        order_reference="ORDER-12",
    )

    assert payment.status is PaymentStatus.SUCCESS
    assert payment.amount_cents == 25980
    assert payment.created_at == NOW
    port.close()


def test_upstream_404_becomes_a_not_found_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={
                "error": {
                    "code": "not_found",
                    "message": "Product 9 was not found",
                    "details": {"resource": "product", "id": 9},
                }
            },
        )

    port = HttpCatalog("http://service.test", 5, _transport(handler))

    with pytest.raises(NotFoundError) as caught:
        port.get_product(9)

    assert caught.value.details == {"resource": "product", "id": 9}
    port.close()


def test_upstream_500_becomes_unavailable_with_the_upstream_message() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500, json={"error": {"code": "boom", "message": "database down"}}
        )

    port = HttpCustomers("http://service.test", 5, _transport(handler))

    with pytest.raises(RemoteUnavailableError) as caught:
        port.get(1)

    assert "database down" in caught.value.message
    port.close()


def test_connection_failure_becomes_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    port = HttpPayments("http://service.test", 5, _transport(handler))

    with pytest.raises(RemoteUnavailableError):
        port.get(1)

    port.close()


def test_notification_adapter_posts_a_self_contained_message() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/internal/notifications/order-cancelled"
        assert b'"order_id":5' in request.content
        assert b'"recipient":"ada@example.com"' in request.content
        return httpx.Response(201, json={"id": 1})

    port = HttpNotifications("http://service.test", 5, _transport(handler))
    port.order_cancelled(
        order_id=5,
        customer_id=1,
        customer_name="Ada",
        recipient="ada@example.com",
        amount_cents=100,
    )
    port.close()


def test_release_accepts_an_empty_204_response() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(204)

    port = HttpCatalog("http://service.test", 5, _transport(handler))
    port.release(1, 1)
    port.close()
