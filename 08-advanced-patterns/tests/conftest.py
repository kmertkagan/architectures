"""Shared pytest fixtures.

API and module-service tests get a brand-new in-memory SQLite database. The
gateway and clock are fakes so checkout and timestamps are deterministic.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.composition import AppScope, Application, build_application
from app.config import get_settings
from app.main import create_app
from app.messaging.memory import InMemoryEventBus
from app.schema import create_schema, drop_schema
from app.shared.database import build_engine
from tests.fakes import FakeClock, FakePaymentGateway


@pytest.fixture()
def engine() -> Iterator[Engine]:
    test_engine = build_engine("sqlite://", poolclass=StaticPool)
    create_schema(test_engine)
    try:
        yield test_engine
    finally:
        drop_schema(test_engine)
        test_engine.dispose()


@pytest.fixture()
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture()
def fake_gateway() -> FakePaymentGateway:
    return FakePaymentGateway()


@pytest.fixture()
def application(
    engine: Engine,
    session_factory: sessionmaker[Session],
    clock: FakeClock,
    fake_gateway: FakePaymentGateway,
) -> Application:
    return build_application(
        get_settings(),
        engine=engine,
        session_factory=session_factory,
        gateway=fake_gateway,
        clock=clock,
    )


@pytest.fixture()
def client(application: Application) -> Iterator[TestClient]:
    http_app = create_app(
        application=application, init_database_on_startup=False
    )
    with TestClient(http_app) as test_client:
        yield test_client


@pytest.fixture()
def event_bus(application: Application) -> InMemoryEventBus:
    """The default test bus, with the notification consumer subscribed."""
    assert isinstance(application.publisher, InMemoryEventBus)
    return application.publisher


@pytest.fixture()
def scope(application: Application) -> Iterator[AppScope]:
    """A request-like scope for direct module-service tests."""
    request_scope = application.scope()
    try:
        yield request_scope
    finally:
        request_scope.close()


@pytest.fixture()
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
