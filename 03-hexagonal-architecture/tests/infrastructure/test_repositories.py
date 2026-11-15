"""Repository and unit-of-work integration tests on in-memory SQLite."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.core.domain.entities.customer import Customer
from app.core.domain.entities.order import Order
from app.core.domain.entities.payment import Payment
from app.core.domain.entities.product import Product
from app.core.domain.enums import OrderStatus, PaymentStatus
from app.core.domain.value_objects import Email, Money
from app.adapters.driven.persistence.unit_of_work import SqlAlchemyUnitOfWork

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _customer(email: str = "buyer@example.com") -> Customer:
    return Customer(
        id=None,
        name="Buyer",
        email=Email(email),
        phone=None,
        created_at=NOW,
        updated_at=NOW,
    )


def _product(*, stock: int = 5, price: str = "10.00", active: bool = True) -> Product:
    return Product(
        id=None,
        name="Widget",
        description=None,
        price=Money.from_amount(Decimal(price)),
        stock_quantity=stock,
        is_active=active,
        created_at=NOW,
        updated_at=NOW,
    )


def _uow(db) -> SqlAlchemyUnitOfWork:
    return SqlAlchemyUnitOfWork(db)


def test_customer_and_cart_round_trip(db) -> None:
    work = _uow(db)
    customer = _customer()
    work.customers.add(customer)
    assert customer.id == 1

    cart = work.carts.create_for_customer(customer.id)
    assert cart.id is not None
    work.commit()

    loaded = work.customers.get(customer.id)
    assert loaded is not None
    assert loaded.email.value == "buyer@example.com"

    loaded_cart = work.carts.get_by_customer(customer.id)
    assert loaded_cart is not None
    assert loaded_cart.items == []
    assert loaded_cart.total.cents == 0


def test_cart_save_synchronises_items_across_commits(db) -> None:
    work = _uow(db)
    customer = _customer()
    product = _product(stock=10)
    work.customers.add(customer)
    work.products.add(product)
    work.carts.create_for_customer(customer.id)
    work.commit()

    cart = work.carts.get_by_customer(customer.id)
    loaded_product = work.products.get(product.id)
    assert cart is not None and loaded_product is not None

    cart.add_product(loaded_product, 2, NOW + timedelta(seconds=1))
    work.carts.save(cart)
    work.commit()

    reloaded = work.carts.get_by_customer(customer.id)
    assert reloaded is not None
    assert reloaded.items[0].quantity == 2

    reloaded.change_quantity(
        work.products.get(product.id), 4, NOW + timedelta(seconds=2)
    )
    work.carts.save(reloaded)
    work.commit()
    assert work.carts.get_by_customer(customer.id).items[0].quantity == 4

    final = work.carts.get_by_customer(customer.id)
    final.remove_product(product.id, NOW + timedelta(seconds=3))
    work.carts.save(final)
    work.commit()
    assert work.carts.get_by_customer(customer.id).items == []


def test_conditional_decrement_prevents_two_winners(db) -> None:
    work = _uow(db)
    product = _product(stock=3)
    work.products.add(product)
    work.commit()

    assert work.products.reserve_stock(product.id, 2) is True
    assert work.products.reserve_stock(product.id, 2) is False
    work.commit()

    reloaded = work.products.get(product.id)
    assert reloaded is not None
    assert reloaded.stock_quantity == 1


def test_inactive_products_cannot_be_reserved(db) -> None:
    work = _uow(db)
    product = _product(stock=5, active=False)
    work.products.add(product)
    work.commit()

    assert work.products.reserve_stock(product.id, 1) is False


def test_stock_can_be_released(db) -> None:
    work = _uow(db)
    product = _product(stock=2)
    work.products.add(product)
    work.commit()

    work.products.release_stock(product.id, 3)
    work.commit()

    reloaded = work.products.get(product.id)
    assert reloaded is not None
    assert reloaded.stock_quantity == 5


def test_order_and_payment_round_trip_with_snapshots(db) -> None:
    work = _uow(db)
    customer = _customer()
    product = _product(stock=5, price="10.00")
    work.customers.add(customer)
    work.products.add(product)
    work.commit()

    order = Order.create(
        customer_id=customer.id, lines=[(product, 2)], now=NOW
    )
    work.orders.add(order)
    assert order.id is not None

    payment = Payment.create_pending(
        order_id=order.id,
        amount=order.total,
        provider="simulated",
        now=NOW,
    )
    work.payments.add(payment)
    order.attach_payment(payment)

    payment.mark_succeeded("SIM-TEST", NOW)
    order.mark_confirmed(NOW)
    work.orders.save(order)
    work.payments.save(payment)
    work.commit()

    loaded = work.orders.get(order.id)
    assert loaded is not None
    assert loaded.status == OrderStatus.CONFIRMED
    assert loaded.total.cents == 2000
    assert loaded.items[0].product_name == "Widget"
    assert loaded.items[0].unit_price.cents == 1000
    assert loaded.payment is not None
    assert loaded.payment.status == PaymentStatus.SUCCESS
    assert loaded.payment.provider_reference == "SIM-TEST"


def test_rollback_discards_uncommitted_rows(db) -> None:
    work = _uow(db)
    customer = _customer()
    work.customers.add(customer)
    assert customer.id is not None

    work.rollback()

    assert work.customers.get(customer.id) is None


def test_product_list_paginates_and_searches(db) -> None:
    work = _uow(db)
    for name in ("Mechanical Keyboard", "Wireless Mouse", "USB Cable"):
        work.products.add(
            Product(
                id=None,
                name=name,
                description=None,
                price=Money.from_cents(1000),
                stock_quantity=3,
                is_active=True,
                created_at=NOW,
                updated_at=NOW,
            )
        )
    work.commit()

    page = work.products.list(limit=2, offset=1)
    assert page.total == 3
    assert len(page.items) == 2

    search = work.products.list(limit=10, offset=0, search="mouse")
    assert search.total == 1
    assert search.items[0].name == "Wireless Mouse"
