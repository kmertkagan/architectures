"""Shared pytest fixtures.

Every API/infrastructure test gets a brand-new in-memory SQLite database.
Application and domain tests use the fakes in ``tests/fakes.py`` instead.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.composition import build_container
from app.config import get_settings
from app.infrastructure.database import Base, build_engine
from app.main import create_app
from tests.fakes import (
    FakeClock,
    FakePaymentGateway,
    InMemoryUnitOfWork,
    RecordingNotificationSender,
)


@pytest.fixture()
def engine() -> Iterator[Engine]:
    test_engine = build_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(test_engine)
    try:
        yield test_engine
    finally:
        Base.metadata.drop_all(test_engine)
        test_engine.dispose()


@pytest.fixture()
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def container(engine: Engine, session_factory: sessionmaker[Session]):
    return build_container(
        get_settings(),
        engine=engine,
        session_factory=session_factory,
    )


@pytest.fixture()
def client(container) -> Iterator[TestClient]:
    application = create_app(
        container=container, init_database_on_startup=False
    )
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture()
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# --- application-layer fakes ----------------------------------------------


@pytest.fixture()
def fake_uow() -> InMemoryUnitOfWork:
    return InMemoryUnitOfWork()


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture()
def fake_gateway() -> FakePaymentGateway:
    return FakePaymentGateway()


@pytest.fixture()
def fake_sender(clock: FakeClock) -> RecordingNotificationSender:
    return RecordingNotificationSender(clock)
