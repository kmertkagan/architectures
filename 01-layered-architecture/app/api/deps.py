"""Dependency wiring: the composition root of this layered application.

Nothing here uses a DI container. Every dependency is explicit, which is
exactly what a small educational codebase needs.
"""

from fastapi import Depends
from sqlalchemy.orm import Session

from app.database import get_db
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


def get_customer_service(db: Session = Depends(get_db)) -> CustomerService:
    return CustomerService(db, CustomerRepository(db))


def get_product_service(db: Session = Depends(get_db)) -> ProductService:
    return ProductService(db, ProductRepository(db))


def get_cart_service(db: Session = Depends(get_db)) -> CartService:
    return CartService(
        db,
        CartRepository(db),
        ProductRepository(db),
        CustomerRepository(db),
    )


def get_payment_gateway() -> SimulatedPaymentGateway:
    # Stateless, so a new instance per request is fine. Tests can override
    # this dependency without touching OrderService.
    return SimulatedPaymentGateway()


def get_notification_service(db: Session = Depends(get_db)) -> NotificationService:
    return NotificationService(NotificationRepository(db), CustomerRepository(db))


def get_order_service(
    db: Session = Depends(get_db),
    gateway: SimulatedPaymentGateway = Depends(get_payment_gateway),
) -> OrderService:
    return OrderService(
        db=db,
        customers=CustomerRepository(db),
        products=ProductRepository(db),
        carts=CartRepository(db),
        orders=OrderRepository(db),
        payments=PaymentRepository(db),
        notifications=NotificationService(
            NotificationRepository(db), CustomerRepository(db)
        ),
        gateway=gateway,
    )
