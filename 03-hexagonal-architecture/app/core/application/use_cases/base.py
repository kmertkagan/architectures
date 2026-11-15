"""Shared constructor for use cases.

No service locator and no framework: a use case receives exactly the ports it
needs, which makes the tests in this phase trivial to wire with fakes.
"""

from __future__ import annotations

from app.core.ports.driven import Clock, UnitOfWork


class UseCase:
    def __init__(self, uow: UnitOfWork, clock: Clock) -> None:
        self.uow = uow
        self.clock = clock
