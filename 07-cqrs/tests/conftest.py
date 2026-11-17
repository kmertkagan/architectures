"""Shared pytest fixtures.

Phase 7 has two databases, so every test gets two independent in-memory SQLite
engines: one bound to ``WriteBase`` and one bound to ``ReadBase``. Using two
engines (rather than one engine with two schemas) is deliberate: it makes it
impossible for a query to accidentally read a write table.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.composition import Application, CommandScope, QueryScope, build_application
from app.config import get_settings
from app.main import create_app
from app.shared.database import build_engine
from tests.fakes import FakeClock, FakePaymentGateway


@pytest.fixture()
def write_engine() -> Iterator[Engine]:
    """The normalized write database, created fresh for every test."""
    from app.schema import create_write_schema, drop_write_schema

    engine = build_engine("sqlite://", poolclass=StaticPool)
    create_write_schema(engine)
    try:
        yield engine
    finally:
        drop_write_schema(engine)
        engine.dispose()


@pytest.fixture()
def read_engine() -> Iterator[Engine]:
    """The denormalized read database, created fresh for every test."""
    from app.schema import create_read_schema, drop_read_schema

    engine = build_engine("sqlite://", poolclass=StaticPool)
    create_read_schema(engine)
    try:
        yield engine
    finally:
        drop_read_schema(engine)
        engine.dispose()


@pytest.fixture()
def write_session_factory(write_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=write_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def read_session_factory(read_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=read_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture()
def fake_gateway() -> FakePaymentGateway:
    return FakePaymentGateway()


@pytest.fixture()
def make_application(
    write_engine: Engine,
    read_engine: Engine,
    write_session_factory: sessionmaker[Session],
    read_session_factory: sessionmaker[Session],
    clock: FakeClock,
    fake_gateway: FakePaymentGateway,
):
    """Build an application with overrides (e.g. a failing projector)."""

    def build(**overrides) -> Application:
        kwargs: dict[str, object] = {
            "write_engine": write_engine,
            "read_engine": read_engine,
            "write_session_factory": write_session_factory,
            "read_session_factory": read_session_factory,
            "gateway": fake_gateway,
            "clock": clock,
        }
        kwargs.update(overrides)
        return build_application(get_settings(), **kwargs)

    return build


@pytest.fixture()
def application(make_application) -> Application:
    return make_application()


@pytest.fixture()
def client(application: Application) -> Iterator[TestClient]:
    http_app = create_app(application=application, init_database_on_startup=False)
    with TestClient(http_app) as test_client:
        yield test_client


@pytest.fixture()
def make_client(make_application):
    """Build a separate HTTP client with custom application wiring."""

    def build(**overrides) -> TestClient:
        core = make_application(**overrides)
        http_app = create_app(application=core, init_database_on_startup=False)
        return TestClient(http_app)

    return build


@pytest.fixture()
def command_scope(application: Application) -> Iterator[CommandScope]:
    """A request-like write scope for direct command tests."""
    scope = application.commands()
    try:
        yield scope
    finally:
        scope.close()


@pytest.fixture()
def query_scope(application: Application) -> Iterator[QueryScope]:
    """A request-like read scope for direct query tests."""
    scope = application.queries()
    try:
        yield scope
    finally:
        scope.close()


@pytest.fixture()
def write_db(write_session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = write_session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def read_db(read_session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = read_session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
