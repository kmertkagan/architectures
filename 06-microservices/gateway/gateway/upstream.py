"""HTTP client used by the gateway to reach the five services.

The gateway forwards a status code and a parsed JSON body. It does not merge,
reshape or cache responses: the service that owns the data remains the only
source of truth.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx


class UpstreamUnavailable(Exception):
    """A service could not be reached at all."""

    def __init__(self, service: str) -> None:
        super().__init__(f"The {service} service could not be reached")
        self.service = service


@dataclass(frozen=True, slots=True)
class UpstreamResponse:
    status_code: int
    body: Any


class GatewayClient:
    def __init__(
        self,
        routes: dict[str, str],
        timeout: float,
        transport_factory: Callable[[str], httpx.BaseTransport | None] | None = None,
    ) -> None:
        self._clients = {
            name: httpx.Client(
                base_url=url.rstrip("/"),
                timeout=timeout,
                transport=(
                    transport_factory(name) if transport_factory else None
                ),
            )
            for name, url in routes.items()
        }

    def close(self) -> None:
        for client in self._clients.values():
            client.close()

    def request(
        self,
        service: str,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> UpstreamResponse:
        try:
            response = self._clients[service].request(
                method, path, json=json, params=params
            )
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(service) from exc

        try:
            body = response.json()
        except ValueError:
            body = None
        return UpstreamResponse(status_code=response.status_code, body=body)


def build_gateway_client(
    *,
    customers_url: str,
    catalog_url: str,
    ordering_url: str,
    notifications_url: str,
    timeout: float,
    transport_factory: Callable[[str], httpx.BaseTransport | None] | None = None,
) -> GatewayClient:
    return GatewayClient(
        routes={
            "customers": customers_url,
            "catalog": catalog_url,
            "ordering": ordering_url,
            "notifications": notifications_url,
        },
        timeout=timeout,
        transport_factory=transport_factory,
    )
