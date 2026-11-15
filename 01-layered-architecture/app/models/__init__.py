"""Import every model so SQLAlchemy can configure all mappers."""

from app.models.cart import Cart, CartItem
from app.models.customer import Customer
from app.models.enums import (
    NotificationStatus,
    NotificationType,
    OrderStatus,
    PaymentStatus,
)
from app.models.notification import Notification
from app.models.order import Order, OrderItem
from app.models.payment import Payment
from app.models.product import Product

__all__ = [
    "Cart",
    "CartItem",
    "Customer",
    "Notification",
    "NotificationStatus",
    "NotificationType",
    "Order",
    "OrderItem",
    "OrderStatus",
    "Payment",
    "PaymentStatus",
    "Product",
]
