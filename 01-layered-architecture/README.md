# Phase 1 — Layered Architecture

An educational E-Commerce / Order Management API built with **FastAPI, SQLAlchemy, Pydantic and SQLite**.

This is the first implementation in the Software Architecture Learning Lab. It deliberately uses a classic
**layered architecture**: HTTP routers at the top, business services below them, repositories below those,
and ORM models at the bottom.

The goal is not to build the most features. The goal is to understand **where code belongs, which layer may
depend on which, and what happens when those boundaries are ignored**.

---

## Table of Contents

1. [What Are We Building?](#1-what-are-we-building)
2. [What Problem Does This Architecture / Pattern Solve?](#2-what-problem-does-this-architecture--pattern-solve)
3. [What Is the Architecture?](#3-what-is-the-architecture)
4. [Architecture Diagram](#4-architecture-diagram)
5. [Folder Structure](#5-folder-structure)
6. [Technologies Used](#6-technologies-used)
7. [Why Did We Choose These Technologies?](#7-why-did-we-choose-these-technologies)
8. [Important Concepts](#8-important-concepts)
9. [How Does a Request Travel Through the Application?](#9-how-does-a-request-travel-through-the-application)
10. [Step-by-Step Execution Flow](#10-step-by-step-execution-flow)
11. [Important Code Files Explained](#11-important-code-files-explained)
12. [Database Design](#12-database-design)
13. [API Endpoints and Example Requests](#13-api-endpoints-and-example-requests)
14. [Example Responses](#14-example-responses)
15. [Error Handling](#15-error-handling)
16. [Testing Strategy](#16-testing-strategy)
17. [How to Run Locally](#17-how-to-run-locally)
18. [Common Mistakes](#18-common-mistakes)
19. [Advantages](#19-advantages)
20. [Disadvantages](#20-disadvantages)
21. [When Should We Use This Architecture?](#21-when-should-we-use-this-architecture)
22. [When Should We NOT Use This Architecture?](#22-when-should-we-not-use-this-architecture)
23. [Comparison With Previous Implementations](#23-comparison-with-previous-implementations)
24. [Further Learning Exercises](#24-further-learning-exercises)

---

## 1. What Are We Building?

An order management backend with these business capabilities:

| Capability | What it does |
|---|---|
| Customers | Create, read and partially update customers. Every customer owns one cart. |
| Products | Create, list, search, read and update products; set stock as an administrator. |
| Cart | Add items, merge duplicate items, change quantity, remove items, calculate the total. |
| Checkout | Convert the cart into an order, snapshot prices, reserve stock and simulate payment. |
| Payments | Simulated provider: approve or decline, store the provider reference, support simulated refunds. |
| Orders | Order details, customer history, cancellation, fulfilment status updates. |
| Inventory | Atomic stock reservation, stock restoration after decline/cancellation, oversell prevention. |
| Notifications | Simulated emails stored in the database and readable through the API. |

### The payment simulation rule

There is **no real payment gateway**. The simulated provider declines any card number ending in `0002`
and approves everything else:

```
4242 4242 4242 4242  -> approved
4000 0000 0000 0002  -> declined
```

This gives reproducible demos and tests without network calls.

### Scope boundaries (important)

This phase intentionally does **not** include authentication, authorization, real emails, background jobs,
caching, message queues, migrations, or multiple services. Those concerns belong to later phases where they
have a clear purpose. Phase 1 should remain small enough to read in one sitting.

---

## 2. What Problem Does This Architecture / Pattern Solve?

The real question in a layered architecture is: **"Where does this code go?"**

In a small application it is tempting to put everything in the route handler:

```python
# DO NOT DO THIS — this is the anti-pattern Phase 1 exists to prevent
@app.post("/orders")
def create_order(customer_id: int, payload: dict, db: Session = Depends(get_db)):
    cart = db.execute("SELECT ...").all()
    total = sum(item["price"] * item["quantity"] for item in cart)
    card = payload["card_number"]
    if card.endswith("0002"):
        return {"error": "declined"}
    db.execute("UPDATE products SET stock = stock - 1 ...")
    db.execute("INSERT INTO orders ...")
    send_email(customer_id, "Order created")
    db.commit()
    return {"ok": True}
```

This works exactly once — until you need to:

- call the same use case from a background worker or CLI,
- reuse the checkout logic in a test without HTTP,
- change from SQLite to PostgreSQL,
- replace email with a message queue,
- return consistent errors,
- understand who owns the transaction,
- or prevent two requests from selling the same last item.

Layered architecture separates these concerns into explicit responsibilities:

| Problem | Layered answer |
|---|---|
| HTTP details mixed with business rules | Router parses HTTP, service decides business rules |
| SQL scattered across the codebase | Repositories own queries |
| Business logic impossible to test without HTTP | Service tests call the service directly |
| Inconsistent request/response shapes | Pydantic schemas define DTOs |
| Unclear transaction boundaries | Services own `commit()` |
| Payment/email providers hard-coded | Providers are injected through dependencies |

It does **not** solve everything. The service layer still knows SQLAlchemy's `Session`, and the ORM models
are the business objects. Those limitations are exactly what Clean Architecture and Hexagonal Architecture
address in later phases.

---

## 3. What Is the Architecture?

### The layers

| Layer | Location | Responsibility | May depend on |
|---|---|---|---|
| API / Presentation | `app/api/` | HTTP routing, status codes, dependency wiring, error translation | Services, schemas |
| Service / Application | `app/services/` | Use cases, business rules, orchestration, transactions | Repositories, models, schemas, gateway |
| Repository / Persistence | `app/repositories/` | SQLAlchemy queries, eager loading, atomic stock updates | Models, session |
| Model / Data | `app/models/` | Tables, relationships, constraints, derived read properties | SQLAlchemy |
| DTOs | `app/schemas/` | Request validation and response serialization | Pydantic, enums |

### The dependency rule

Dependencies point **downward**:

```
api  ->  services  ->  repositories  ->  models  ->  database
             \_____________________________/
                    schemas (DTOs)
```

- A repository never imports a service.
- A service never imports FastAPI, `Request`, `HTTPException`, or `APIRouter`.
- A router never writes SQL and never commits a transaction.
- Models never import services or routers.

This is enforced by convention, not by the language. The import graph is simple enough to inspect with a
grep; the discipline is part of the lesson.

### What each layer knows

```
Router             knows HTTP, Pydantic DTOs, service method signatures
Service            knows use cases, repositories, ORM entities, transactions
Repository         knows SQLAlchemy queries, entities, the Session
Model              knows columns, constraints, relationships
NotificationService knows email text and notification persistence
SimulatedGateway   knows the fake payment rules
```

### Deliberate simplifications in Phase 1

1. **ORM models are also the business entities.** There is no separate domain model.
2. **Pydantic schemas double as service DTOs.** The HTTP contract and the service input are the same object.
3. **Services receive a SQLAlchemy `Session`.** They need it to commit.
4. **Repositories are concrete classes, not interfaces.** They cannot be replaced without subclassing.
5. **Notifications and payments run inside the same transaction** as the order. This is convenient for a
   simulation but is a design smell in production, and later phases fix it.

We keep these simplifications visible instead of hiding them behind abstractions. Phase 2 will show what
changes when the domain must be independent of the framework and the database.

---

## 4. Architecture Diagram

### Layer diagram

```mermaid
flowchart TB
    Client[HTTP client / Swagger UI] --> API

    subgraph API["API layer — app/api"]
        Routers[FastAPI routers]
        Deps[Dependency wiring<br/>deps.py]
        Errors[Exception → HTTP<br/>errors.py]
    end

    subgraph Services["Service layer — app/services"]
        CustomerS[CustomerService]
        ProductS[ProductService]
        CartS[CartService]
        OrderS[OrderService]
        NotifyS[NotificationService]
        Gateway[SimulatedPaymentGateway]
    end

    subgraph Repos["Repository layer — app/repositories"]
        CustomerR[CustomerRepository]
        ProductR[ProductRepository]
        CartR[CartRepository]
        OrderR[OrderRepository]
        PaymentR[PaymentRepository]
        NotifyR[NotificationRepository]
    end

    subgraph Data["Model layer — app/models"]
        Models[SQLAlchemy models<br/>constraints + relationships]
    end

    DB[(SQLite<br/>ecommerce.db)]

    API --> Services
    Services --> Repos
    Repos --> Models
    Models --> DB
    OrderS --> Gateway
    OrderS --> NotifyS

    Schemas[Pydantic schemas<br/>request / response DTOs] -.-> API
    Schemas -.-> Services
```

### Dependency direction

```mermaid
flowchart LR
    A[api] --> S[services]
    S --> R[repositories]
    R --> M[models]
    S -. uses .-> SC[schemas]
    A -. uses .-> SC
    A -. must not .-> R
    S -. must not .-> A
    R -. must not .-> S
```

The dotted "must not" edges are the important ones. If you ever need one of them, you have probably put a
responsibility in the wrong layer.

---

## 5. Folder Structure

```text
01-layered-architecture/
├── app/
│   ├── __init__.py
│   ├── main.py                    # app factory, lifespan, router registration
│   ├── config.py                  # pydantic-settings: DATABASE_URL, environment
│   ├── database.py                # engine, SessionLocal, Base, get_db, init_db
│   ├── money.py                   # Decimal <-> integer cents helpers
│   │
│   ├── models/
│   │   ├── __init__.py            # imports every model so mappers configure
│   │   ├── base.py                # TimestampMixin + utc_now
│   │   ├── types.py               # UTCDateTime for SQLite
│   │   ├── enums.py               # OrderStatus, PaymentStatus, NotificationType
│   │   ├── customer.py
│   │   ├── product.py
│   │   ├── cart.py
│   │   ├── order.py
│   │   ├── payment.py
│   │   └── notification.py
│   │
│   ├── schemas/
│   │   ├── common.py              # Page[T], error envelope
│   │   ├── customer.py
│   │   ├── product.py
│   │   ├── cart.py
│   │   ├── payment.py
│   │   ├── order.py
│   │   └── notification.py
│   │
│   ├── repositories/
│   │   ├── customer_repository.py
│   │   ├── product_repository.py  # includes atomic stock UPDATEs
│   │   ├── cart_repository.py
│   │   ├── order_repository.py    # includes compare-and-set status changes
│   │   ├── payment_repository.py
│   │   └── notification_repository.py
│   │
│   ├── services/
│   │   ├── exceptions.py          # framework-independent business errors
│   │   ├── order_rules.py         # pure status transition rules
│   │   ├── payment_gateway.py     # simulated provider
│   │   ├── customer_service.py
│   │   ├── product_service.py
│   │   ├── cart_service.py
│   │   ├── order_service.py       # the checkout/cancel use cases
│   │   └── notification_service.py
│   │
│   └── api/
│       ├── deps.py                # composition root (manual DI)
│       ├── errors.py              # exception handlers
│       └── routers/
│           ├── customers.py
│           ├── products.py
│           ├── carts.py
│           ├── orders.py
│           ├── notifications.py
│           └── health.py
│
├── tests/
│   ├── conftest.py                # in-memory SQLite, TestClient, service fixtures
│   ├── helpers.py                 # HTTP test helpers
│   ├── unit/                      # money, rules, service tests, inventory
│   └── api/                       # HTTP-level tests
│
├── README.md                      # this file
├── README.tr.md                   # Turkish version
├── requirements.txt
├── pytest.ini
└── .env.example
```

---

## 6. Technologies Used

| Technology | Version tested | Purpose in this phase |
|---|---|---|
| Python | 3.14.10 (targets 3.12+) | Language runtime |
| FastAPI | 0.163.1 | HTTP framework, DI, OpenAPI docs |
| Uvicorn | 0.54.0 | ASGI server |
| SQLAlchemy | 2.1.8 | ORM, sessions, repositories |
| SQLite | Built into Python | Zero-setup relational database |
| Pydantic | 2.14.3 | DTOs, validation, serialization |
| pydantic-settings | 2.16.3 | Environment-based configuration |
| email-validator | 2.4.0 | `EmailStr` validation |
| Pytest | 8.4.2 | Test runner |
| HTTPX / TestClient | 0.28.1 | In-process HTTP tests |

### Technologies that are deliberately absent

| Technology | Why not here |
|---|---|
| Alembic | `create_all()` keeps the first phase focused on layering. Migrations become essential when schema evolution is part of the lesson. |
| PostgreSQL | The same SQLAlchemy code works with PostgreSQL; SQLite removes installation friction. |
| Redis | Phase 1 has no caching problem to solve. |
| RabbitMQ | A synchronous monolith has no asynchronous boundary yet. |
| Docker | Explicitly excluded from the lab; everything runs as a local Python process. |

---

## 7. Why Did We Choose These Technologies?

**FastAPI instead of Flask or Django**

- FastAPI gives typed request/response models and dependency injection out of the box.
- The OpenAPI UI at `/docs` makes the API explorable without writing a frontend.
- Django would bring an ORM, admin and app structure that hide the layering we want to demonstrate.
- Flask would require us to assemble validation, docs and DI manually, adding noise.

**SQLAlchemy instead of raw SQL**

- Repositories still show real SQL concepts (transactions, constraints, `UPDATE ... WHERE`), but the ORM
  handles mapping and relationships.
- `Session` makes the "one transaction per request" idea concrete.
- The same repository code can move to PostgreSQL by changing the URL and driver.

**Synchronous SQLAlchemy instead of async**

Async is an orthogonal performance concern. `AsyncSession` adds greenlet semantics, async fixtures and
async test clients, which would dominate the first phase. Sync endpoints run in FastAPI's thread pool and
are perfectly adequate for this workload. A later phase can introduce async where it has a concrete reason.

**SQLite instead of PostgreSQL**

- No installation, no credentials, no Docker.
- Foreign keys are supported when the `PRAGMA` is enabled (we do this on every connection).
- The database file is easy to delete when you want a clean slate.
- SQLite serializes writes, so concurrency demos are limited. That is acceptable here; the atomic
  `UPDATE ... WHERE stock >= :quantity` pattern is still demonstrated correctly.

**Integer cents instead of floats**

`0.1 + 0.2 != 0.3` in binary floating point. Prices must be exact. SQLite also has no exact `DECIMAL`
storage class, so storing `129.90` as a float would be silently lossy. We store `12990` and expose a
`Decimal` at the API boundary.

**Pydantic schemas as DTOs**

In a small layered app, using one Pydantic model for both HTTP validation and service input removes a
mapping layer that would teach nothing yet. The trade-off — the service API is coupled to the HTTP
contract — is documented in [Disadvantages](#20-disadvantages) and fixed in Phase 2.

**No dependency-injection container**

Explicit wiring in `app/api/deps.py` is readable and debuggable. A container would hide the object graph,
which is precisely what a learner needs to see.

---

## 8. Important Concepts

### Separation of Concerns (SoC)

Each layer answers one kind of question:

- **API:** "What HTTP status and JSON shape should this request produce?"
- **Service:** "Is this operation allowed, and what must happen together?"
- **Repository:** "How do I load or persist this aggregate?"
- **Model:** "What is the schema and what invariants does the database enforce?"

### Repository Pattern

A repository hides persistence details behind intention-revealing methods:

```python
# app/repositories/product_repository.py
def try_decrement_stock(self, product_id: int, quantity: int) -> bool:
    statement = (
        update(Product)
        .where(
            Product.id == product_id,
            Product.is_active.is_(True),
            Product.stock_quantity >= quantity,
        )
        .values(stock_quantity=Product.stock_quantity - quantity)
        .execution_options(synchronize_session="fetch")
    )
    return self.db.execute(statement).rowcount == 1
```

The method name describes the business operation. The caller does not need to know it is a conditional
`UPDATE`. Note what is **not** here: no commit, no payment, no "if stock is low, send an email".

There is intentionally **no generic `BaseRepository[T]`**. A generic CRUD repository encourages
`get_all`, `update_any` and leaksy abstractions; it also hides query intent. Concrete repositories are
longer but clearer.

### Dependency Injection

FastAPI resolves the graph at request time:

```python
# app/api/deps.py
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
```

Benefits:

- Routers do not construct their dependencies.
- Tests can override `get_db` or `get_payment_gateway` without patching module globals.
- The composition root is one file, so the object graph is easy to inspect.

### DTOs (Data Transfer Objects)

`CustomerCreate`, `CustomerUpdate`, `ProductRead`, `OrderRead` and `Page[T]` are DTOs. They:

- validate input at the HTTP boundary,
- serialize output consistently,
- keep ORM entities out of the JSON contract.

`Page[T]` is a generic Pydantic model:

```python
class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int
```

### Service layer and transaction boundaries

Services own the unit of work. Repositories call `add()` / `execute()` and may `flush()`, but never
`commit()`. For example, checkout creates an order, reserves stock, creates a payment, clears the cart and
writes a notification — all in one transaction, committed once by `OrderService.create`.

If the service raises before `commit()`, `get_db` closes the session and SQLAlchemy rolls back. If the
payment is declined, the service deliberately commits the failure record before raising so the decline is
visible in order history.

### Atomic stock reservation

The classic bug is check-then-act:

```python
if product.stock_quantity >= quantity:      # two requests can both pass
    product.stock_quantity -= quantity      # both subtract -> oversell
```

The database must be the arbiter:

```sql
UPDATE products
SET stock_quantity = stock_quantity - :quantity
WHERE id = :id
  AND is_active = 1
  AND stock_quantity >= :quantity;
```

If `rowcount == 0`, someone else won the race. The service rolls back the whole use case.

### Snapshotting prices

`order_items` stores `product_name`, `unit_price_cents` and `line_total_cents`. If the product price changes
tomorrow, historical orders must not change. The product row is a *reference*, not the source of truth for
past prices.

### Money in minor units

The database stores `price_cents` and `total_cents`. The API exposes `Decimal` values such as `"129.90"`.
Conversion is centralized in `app/money.py`; `to_cents` rejects fractional cents.

### Error translation

Services raise framework-independent exceptions:

```python
raise ConflictError(
    "Cart is empty",
    details={"reason": "empty_cart", "customer_id": customer_id},
)
```

Only `app/api/errors.py` knows that a `ConflictError` becomes HTTP 409. This makes the service reusable and
keeps HTTP vocabulary out of business code.

### Eager loading and the N+1 problem

When serializing a cart, every item needs its product. Lazy loading would run one query per item. The
repository loads the whole graph up front:

```python
select(Cart)
.options(selectinload(Cart.items).selectinload(CartItem.product))
.where(Cart.customer_id == customer_id)
```

The same idea applies to order items and payments.

### UTC timestamps

SQLite has no timezone-aware datetime type. `app/models/types.py` defines `UTCDateTime`, which stores naive
UTC and returns timezone-aware UTC. The API therefore serializes timestamps consistently with `Z`.

---

## 9. How Does a Request Travel Through the Application?

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant R as Order Router
    participant D as deps.py
    participant S as OrderService
    participant CR as CartRepository
    participant OR as OrderRepository
    participant PR as ProductRepository
    participant P as PaymentRepository
    participant G as SimulatedPaymentGateway
    participant N as NotificationService
    participant DB as SQLite

    C->>R: POST /customers/1/orders + payment DTO
    R->>D: Depends(get_order_service)
    D-->>R: OrderService + Session + repositories + gateway
    R->>S: create(customer_id=1, payload)
    S->>CR: get_by_customer(1)
    CR->>DB: SELECT cart + items + products
    DB-->>CR: rows
    CR-->>S: Cart aggregate

    S->>S: validate customer, cart, active products, stock
    S->>S: snapshot names/prices, compute total_cents
    S->>OR: add(order PENDING)
    S->>DB: flush (assign order id)

    loop each line
        S->>PR: try_decrement_stock(product_id, qty)
        PR->>DB: UPDATE ... WHERE stock >= qty
        DB-->>PR: rowcount 0 or 1
        PR-->>S: bool
    end

    S->>P: add(payment PENDING)
    S->>G: charge(amount, card, order ref)
    G-->>S: PaymentResult

    alt payment approved
        S->>S: payment SUCCESS, order CONFIRMED
        S->>CR: clear(cart)
        S->>N: notify_order_created()
        N->>DB: INSERT notification
        S->>DB: COMMIT
        S-->>R: Order
        R-->>C: 201 Created + OrderRead
    else payment declined
        S->>S: payment FAILED, order PAYMENT_FAILED
        S->>PR: restore stock
        S->>DB: COMMIT failure state
        S-->>R: raise PaymentDeclinedError
        R-->>C: 402 Payment Required + error envelope
    end
```

### A read request: `GET /api/v1/products?search=keyboard`

1. FastAPI validates `limit`, `offset`, `search` and `is_active` from the query string.
2. `get_product_service` builds a `ProductService` with a request-scoped session.
3. `ProductService.list` delegates to `ProductRepository.list`.
4. The repository builds one filtered query for the page and one `COUNT` query for the total.
5. The router converts each ORM `Product` into `ProductRead` and wraps them in `Page[ProductRead]`.
6. The response model serializes `Decimal` prices as strings.

Notice that the router contains no business rules and the service contains no HTTP concepts.

### The anti-pattern this prevents

If the checkout logic lived in the router, a background worker could not reuse it, a service test would
need an HTTP client, and the transaction boundary would be hidden in framework code. The layered version
is slightly longer, but the use case can be called from a script:

```python
order = order_service.create(customer_id=1, payload=order_create)
```

That is the payoff.

---

## 10. Step-by-Step Execution Flow

### Application startup

1. `uvicorn app.main:app` imports `app/main.py`.
2. `create_app()` configures logging, registers error handlers and includes routers under `/api/v1`.
3. The ASGI lifespan starts and calls `init_db()`.
4. `init_db()` imports `app.models` so every mapper is registered, then runs
   `Base.metadata.create_all()`.
5. SQLite creates `ecommerce.db` if it does not exist.

### Happy-path checkout

1. Client creates a customer. `CustomerService` normalizes the email, checks uniqueness, creates the
   customer **and its empty cart**, then commits.
2. Client creates a product. `ProductService` converts `"129.90"` to `12990` cents and commits.
3. Client adds two units to the cart. `CartService` validates the product and current stock, merges with an
   existing line if needed, commits and reloads the cart with eager-loaded items.
4. Client posts the cart to checkout with a card number.
5. `OrderService.create` validates the cart, snapshots prices, creates a `PENDING` order and flushes it.
6. It calls `ProductRepository.try_decrement_stock` per line. The conditional update prevents overselling.
7. It creates a `PENDING` payment, calls the simulated gateway, and receives a result.
8. On approval: payment becomes `SUCCESS`, order becomes `CONFIRMED`, the cart is cleared, a simulated
   notification row is added, and one `COMMIT` persists everything.
9. The router serializes `OrderRead` and returns `201`.

### Declined payment

1–7 are identical. The gateway returns `card_declined`.
8. Payment becomes `FAILED`, order becomes `PAYMENT_FAILED`, previously reserved stock is restored, and the
   failure state is committed.
9. The service raises `PaymentDeclinedError`.
10. `app/api/errors.py` maps it to `402` with `order_id` and `reason` in the error details.
11. The cart is kept so the customer can retry with another card (retrying is an exercise, not an endpoint).

### Cancellation

1. `OrderService.cancel` loads the order and checks it is `CONFIRMED`.
2. It performs a compare-and-set update: `UPDATE orders SET status='CANCELLED' WHERE id=:id AND
   status='CONFIRMED'`.
3. If the update affects zero rows, another request already changed the order; return `409`.
4. Stock is incremented for every order item.
5. The simulated gateway refunds the payment and its status becomes `REFUNDED`.
6. An `ORDER_CANCELLED` notification is recorded.
7. Commit; the router returns the refreshed order.

### Fulfilment status

`PATCH /orders/{id}/status` only allows `CONFIRMED -> SHIPPED -> DELIVERED`. Cancellation is not available
through this endpoint because it has financial and inventory side effects; it has its own use case.

---

## 11. Important Code Files Explained

| File | Responsibility | Why it exists |
|---|---|---|
| `app/main.py` | App factory, lifespan, router registration | Keeps application assembly in one place; tests can disable DDL |
| `app/database.py` | Engine, session factory, `get_db`, `init_db` | One place for connection and transaction lifecycle |
| `app/money.py` | Cents conversion | Prevents floating-point money bugs |
| `app/models/types.py` | `UTCDateTime` | SQLite drops timezones; this restores a consistent contract |
| `app/models/*.py` | Tables, constraints, relationships | Database invariants and aggregate shape |
| `app/schemas/*.py` | Validation and response shapes | Stable HTTP contract, generic pagination |
| `app/repositories/product_repository.py` | Product queries + atomic stock updates | Encapsulates the oversell-safe SQL |
| `app/repositories/order_repository.py` | Order queries + compare-and-set status | Prevents concurrent double transitions |
| `app/services/order_service.py` | Checkout, cancel, status, history | The core use cases and transaction boundary |
| `app/services/cart_service.py` | Cart rules | Merging, stock validation, totals |
| `app/services/exceptions.py` | Business error vocabulary | No HTTP dependency in services |
| `app/services/order_rules.py` | Pure transition map | Testable without database or HTTP |
| `app/services/payment_gateway.py` | Simulated provider | Deterministic approve/decline behavior |
| `app/services/notification_service.py` | Rendered simulated emails | Observable side effects through the API |
| `app/api/deps.py` | Composition root | Explicit object graph and test override points |
| `app/api/errors.py` | Exception → HTTP mapping | Consistent errors, no leaks |
| `app/api/routers/*.py` | HTTP translation | Thin controllers |

### The session dependency

```python
def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

`Session.close()` rolls back an uncommitted transaction. That is why a `ConflictError` raised in the middle
of checkout leaves no partial order behind.

`expire_on_commit=False` is set on the session factory so objects loaded before `commit()` can still be
serialized after it. Repositories still eager-load relationships to avoid accidental queries during
serialization.

### The checkout transaction

```python
try:
    order = Order(...)
    self.orders.add(order)
    self.db.flush()

    for product, quantity in lines:
        if not self.products.try_decrement_stock(product.id, quantity):
            raise ConflictError(...)

    payment = Payment(...)
    self.payments.add(payment)
    self.db.flush()

    result = self.gateway.charge(...)

    if not result.success:
        ...
        self.db.commit()
        raise PaymentDeclinedError(order_id=order.id, reason=reason)

    ...
    self.db.commit()
except PaymentDeclinedError:
    raise
except Exception:
    self.db.rollback()
    raise
```

The broad `except Exception: rollback` is a small transaction guard. It ensures a failed use case does not
leave the session dirty. The payment-decline branch is special because it **commits** the failure record
before raising; that is why it is re-raised without a rollback.

### The oversell guard

`ProductRepository.try_decrement_stock` is the single authoritative stock check. The service also performs
an early check to produce a friendly error message with the available quantity, but the database condition
is what actually prevents two winners.

### The cancellation guard

```python
transitioned = self.orders.try_transition(
    order_id,
    expected=OrderStatus.CONFIRMED,
    target=OrderStatus.CANCELLED,
    cancelled_at=utc_now(),
)
if not transitioned:
    raise ConflictError(...)
```

This is optimistic concurrency without a version column: the current status is the version. Only one of two
simultaneous cancellations can change the row, so stock can only be restored once.

### Why there is no generic repository

A `BaseRepository[T]` would hide the two most important queries in this project: the conditional stock
update and the compare-and-set status transition. Concrete repositories make those operations visible and
reviewable.

---

## 12. Database Design

### ER diagram

```mermaid
erDiagram
    CUSTOMERS ||--|| CARTS : owns
    CARTS ||--o{ CART_ITEMS : contains
    PRODUCTS ||--o{ CART_ITEMS : referenced_by
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : snapshot_of
    ORDERS ||--o| PAYMENTS : paid_by
    CUSTOMERS ||--o{ NOTIFICATIONS : receives
    ORDERS ||--o{ NOTIFICATIONS : triggers

    CUSTOMERS {
        int id PK
        string name
        string email UK
        string phone
        datetime created_at
        datetime updated_at
    }
    PRODUCTS {
        int id PK
        string name
        text description
        int price_cents
        int stock_quantity
        bool is_active
        datetime created_at
        datetime updated_at
    }
    CARTS {
        int id PK
        int customer_id UK FK
        datetime created_at
        datetime updated_at
    }
    CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id FK
        int quantity
    }
    ORDERS {
        int id PK
        int customer_id FK
        string status
        int total_cents
        datetime cancelled_at
        datetime created_at
        datetime updated_at
    }
    ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id FK
        string product_name
        int unit_price_cents
        int quantity
        int line_total_cents
    }
    PAYMENTS {
        int id PK
        int order_id FK
        int amount_cents
        string status
        string provider
        string provider_reference
        string failure_reason
    }
    NOTIFICATIONS {
        int id PK
        int customer_id FK
        int order_id FK
        string type
        string channel
        string recipient
        string subject
        text body
        string status
    }
```

### Tables and constraints

| Table | Important columns | Constraints / indexes |
|---|---|---|
| `customers` | `name`, `email`, `phone` | `email` unique + index |
| `products` | `price_cents`, `stock_quantity`, `is_active` | `price_cents > 0`, `stock_quantity >= 0`, name index |
| `carts` | `customer_id` | `customer_id` unique; one cart per customer |
| `cart_items` | `cart_id`, `product_id`, `quantity` | unique `(cart_id, product_id)`, `quantity > 0` |
| `orders` | `status`, `total_cents`, `cancelled_at` | `total_cents >= 0`, index `(customer_id, created_at)` |
| `order_items` | snapshot name/price/quantity | positive price, quantity and line total; `order_id` index |
| `payments` | `status`, `provider_reference`, `failure_reason` | `amount_cents > 0`; `order_id` index |
| `notifications` | `type`, `recipient`, `subject`, `body`, `status` | customer index |

Foreign keys use `ON DELETE CASCADE` for owned rows (cart items, order items, payments, notifications) and
`RESTRICT` where history must be preserved (orders referencing customers, order items referencing
products). SQLite only enforces these when `PRAGMA foreign_keys=ON`, which `app/database.py` enables on
every connection.

### Why prices are integers

- `price_cents = 12990` is exact.
- `Decimal` appears only at the boundary (`ProductRead.price`, `OrderRead.total`).
- The check constraint `price_cents > 0` prevents accidental free products.
- `line_total_cents` is stored on order items so historical totals are auditable even if rounding rules
  change later.

### Why order items are snapshots

An order is a historical fact. If the product is renamed, repriced or deactivated, the order must still show
what the customer actually bought. Keeping only `product_id` and joining at read time would rewrite history.

### Why cart totals are not stored

A cart total depends on current product prices and can change whenever a price changes. Storing it would
create a second source of truth that must be invalidated on every price update. It is computed in
`Cart.total_cents`. This is a deliberate contrast with CQRS read models in Phase 7.

### Why one cart per customer

The unique constraint on `carts.customer_id` makes "the customer's cart" unambiguous. The cart is created
with the customer, so `GET /cart` never needs a write side effect.

### Status values

`orders.status`: `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED`.

`PENDING` exists only inside the checkout transaction; clients normally see `CONFIRMED` or
`PAYMENT_FAILED`.

`payments.status`: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.

### No migrations in Phase 1

`create_all()` is convenient for a lab but not a deployment strategy: it cannot alter existing tables,
backfill data, or be reviewed like code. The README calls this out as a limitation, and Alembic is a
recommended exercise.

---

## 13. API Endpoints and Example Requests

Base URL: `http://127.0.0.1:8000/api/v1`

| Method | Path | Purpose | Success | Common errors |
|---|---|---|---|---|
| `POST` | `/customers` | Create customer + cart | `201` | `409` duplicate email, `422` invalid input |
| `GET` | `/customers/{id}` | Read customer | `200` | `404` |
| `PATCH` | `/customers/{id}` | Partial update | `200` | `404`, `409`, `422` |
| `POST` | `/products` | Create product | `201` | `422` |
| `GET` | `/products` | List/search products | `200` | `422` |
| `GET` | `/products/{id}` | Read product | `200` | `404` |
| `PATCH` | `/products/{id}` | Update product | `200` | `404`, `422` |
| `PATCH` | `/products/{id}/stock` | Set absolute stock | `200` | `404`, `422` |
| `GET` | `/customers/{id}/cart` | Read cart + total | `200` | `404` |
| `POST` | `/customers/{id}/cart/items` | Add or merge item | `200` | `404`, `409`, `422` |
| `PATCH` | `/customers/{id}/cart/items/{product_id}` | Set quantity | `200` | `404`, `409`, `422` |
| `DELETE` | `/customers/{id}/cart/items/{product_id}` | Remove item | `200` | `404` |
| `POST` | `/customers/{id}/orders` | Checkout + payment | `201` | `402`, `404`, `409`, `422` |
| `GET` | `/customers/{id}/orders` | Order history (paged) | `200` | `404`, `422` |
| `GET` | `/orders/{id}` | Order details | `200` | `404` |
| `POST` | `/orders/{id}/cancel` | Cancel + restore + refund | `200` | `404`, `409` |
| `PATCH` | `/orders/{id}/status` | `SHIPPED` / `DELIVERED` | `200` | `404`, `409`, `422` |
| `GET` | `/customers/{id}/notifications` | Inspect simulated emails | `200` | `404` |
| `GET` | `/health` | Liveness + DB check | `200` | — |

Interactive docs: <http://127.0.0.1:8000/docs>

### Example flow (bash / curl)

```bash
# 1. Customer (a cart is created automatically)
curl -X POST http://127.0.0.1:8000/api/v1/customers \
  -H "Content-Type: application/json" \
  -d '{
        "name": "Ada Lovelace",
        "email": "ada@example.com",
        "phone": "+90 555 000 0000"
      }'

# 2. Product
curl -X POST http://127.0.0.1:8000/api/v1/products \
  -H "Content-Type: application/json" \
  -d '{
        "name": "Mechanical Keyboard",
        "description": "Hot-swappable switches",
        "price": "129.90",
        "stock_quantity": 10
      }'

# 3. Add two units to the cart
curl -X POST http://127.0.0.1:8000/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id": 1, "quantity": 2}'

# 4. Inspect the cart
curl http://127.0.0.1:8000/api/v1/customers/1/cart

# 5. Checkout — approved card
curl -X POST http://127.0.0.1:8000/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{
        "payment": {
          "card_number": "4242 4242 4242 4242",
          "card_holder": "Ada Lovelace"
        }
      }'

# 6. Declined card (on a new cart) -> HTTP 402
curl -X POST http://127.0.0.1:8000/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{
        "payment": {
          "card_number": "4000 0000 0000 0002",
          "card_holder": "Ada Lovelace"
        }
      }'

# 7. Cancel an order -> stock restored + payment refunded
curl -X POST http://127.0.0.1:8000/api/v1/orders/1/cancel

# 8. Fulfilment status
curl -X PATCH http://127.0.0.1:8000/api/v1/orders/1/status \
  -H "Content-Type: application/json" \
  -d '{"status": "SHIPPED"}'

# 9. History and notifications
curl "http://127.0.0.1:8000/api/v1/customers/1/orders?limit=20&offset=0"
curl "http://127.0.0.1:8000/api/v1/customers/1/orders?status=CANCELLED"
curl "http://127.0.0.1:8000/api/v1/customers/1/notifications"
```

On Windows PowerShell, use `curl.exe` to avoid the `curl` alias for `Invoke-WebRequest`, or use
`Invoke-RestMethod`:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/customers `
  -ContentType "application/json" `
  -Body '{"name":"Ada Lovelace","email":"ada@example.com"}'
```

### Filter parameters

| Endpoint | Parameter | Default | Notes |
|---|---|---|---|
| `GET /products` | `limit` | `20` | 1–100 |
| | `offset` | `0` | ≥ 0 |
| | `search` | — | case-insensitive name search |
| | `is_active` | all | `true` / `false` |
| `GET /customers/{id}/orders` | `limit`, `offset` | `20`, `0` | newest first |
| | `status` | all | `OrderStatus` value |
| `GET /customers/{id}/notifications` | `limit`, `offset` | `20`, `0` | newest first |

---

## 14. Example Responses

### `201 Created` — customer

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": "+90 555 000 0000",
  "created_at": "2026-11-15T18:14:51.455949Z",
  "updated_at": "2026-11-15T18:14:51.455954Z"
}
```

### `201 Created` — product

```json
{
  "id": 1,
  "name": "Mechanical Keyboard",
  "description": "Hot-swappable switches",
  "price": "129.90",
  "stock_quantity": 10,
  "is_active": true,
  "created_at": "2026-11-15T18:14:51.473427Z",
  "updated_at": "2026-11-15T18:14:51.473430Z"
}
```

### `200 OK` — cart

```json
{
  "id": 1,
  "customer_id": 1,
  "items": [
    {
      "product_id": 1,
      "product_name": "Mechanical Keyboard",
      "quantity": 2,
      "unit_price": "129.90",
      "line_total": "259.80"
    }
  ],
  "total": "259.80",
  "created_at": "2026-11-15T18:14:51.456675Z",
  "updated_at": "2026-11-15T18:14:51.456678Z"
}
```

### `201 Created` — confirmed order

```json
{
  "id": 1,
  "customer_id": 1,
  "status": "CONFIRMED",
  "total": "259.80",
  "items": [
    {
      "product_id": 1,
      "product_name": "Mechanical Keyboard",
      "quantity": 2,
      "unit_price": "129.90",
      "line_total": "259.80"
    }
  ],
  "payment": {
    "status": "SUCCESS",
    "provider": "simulated",
    "provider_reference": "SIM-A3D621AF8B89",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-11-15T18:14:51.517467Z"
  },
  "created_at": "2026-11-15T18:14:51.513877Z",
  "updated_at": "2026-11-15T18:14:51.519203Z",
  "cancelled_at": null
}
```

### `200 OK` — cancelled order

```json
{
  "id": 1,
  "customer_id": 1,
  "status": "CANCELLED",
  "total": "259.80",
  "items": [
    {
      "product_id": 1,
      "product_name": "Mechanical Keyboard",
      "quantity": 2,
      "unit_price": "129.90",
      "line_total": "259.80"
    }
  ],
  "payment": {
    "status": "REFUNDED",
    "provider": "simulated",
    "provider_reference": "SIM-A3D621AF8B89",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-11-15T18:14:51.517467Z"
  },
  "created_at": "2026-11-15T18:14:51.513877Z",
  "updated_at": "2026-11-15T18:16:02.001724Z",
  "cancelled_at": "2026-11-15T18:16:02.001532Z"
}
```

### `200 OK` — paginated order history

```json
{
  "items": [
    {
      "id": 2,
      "customer_id": 1,
      "status": "CONFIRMED",
      "total": "129.90",
      "items": [
        {
          "product_id": 1,
          "product_name": "Mechanical Keyboard",
          "quantity": 1,
          "unit_price": "129.90",
          "line_total": "129.90"
        }
      ],
      "payment": {
        "status": "SUCCESS",
        "provider": "simulated",
        "provider_reference": "SIM-8C1E42A90F30",
        "failure_reason": null,
        "amount": "129.90",
        "created_at": "2026-11-15T18:20:10.014221Z"
      },
      "created_at": "2026-11-15T18:20:10.011002Z",
      "updated_at": "2026-11-15T18:20:10.015441Z",
      "cancelled_at": null
    }
  ],
  "total": 2,
  "limit": 1,
  "offset": 1
}
```

### `402 Payment Required` — declined payment

```json
{
  "error": {
    "code": "payment_declined",
    "message": "Payment was declined",
    "details": {
      "order_id": 2,
      "reason": "card_declined"
    }
  }
}
```

### `409 Conflict` — insufficient stock

```json
{
  "error": {
    "code": "conflict",
    "message": "Only 1 unit(s) of 'Mechanical Keyboard' are available",
    "details": {
      "reason": "insufficient_stock",
      "product_id": 1,
      "requested": 2,
      "available": 1
    }
  }
}
```

### `200 OK` — simulated notifications

```json
{
  "items": [
    {
      "id": 2,
      "order_id": 1,
      "type": "ORDER_CANCELLED",
      "channel": "email",
      "recipient": "ada@example.com",
      "subject": "Your order #1 has been cancelled",
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the layered architecture lab.",
      "status": "SENT",
      "created_at": "2026-11-15T18:16:02.001812Z"
    }
  ],
  "total": 2,
  "limit": 20,
  "offset": 0
}
```

---

## 15. Error Handling

### One envelope for everything

```json
{
  "error": {
    "code": "conflict",
    "message": "Cart is empty",
    "details": {
      "reason": "empty_cart",
      "customer_id": 1
    }
  }
}
```

- `code` is a stable, machine-readable identifier.
- `message` is human-readable and safe to show.
- `details` carries structured context and can be `null`.

### Mapping table

| Exception / situation | HTTP | `error.code` |
|---|---|---|
| `NotFoundError` | `404` | `not_found` |
| `ConflictError` | `409` | `conflict` |
| `PaymentDeclinedError` | `402` | `payment_declined` |
| Pydantic `RequestValidationError` | `422` | `validation_error` |
| Database `IntegrityError` | `409` | `conflict` (`details.reason = constraint_violation`) |
| Unknown route / wrong method | `404` / `405` | `not_found` / `method_not_allowed` |
| Unhandled exception | `500` | FastAPI default response |

### Why services do not raise `HTTPException`

`HTTPException` is a FastAPI class. Importing it into the service layer would:

- make the business logic unusable from a worker or CLI,
- couple error semantics to HTTP,
- make unit tests assert framework behavior instead of business behavior.

Instead, services raise `NotFoundError`, `ConflictError` and `PaymentDeclinedError`, and one file translates
them.

### Validation errors

FastAPI/Pydantic produces detailed validation output. We keep only the useful fields:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {
      "errors": [
        {
          "loc": ["body", "payment", "card_number"],
          "msg": "Value error, card_number must contain digits only",
          "type": "value_error"
        }
      ]
    }
  }
}
```

### What is intentionally not handled

- **Unhandled exceptions** are not wrapped in the envelope. FastAPI returns its default 500 response and
  logs the traceback. A production system would add a catch-all handler with request IDs and monitoring,
  but swallowing errors during development hides bugs.
- **Authentication errors** do not exist because there is no auth in Phase 1.
- **Idempotency** is not implemented. Two identical `POST /orders` requests create two orders. This is
  exactly the problem addressed in Phase 8.

---

## 16. Testing Strategy

### Test layout

```text
tests/
├── conftest.py                    # fresh in-memory DB, session factory, TestClient, services
├── helpers.py                     # create_customer / create_product / checkout ...
├── unit/
│   ├── test_money.py              # pure, no DB
│   ├── test_order_rules.py        # pure, no DB
│   ├── test_customer_service.py   # service + in-memory SQLite
│   ├── test_product_service.py
│   ├── test_cart_service.py
│   ├── test_inventory.py          # atomic conditional UPDATE behavior
│   └── test_order_service.py      # checkout, decline, cancel, status
└── api/
    ├── test_customers_api.py
    ├── test_products_api.py
    ├── test_carts_api.py
    ├── test_orders_api.py
    ├── test_notifications_api.py
    └── test_health_api.py
```

Current suite: **87 tests**, all passing.

### The test database

Each test gets a new in-memory SQLite engine using `StaticPool` so all sessions share the same database:

```python
test_engine = build_engine("sqlite://", poolclass=StaticPool)
Base.metadata.create_all(test_engine)
```

The API tests create the app with `create_app(init_database=False)` and override `get_db`:

```python
application.dependency_overrides[get_db] = override_get_db
```

This is why tests never create or modify `ecommerce.db`.

### What is a true unit test here?

`test_money.py` and `test_order_rules.py` are genuine unit tests: no database, no HTTP, no framework.

The service tests use a real database. Technically they are integration tests, but they are still fast and
they test one layer at a time. This is an honest limitation of Phase 1: because services depend on concrete
repositories and a SQLAlchemy `Session`, there is no seam to substitute an in-memory fake repository.
Phase 2 introduces repository interfaces, which makes isolated use-case tests possible.

### What the tests prove

| Area | Examples |
|---|---|
| Money safety | exact conversion, rejection of fractional cents |
| Customer rules | email normalization, duplicate detection, partial updates, clearing phone |
| Product rules | pagination, search, activation filter, stock setting |
| Cart rules | merge, quantity changes, removal, totals, stock boundaries, price changes |
| Inventory | conditional decrement, inactive product rejection, restoration |
| Checkout | snapshotting, stock reservation, cart clearing, payment success |
| Payment failure | `PAYMENT_FAILED`, stock restored, cart preserved, no notification |
| Overselling | two customers competing for the last unit |
| Cancellation | stock restored once, refund, cancellation notification |
| Transitions | valid fulfilment path, invalid skips, cancellation restrictions |
| API contract | status codes, error envelope, validation details, pagination |
| Observability | simulated notifications readable via API |

### Running the tests

```bash
pytest
# or, without activating the environment:
.\.venv\Scripts\python.exe -m pytest        # Windows
.venv/bin/python -m pytest                  # macOS / Linux
```

Useful variants:

```bash
pytest tests/unit -q
pytest tests/api -q
pytest -k "checkout or cancel" -v
```

### A note on the deprecation warning

On the tested environment, Starlette emits a warning that `TestClient` should eventually move from `httpx`
to `httpx2`. The suite passes; this is an upstream migration notice, not an application error.

---

## 17. How to Run Locally

### Requirements

- Python 3.12 or newer (tested on 3.14.10)
- No Docker, no PostgreSQL, no Redis, no RabbitMQ

### Windows (PowerShell)

```powershell
cd 01-layered-architecture

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt

copy .env.example .env

python -m uvicorn app.main:app --reload
```

If PowerShell blocks activation scripts:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### macOS / Linux

```bash
cd 01-layered-architecture

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env

python -m uvicorn app.main:app --reload
```

### What starts

| URL | Purpose |
|---|---|
| <http://127.0.0.1:8000/docs> | Swagger UI |
| <http://127.0.0.1:8000/redoc> | ReDoc |
| <http://127.0.0.1:8000/openapi.json> | OpenAPI schema |
| <http://127.0.0.1:8000/health> | DB health check |

On first startup, `init_db()` creates `ecommerce.db` in the project directory. The file is gitignored.

### Reset the database

Stop the server, delete the file, start again:

```powershell
Remove-Item ecommerce.db
python -m uvicorn app.main:app --reload
```

```bash
rm ecommerce.db
python -m uvicorn app.main:app --reload
```

### Configuration

`.env` is optional; the defaults work out of the box.

```dotenv
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO
```

To use PostgreSQL later, change `DATABASE_URL` and install a driver. The application code does not need to
change because all access goes through SQLAlchemy. (Testing that claim is a recommended exercise.)

---

## 18. Common Mistakes

### 1. Putting business logic in the router

```python
# wrong: stock, payment and email rules in the HTTP layer
@router.post("/customers/{id}/orders")
def checkout(...):
    if not cart.items:
        raise HTTPException(400, "empty")
    ...
```

The rule cannot be reused from a worker, and every new transport duplicates it. Keep routers thin.

### 2. Committing inside repositories

If every repository method commits, a multi-step use case has no atomic boundary: the order can be saved
while stock reservation fails. Services own commits; repositories only participate in the transaction.

### 3. Check-then-update stock

```python
if product.stock_quantity >= qty:
    product.stock_quantity -= qty
```

Two concurrent requests can both pass the check. Use a conditional `UPDATE ... WHERE stock >= qty` and
check `rowcount`.

### 4. Using floats for money

`0.1 + 0.2 != 0.3`. Store integer cents and convert at the boundary.

### 5. Forgetting price snapshots

Joining `order_items` to `products` at read time rewrites history after a price change. Snapshot the name and
price.

### 6. Storing the cart total

The total depends on current prices. A stored total needs invalidation on every price change and is a second
source of truth. Compute it.

### 7. Treating the cart as a stock reservation

If adding to the cart reserved stock, abandoned carts would lock inventory forever. Reserve atomically at
checkout.

### 8. Cancelling through the generic status endpoint

Cancellation has side effects: stock restoration, refund, notification, timestamp. It deserves its own use
case and its own endpoint.

### 9. Sending emails inside a database transaction

This phase does it for simplicity: the notification row is written in the same transaction. In production,
an SMTP/API call can time out after the order commits, or succeed while the transaction rolls back. Phase 5
and Phase 8 replace this with asynchronous delivery and the Outbox pattern. Know that this is a deliberate
smell, not a best practice.

### 10. Lazy-loading during serialization

Without `selectinload`, returning an order with items triggers one query per item after the request handler
returns. Eager-load aggregates in the repository.

### 11. Catching every exception and returning 500

A broad `except Exception: return {"error": "something went wrong"}` hides bugs and loses logs. Translate
known business errors; let unknown errors surface during development.

### 12. Exposing database errors

Returning raw `IntegrityError` messages leaks table and column names. Log them and return a generic conflict.

### 13. Building a generic CRUD repository

`BaseRepository[T]` looks elegant and then grows `get_by_filters`, `exists_any`, and leaky query objects.
Concrete repositories express intent.

### 14. Assuming `create_all()` is a migration tool

It creates missing tables; it does not alter existing ones. Use Alembic before a schema reaches other
people.

### 15. Forgetting idempotency

A retried `POST /orders` creates a second order and charges twice. The current API has no idempotency key.
That is a known gap, fixed in Phase 8.

### 16. Trusting client-side totals

The client never sends the total; the server computes it from snapshots and current prices. Never trust a
price or total supplied by the caller.

### 17. Reusing one `Session` across threads or requests

SQLAlchemy sessions are not thread-safe. One session per request keeps transactions isolated and avoids
surprising cross-request state.

---

## 19. Advantages

- **Easy to understand.** The request path is a straight line: router → service → repository → model.
- **Clear ownership.** HTTP code, business rules and SQL live in different directories.
- **Testable business rules.** Services can be called without HTTP; pure rules need no database at all.
- **Consistent API contract.** Pydantic DTOs and one error envelope keep responses predictable.
- **Explicit transactions.** One commit per use case is easy to locate and reason about.
- **Replaceable infrastructure in practice.** Swapping SQLite for PostgreSQL requires configuration, not a
  rewrite, because all access is through SQLAlchemy.
- **Low ceremony.** No containers, no message broker, no multiple services, no deployment topology.
- **Good default for CRUD-heavy products.** Most internal tools and MVPs fit this shape.
- **Excellent teaching baseline.** The limitations of the style become visible, which motivates Clean and
  Hexagonal architecture.

---

## 20. Disadvantages

- **Services depend on SQLAlchemy.** `Session` appears in service constructors, so business logic is tied to
  the ORM and cannot be tested with pure fakes.
- **ORM models double as domain entities.** Database concerns (columns, relationships) and business concepts
  are the same objects.
- **DTOs are HTTP schemas.** Changing the API contract can change the service input type.
- **Concrete repositories.** There are no interfaces, so substitution requires subclassing or monkeypatching.
- **Layer leakage is easy.** Nothing prevents a router from importing a repository; only discipline does.
- **Fat service risk.** As use cases grow, services can become large orchestrators with too many
  dependencies.
- **Anemic domain model.** Most behavior lives in services; entities are mostly data containers with a few
  computed properties.
- **The payment call runs inside a transaction.** A real provider call would create a dual-write problem.
- **No background processing.** Notifications and refunds are synchronous simulations.
- **SQLite concurrency limits.** Writes serialize, so true parallel checkout behavior cannot be demonstrated
  locally.
- **No migration story.** `create_all()` is not suitable for evolving production schemas.

---

## 21. When Should We Use This Architecture?

Layered architecture is a strong choice when:

- the application is a **CRUD-heavy business system** (admin panels, internal tools, order management);
- the team is small and the domain is not extremely complex;
- you want a **single deployable** with a simple operational story;
- most use cases are request/response and fit comfortably in one transaction;
- the database is relational and SQLAlchemy-style ORM access is acceptable;
- fast onboarding matters more than theoretical purity;
- you want a foundation that can later be refactored into Clean, Hexagonal or modular monolith form.

Real-world examples: internal ERP modules, booking backends, early-stage SaaS products, APIs in front of a
single relational database.

---

## 22. When Should We NOT Use This Architecture?

Avoid or reconsider it when:

- the domain has **complex invariants** that need to live in a framework-independent model;
- you must support **multiple transports** (HTTP, gRPC, CLI, workers) with the same use cases;
- the same business rules must run against **multiple storage technologies**;
- you want to test use cases **without a database**;
- different subdomains have **different consistency or scaling requirements**;
- you need **asynchronous processing**, retries and event-driven integration;
- multiple teams need **independent deployment**;
- the service layer is already turning into a set of god-objects with dozens of dependencies;
- you are in a regulated environment that requires strict separation between domain and infrastructure.

In those cases, Phase 2 (Clean Architecture), Phase 3 (Hexagonal), Phase 4 (Modular Monolith) or Phase 6
(Microservices) may be a better fit — and the comparison will be grounded in the same business requirements.

---

## 23. Comparison With Previous Implementations

This is the first implementation, so there is no earlier phase to compare against. The useful comparison is
with the **unstructured alternative** and with where the next phases will change the design.

### Phase 1 vs. "no architecture"

| Concern | No architecture (logic in controllers) | Phase 1 |
|---|---|---|
| Business rules | Scattered across endpoints | Centralized in services |
| SQL | Inline in handlers | Repositories |
| Reuse | Copy-paste between endpoints | One use-case method |
| Tests | Need HTTP for everything | Service tests + pure unit tests |
| Transactions | Implicit and inconsistent | One commit per use case |
| Errors | Ad-hoc dictionaries | One envelope + exception mapping |
| Change impact | High | Contained by layer |

### What will change in Phase 2 (preview, not implemented here)

| Phase 1 | Clean Architecture direction |
|---|---|
| Services import `Session` | Use cases depend on repository interfaces |
| ORM models are entities | Domain entities have no SQLAlchemy |
| Pydantic schemas are service inputs | Application DTOs/commands are separate |
| Concrete repositories | Ports/interfaces with adapters |
| Service tests need SQLite | Use cases can be tested with in-memory fakes |
| Payment gateway is a concrete class | Outbound port with replaceable adapters |

The point of Phase 1 is to feel these limitations in working code before abstracting them. If we started
with interfaces everywhere, the reason for them would be invisible.

---

## 24. Further Learning Exercises

### Small changes

1. Add a `reason` field to cancellation and store it on the order.
2. Add `DELETE /customers/{id}/cart` to clear a cart.
3. Add product `min_stock` and report products below the threshold.
4. Add cursor pagination for products and compare it with offset pagination.
5. Add a `GET /customers` list endpoint with search.

### Deeper changes

6. **Retry a declined payment:** add `POST /orders/{id}/pay` for `PAYMENT_FAILED` orders. Think about stock,
   cart state, and duplicate-payment risks first.
7. **Idempotency keys:** make `POST /orders` idempotent with an `Idempotency-Key` header. What storage and
   expiry policy do you need?
8. **Optimistic locking:** add a `version` column to products and implement decrement with a version check.
   Compare it with the conditional `UPDATE`.
9. **Alembic:** replace `create_all()` with an initial migration, then add a column through a second
   migration.
10. **PostgreSQL:** run the same tests against PostgreSQL. What breaks? What SQLite behavior were you
    accidentally relying on?
11. **Repository interfaces:** extract protocols for repositories and test `OrderService` with in-memory
    fakes. This is the bridge to Phase 2.
12. **Async SQLAlchemy:** convert one endpoint to `AsyncSession` and measure the impact on complexity,
    fixtures and readability.
13. **Authentication:** add a customer identity and ensure a customer can only read their own orders. Where
    does authorization belong?
14. **Contracts:** add response schema snapshots or OpenAPI contract tests.
15. **Observability:** add request IDs, structured logs, and a metric for payment declines.

### Architecture experiments

16. Move `SimulatedPaymentGateway` behind a `Protocol` and write a test that swaps it without touching
    `OrderService`.
17. Split `NotificationService` into a port and two adapters: database-simulated and log-only. What changed
    in the service?
18. Introduce a `UnitOfWork` that owns commit/rollback and remove the session from services.
19. Simulate a crash between `gateway.charge()` and `commit()`. What data is lost? Write down why an Outbox
    or Saga is needed.
20. Draw the dependency graph of the project with `pydeps` or a simple import parser. Find any accidental
    upward dependency.

---

### Where to look first

If you only read five files, read these:

1. `app/services/order_service.py` — the core use case and transaction boundary.
2. `app/repositories/product_repository.py` — the oversell-safe stock update.
3. `app/api/deps.py` — the explicit object graph.
4. `app/models/order.py` — snapshots, constraints and state.
5. `tests/unit/test_order_service.py` — how the business rules are verified.

Then open <http://127.0.0.1:8000/docs> and run the flow end to end.
