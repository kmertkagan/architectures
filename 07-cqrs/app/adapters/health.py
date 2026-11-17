"""Health probes for the two databases.

A CQRS deployment has two stores. Reporting them separately is not cosmetic:
the write database can be healthy while the read database is stale or down, and
that difference changes what the API can promise.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker


class DatabaseHealthProbe:
    """Check every injected session factory with a trivial query."""

    def __init__(self, *session_factories: sessionmaker[Session]) -> None:
        if not session_factories:
            raise ValueError("At least one session factory is required")
        self.session_factories = session_factories

    def check(self) -> bool:
        for factory in self.session_factories:
            with factory() as session:
                session.execute(text("SELECT 1"))
        return True
