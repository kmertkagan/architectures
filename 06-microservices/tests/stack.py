"""Run every real service in one process and wire them with real HTTP.

Nothing here is a mock: each service is the actual FastAPI app with its own
SQLite schema, and each hop goes through the production ``httpx`` adapters. The
only substitution is the transport, which routes a request straight into the
target app instead of across a socket.

That is enough to exercise serialization, status codes, the shared error
envelope and the distributed checkout end to end, while keeping the suite
offline and fast.
"""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from tests.conftest import FakeClock, memory_setup


class ServiceTransport(httpx.BaseTransport):
    """An ``httpx`` transport that calls a Starlette app directly."""

    def __init__(self, client: TestClient) -> None:
        self._client = client
        self.fail = False
        self.calls: list[tuple[str, str]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path))
        if self.fail:
            raise httpx.ConnectError("simulated outage", request=request)

        response = self._client.request(
            request.method,
            request.url.path,
            params=list(request.url.params.multi_items()),
            content=request.content,
            headers={
                "content-type": request.headers.get(
                    "content-type", "application/json"
                )
            },
        )
        return httpx.Response(
            status_code=response.status_code,
            headers=response.headers,
            content=response.content,
            request=request,
        )


class Service:
    """One real service app plus an in-process transport that reaches it."""

    def __init__(self, app_factory, schema_module) -> None:
        self.engine, self.session_factory = memory_setup(schema_module)
        self.client = TestClient(app_factory(self.session_factory))
        self.transport = ServiceTransport(self.client)

    @property
    def url(self) -> str:
        # The host is irrelevant: the transport resolves every request locally.
        return "http://service.test"

    def close(self) -> None:
        self.engine.dispose()


class Stack:
    """Five services, the ordering orchestration and the gateway."""

    def __init__(self, clock: FakeClock) -> None:
        from catalog_service import schema as catalog_schema
        from catalog_service.main import create_app as catalog_app
        from customer_service import schema as customer_schema
        from customer_service.main import create_app as customer_app
        from gateway.main import create_app as gateway_app
        from gateway.upstream import build_gateway_client
        from notification_service import schema as notification_schema
        from notification_service.main import create_app as notification_app
        from ordering_service import schema as ordering_schema
        from ordering_service.http_clients import build_remotes
        from ordering_service.main import create_app as ordering_app
        from ordering_service.remotes import Remotes
        from payment_service import schema as payment_schema
        from payment_service.main import create_app as payment_app

        self.clock = clock
        self.customers = Service(
            lambda factory: customer_app(
                session_factory=factory,
                clock=clock,
                init_database_on_startup=False,
            ),
            customer_schema,
        )
        self.catalog = Service(
            lambda factory: catalog_app(
                session_factory=factory,
                clock=clock,
                init_database_on_startup=False,
            ),
            catalog_schema,
        )
        self.payments = Service(
            lambda factory: payment_app(
                session_factory=factory,
                clock=clock,
                init_database_on_startup=False,
            ),
            payment_schema,
        )
        self.notifications = Service(
            lambda factory: notification_app(
                session_factory=factory,
                clock=clock,
                init_database_on_startup=False,
            ),
            notification_schema,
        )

        transports = {
            "customers": self.customers.transport,
            "catalog": self.catalog.transport,
            "payments": self.payments.transport,
            "notifications": self.notifications.transport,
        }
        customers, catalog, payments, notifications = build_remotes(
            customers_url=self.customers.url,
            catalog_url=self.catalog.url,
            payments_url=self.payments.url,
            notifications_url=self.notifications.url,
            timeout=5.0,
            transport_factory=transports.__getitem__,
        )
        self.ordering = Service(
            lambda factory: ordering_app(
                session_factory=factory,
                remotes=Remotes(
                    customers=customers,
                    catalog=catalog,
                    payments=payments,
                    notifications=notifications,
                ),
                clock=clock,
                init_database_on_startup=False,
            ),
            ordering_schema,
        )
        transports["ordering"] = self.ordering.transport

        upstream = build_gateway_client(
            customers_url=self.customers.url,
            catalog_url=self.catalog.url,
            ordering_url=self.ordering.url,
            notifications_url=self.notifications.url,
            timeout=5.0,
            transport_factory=transports.__getitem__,
        )
        self.gateway = TestClient(gateway_app(upstream=upstream))

    def close(self) -> None:
        for service in (
            self.customers,
            self.catalog,
            self.payments,
            self.notifications,
            self.ordering,
        ):
            service.close()
