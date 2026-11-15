"""Composition root: the only module that knows every adapter.

A hexagon has two sides, so wiring has two jobs:

1. **Driven side.** Build the concrete output adapters (SQLAlchemy unit of work,
   simulated payment gateway, simulated email sender, system clock, health
   probe) and let them satisfy the core's driven ports.
2. **Driving side.** Expose the core through its input ports. The HTTP adapter
   and the CLI adapter both receive an ``Application`` and never name a concrete
   use-case class.

Nothing in ``app/core`` imports this module. Only the outer edge does.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.driven.clock import SystemClock
from app.adapters.driven.database import build_engine, init_db
from app.adapters.driven.health import DatabaseHealthProbe
from app.adapters.driven.notifications import SimulatedEmailSender
from app.adapters.driven.payments import SimulatedPaymentGateway
from app.adapters.driven.persistence.unit_of_work import SqlAlchemyUnitOfWork
from app.config import Settings
from app.core.application.use_cases.carts import (
    AddCartItemUseCase,
    GetCartUseCase,
    RemoveCartItemUseCase,
    UpdateCartItemUseCase,
)
from app.core.application.use_cases.customers import (
    CreateCustomerUseCase,
    GetCustomerUseCase,
    UpdateCustomerUseCase,
)
from app.core.application.use_cases.notifications import ListNotificationsUseCase
from app.core.application.use_cases.orders import (
    CancelOrderUseCase,
    CheckoutOrderUseCase,
    GetOrderUseCase,
    ListOrdersUseCase,
    UpdateOrderStatusUseCase,
)
from app.core.application.use_cases.products import (
    CreateProductUseCase,
    GetProductUseCase,
    ListProductsUseCase,
    SetStockUseCase,
    UpdateProductUseCase,
)
from app.core.ports.driven import (
    Clock,
    HealthProbe,
    NotificationSender,
    PaymentGateway,
    UnitOfWork,
)
from app.core.ports.driving import (
    AddCartItemPort,
    CancelOrderPort,
    CheckoutPort,
    CreateCustomerPort,
    CreateProductPort,
    GetCartPort,
    GetCustomerPort,
    GetOrderPort,
    GetProductPort,
    ListNotificationsPort,
    ListOrdersPort,
    ListProductsPort,
    RemoveCartItemPort,
    SetStockPort,
    UpdateCartItemPort,
    UpdateCustomerPort,
    UpdateOrderStatusPort,
    UpdateProductPort,
)


@dataclass(frozen=True, slots=True)
class Application:
    """The core as the outside world is allowed to see it.

    Every return type is a driving port, so an adapter can be written against
    this object without importing anything from ``app.core.application``.
    """

    _unit_of_work: Callable[[], UnitOfWork]
    clock: Clock
    gateway: PaymentGateway
    notifications: NotificationSender
    health_probe: HealthProbe
    initialize: Callable[[], None]
    """Schema bootstrap supplied by composition; the core never calls SQL itself."""

    def unit_of_work(self) -> UnitOfWork:
        return self._unit_of_work()

    # --- customers ---------------------------------------------------------

    def create_customer(self, uow: UnitOfWork) -> CreateCustomerPort:
        return CreateCustomerUseCase(uow, self.clock)

    def get_customer(self, uow: UnitOfWork) -> GetCustomerPort:
        return GetCustomerUseCase(uow, self.clock)

    def update_customer(self, uow: UnitOfWork) -> UpdateCustomerPort:
        return UpdateCustomerUseCase(uow, self.clock)

    # --- products ----------------------------------------------------------

    def create_product(self, uow: UnitOfWork) -> CreateProductPort:
        return CreateProductUseCase(uow, self.clock)

    def list_products(self, uow: UnitOfWork) -> ListProductsPort:
        return ListProductsUseCase(uow, self.clock)

    def get_product(self, uow: UnitOfWork) -> GetProductPort:
        return GetProductUseCase(uow, self.clock)

    def update_product(self, uow: UnitOfWork) -> UpdateProductPort:
        return UpdateProductUseCase(uow, self.clock)

    def set_stock(self, uow: UnitOfWork) -> SetStockPort:
        return SetStockUseCase(uow, self.clock)

    # --- carts -------------------------------------------------------------

    def get_cart(self, uow: UnitOfWork) -> GetCartPort:
        return GetCartUseCase(uow, self.clock)

    def add_cart_item(self, uow: UnitOfWork) -> AddCartItemPort:
        return AddCartItemUseCase(uow, self.clock)

    def update_cart_item(self, uow: UnitOfWork) -> UpdateCartItemPort:
        return UpdateCartItemUseCase(uow, self.clock)

    def remove_cart_item(self, uow: UnitOfWork) -> RemoveCartItemPort:
        return RemoveCartItemUseCase(uow, self.clock)

    # --- orders ------------------------------------------------------------

    def checkout(self, uow: UnitOfWork) -> CheckoutPort:
        return CheckoutOrderUseCase(
            uow, self.clock, self.gateway, self.notifications
        )

    def get_order(self, uow: UnitOfWork) -> GetOrderPort:
        return GetOrderUseCase(uow, self.clock)

    def list_orders(self, uow: UnitOfWork) -> ListOrdersPort:
        return ListOrdersUseCase(uow, self.clock)

    def cancel_order(self, uow: UnitOfWork) -> CancelOrderPort:
        return CancelOrderUseCase(
            uow, self.clock, self.gateway, self.notifications
        )

    def update_order_status(self, uow: UnitOfWork) -> UpdateOrderStatusPort:
        return UpdateOrderStatusUseCase(uow, self.clock)

    # --- notifications -----------------------------------------------------

    def list_notifications(self, uow: UnitOfWork) -> ListNotificationsPort:
        return ListNotificationsUseCase(uow, self.clock)


def build_application(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
) -> Application:
    """Wire the driven adapters and return the core behind its driving ports.

    Tests pass an in-memory engine and a fake gateway; production passes
    nothing and gets the configured SQLite database and simulated providers.
    """
    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    return Application(
        _unit_of_work=lambda: SqlAlchemyUnitOfWork(factory()),
        clock=clock,
        gateway=gateway or SimulatedPaymentGateway(),
        notifications=SimulatedEmailSender(clock),
        health_probe=DatabaseHealthProbe(factory),
        initialize=lambda: init_db(engine),
    )
