"""SQLAlchemy implementation of the UnitOfWork port."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.adapters.driven.persistence.repositories import (
    SqlAlchemyCartRepository,
    SqlAlchemyCustomerRepository,
    SqlAlchemyNotificationRepository,
    SqlAlchemyOrderRepository,
    SqlAlchemyPaymentRepository,
    SqlAlchemyProductRepository,
)


class SqlAlchemyUnitOfWork:
    """One session, one transaction, all repositories sharing it."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.customers = SqlAlchemyCustomerRepository(session)
        self.products = SqlAlchemyProductRepository(session)
        self.carts = SqlAlchemyCartRepository(session)
        self.orders = SqlAlchemyOrderRepository(session)
        self.payments = SqlAlchemyPaymentRepository(session)
        self.notifications = SqlAlchemyNotificationRepository(session)

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()

    def close(self) -> None:
        """Closing an uncommitted session rolls it back, then releases it."""
        self.session.close()
