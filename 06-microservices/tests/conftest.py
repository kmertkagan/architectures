"""Shared pytest fixtures for the microservices phase.

Services are built in-process with a fresh in-memory SQLite database. The
ordering service gets fake peer ports; the gateway gets a fake upstream client.
Tests stay fast and deterministic while still covering every layer inside one
deployable.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.value = now

    def now(self) -> datetime:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value = self.value + timedelta(seconds=seconds)


def memory_setup(
    schema_module: Any,
) -> tuple[Engine, sessionmaker[Session]]:
    """Create a fresh in-memory database using one service's own metadata."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    schema_module.create_schema(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory
