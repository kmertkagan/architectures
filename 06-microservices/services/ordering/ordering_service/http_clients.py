"""HTTP adapters for the ordering service's outbound ports.

Every peer is reached over HTTP. The adapters translate transport failures into
two application errors:

* ``NotFoundError`` for an upstream 404, so the gateway can keep the public
  404 contract;
* ``RemoteUnavailableError`` for everything else, which the HTTP edge maps to
  502 instead of pretending the business operation succeeded.

No retries and no circuit breaker live here. Both are deliberately named as
gaps in the Phase 6 documentation.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any

import httpx

from ordering_service.errors import NotFoundError, RemoteUnavailableError
from ordering_service.remotes import (
    CustomerView,
    PaymentStatus,
    PaymentView,
    ProductView,
)


def _to_cents(amount: str | int | float | Decimal) -> int:
    return int((Decimal(str(amount)) * Decimal("100")).to_integral_value())


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class _HttpPort:
    service_name = "upstream"

    def __init__(
        self,
        base_url: str,
        timeout: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    def close(self) -> None:
        self._client.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        not_found: tuple[str, object] | None = None,
    ) -> Any:
        try:
            response = self._client.request(method, path, json=json)
        except httpx.HTTPError as exc:
            raise RemoteUnavailableError(
                self.service_name, "connection failed"
            ) from exc

        if response.status_code == 404 and not_found is not None:
            raise NotFoundError.for_resource(*not_found)
        if response.status_code >= 400:
            raise RemoteUnavailableError(
                self.service_name, self._upstream_message(response)
            )
        if response.status_code == 204:
            return None
        return response.json()

    @staticmethod
    def _upstream_message(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            return f"unexpected status {response.status_code}"
        message = body.get("error", {}).get("message") if isinstance(body, dict) else None
        return message or f"unexpected status {response.status_code}"


class HttpCustomers(_HttpPort):
    service_name = "customers"

    def get(self, customer_id: int) -> CustomerView:
        body = self._request(
            "GET",
            f"/api/v1/customers/{customer_id}",
            not_found=("customer", customer_id),
        )
        return CustomerView(id=body["id"], name=body["name"], email=body["email"])


class HttpCatalog(_HttpPort):
    service_name = "catalog"

    def get_product(self, product_id: int) -> ProductView:
        body = self._request(
            "GET",
            f"/api/v1/products/{product_id}",
            not_found=("product", product_id),
        )
        return ProductView(
            id=body["id"],
            name=body["name"],
            price_cents=_to_cents(body["price"]),
            stock_quantity=body["stock_quantity"],
            is_active=body["is_active"],
        )

    def reserve(self, product_id: int, quantity: int) -> bool:
        body = self._request(
            "POST",
            f"/internal/products/{product_id}/reserve",
            json={"quantity": quantity},
            not_found=("product", product_id),
        )
        return bool(body["reserved"])

    def release(self, product_id: int, quantity: int) -> None:
        self._request(
            "POST",
            f"/internal/products/{product_id}/release",
            json={"quantity": quantity},
            not_found=("product", product_id),
        )


class HttpPayments(_HttpPort):
    service_name = "payments"

    def charge(
        self,
        *,
        order_id: int,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentView:
        body = self._request(
            "POST",
            "/internal/payments/charge",
            json={
                "order_id": order_id,
                "amount_cents": amount_cents,
                "card_number": card_number,
                "card_holder": card_holder,
                "order_reference": order_reference,
            },
        )
        return self._payment(body)

    def get(self, order_id: int) -> PaymentView:
        body = self._request(
            "GET",
            f"/internal/payments/orders/{order_id}",
            not_found=("payment for order", order_id),
        )
        return self._payment(body)

    def refund(self, order_id: int) -> PaymentView:
        body = self._request(
            "POST",
            f"/internal/payments/orders/{order_id}/refund",
            not_found=("payment for order", order_id),
        )
        return self._payment(body)

    @staticmethod
    def _payment(body: dict[str, Any]) -> PaymentView:
        return PaymentView(
            order_id=body["order_id"],
            status=PaymentStatus(body["status"]),
            provider=body["provider"],
            provider_reference=body["provider_reference"],
            failure_reason=body["failure_reason"],
            amount_cents=_to_cents(body["amount"]),
            created_at=_timestamp(body["created_at"]),
        )


class HttpNotifications(_HttpPort):
    service_name = "notifications"

    def order_placed(
        self,
        *,
        order_id: int,
        customer_id: int,
        customer_name: str,
        recipient: str,
        amount_cents: int,
    ) -> None:
        self._request(
            "POST",
            "/internal/notifications/order-placed",
            json=self._payload(
                order_id, customer_id, customer_name, recipient, amount_cents
            ),
        )

    def order_cancelled(
        self,
        *,
        order_id: int,
        customer_id: int,
        customer_name: str,
        recipient: str,
        amount_cents: int,
    ) -> None:
        self._request(
            "POST",
            "/internal/notifications/order-cancelled",
            json=self._payload(
                order_id, customer_id, customer_name, recipient, amount_cents
            ),
        )

    @staticmethod
    def _payload(
        order_id: int,
        customer_id: int,
        customer_name: str,
        recipient: str,
        amount_cents: int,
    ) -> dict[str, Any]:
        return {
            "order_id": order_id,
            "customer_id": customer_id,
            "customer_name": customer_name,
            "recipient": recipient,
            "amount_cents": amount_cents,
        }


def build_remotes(
    *,
    customers_url: str,
    catalog_url: str,
    payments_url: str,
    notifications_url: str,
    timeout: float,
    transport_factory: Callable[[str], httpx.BaseTransport | None] | None = None,
) -> tuple[HttpCustomers, HttpCatalog, HttpPayments, HttpNotifications]:
    """Wire the four HTTP adapters.

    ``transport_factory`` is the test seam: production passes nothing and each
    adapter gets a real network client, while the end-to-end test hands back an
    in-process transport that calls the real service app.
    """

    def transport(service: str) -> httpx.BaseTransport | None:
        return transport_factory(service) if transport_factory else None

    return (
        HttpCustomers(customers_url, timeout, transport("customers")),
        HttpCatalog(catalog_url, timeout, transport("catalog")),
        HttpPayments(payments_url, timeout, transport("payments")),
        HttpNotifications(
            notifications_url, timeout, transport("notifications")
        ),
    )
