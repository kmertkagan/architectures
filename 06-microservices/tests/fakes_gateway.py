"""A fake gateway upstream that records every forwarded call.

The gateway's job is routing, validation and faithful forwarding, so the test
double sits at exactly that seam. No services need to be running.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gateway.upstream import UpstreamResponse, UpstreamUnavailable


@dataclass(frozen=True)
class Call:
    service: str
    method: str
    path: str
    json: dict[str, Any] | None
    params: dict[str, Any] | None


class FakeUpstream:
    def __init__(self) -> None:
        self.responses: dict[tuple[str, str, str], UpstreamResponse] = {}
        self.calls: list[Call] = []
        self.unavailable: set[str] = set()
        self.closed = False

    def add(
        self,
        service: str,
        method: str,
        path: str,
        *,
        status_code: int = 200,
        body: Any = None,
    ) -> None:
        self.responses[(service, method, path)] = UpstreamResponse(
            status_code=status_code, body=body
        )

    def request(
        self,
        service: str,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> UpstreamResponse:
        self.calls.append(
            Call(
                service=service,
                method=method,
                path=path,
                json=json,
                params=params,
            )
        )
        if service in self.unavailable:
            raise UpstreamUnavailable(service)
        try:
            return self.responses[(service, method, path)]
        except KeyError as exc:  # pragma: no cover - a test wiring mistake
            raise AssertionError(
                f"No fake response for {service} {method} {path}"
            ) from exc

    def close(self) -> None:
        self.closed = True
