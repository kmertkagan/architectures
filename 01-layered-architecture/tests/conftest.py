"""Shared pytest fixtures.

Every test gets a brand-new in-memory SQLite database. Tests never touch the
ecommerce.db file used when running the app locally.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (register all mappers)
from app.database import Base, build_engine, get_db
from app.main import create_app
from app.repositories.cart_repository import CartRepository
from app.repositories.customer_repository import CustomerRepository
from app.repositories.notification_repository import NotificationRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.repositories.product_repository import ProductRepository
from app.services.cart_service import CartService
from app.services.customer_service import CustomerService
from app.services.notification_service import NotificationService
from app.services.order_service import OrderService
from app.services.payment_gateway import SimulatedPaymentGateway
from app.services.product_service import ProductService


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
def session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def db(session_factory: sessionmaker) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def client(session_factory: sessionmaker) -> Iterator[TestClient]:
    application = create_app(init_database=False)

    def override_get_db() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    application.dependency_overrides[get_db] = override_get_db
    with TestClient(application) as test_client:
        yield test_client
    application.dependency_overrides.clear()


@pytest.fixture()
def gateway() -> SimulatedPaymentGateway:
    return SimulatedPaymentGateway()


@pytest.fixture()
def customer_service(db: Session) -> CustomerService:
    return CustomerService(db, CustomerRepository(db))


@pytest.fixture()
def product_service(db: Session) -> ProductService:
    return ProductService(db, ProductRepository(db))


@pytest.fixture()
def cart_service(db: Session) -> CartService:
    return CartService(
        db,
        CartRepository(db),
        ProductRepository(db),
        CustomerRepository(db),
    )


@pytest.fixture()
def notification_service(db: Session) -> NotificationService:
    return NotificationService(NotificationRepository(db), CustomerRepository(db))


@pytest.fixture()
def order_service(
    db: Session,
    gateway: SimulatedPaymentGateway,
    notification_service: NotificationService,
) -> OrderService:
    return OrderService(
        db=db,
        customers=CustomerRepository(db),
        products=ProductRepository(db),
        carts=CartRepository(db),
        orders=OrderRepository(db),
        payments=PaymentRepository(db),
        notifications=notification_service,
        gateway=gateway,
    )
