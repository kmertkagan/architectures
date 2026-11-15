# Phase 2 — Clean Architecture

An educational E-Commerce / Order Management API built with **FastAPI, SQLAlchemy, Pydantic and SQLite**.

This is the second implementation in the Software Architecture Learning Lab. Phase 1 organized code by
technical layer: router → service → repository → model. Phase 2 keeps the same features and the same HTTP
contract but reorganizes the code around **distance from the domain**:

```text
presentation  →  application  →  domain
                       ↑
                infrastructure (adapters)
```

The domain knows nothing about FastAPI, SQLAlchemy or Pydantic. Use cases know the domain and their own
ports. Frameworks and the database live at the edge. A test enforces this rule, so the diagram cannot
quietly become a lie.

The goal is not more features. The goal is to feel what **dependency inversion** buys: business rules that
survive framework changes, and use cases that can be tested without a database.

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

| Capability | Behavior |
|---|---|
| Customers | Create, read, partially update. One cart per customer. |
| Products | Create, list, search, read, update, set stock. |
| Cart | Add, merge, change quantity, remove, compute total from current prices. |
| Checkout | Convert cart to order, snapshot prices, reserve stock, simulate payment. |
| Payments | Simulated provider: approve, decline, store reference, refund on cancellation. |
| Orders | Details, history, cancellation, fulfilment status transitions. |
| Inventory | Atomic reservation, restoration on decline/cancel, oversell prevention. |
| Notifications | Simulated emails recorded and inspectable through the API. |

### Shared business rules

These rules are identical to Phase 1. Keeping them identical is what makes the comparison fair.

1. **Money is exact.** Stored as integer minor units, exposed as `Decimal`.
2. **Order history is immutable.** Order lines snapshot the product name and unit price.
3. **The cart is intent, not a reservation.** Stock is reserved only at checkout.
4. **Overselling is impossible.** Stock reservation is atomic at the storage level.
5. **A declined payment must not consume stock.** It is restored before the failure is reported.
6. **Cancellation happens once.** It restores stock and refunds the successful payment exactly once.
7. **Fulfilment is a state machine.** `CONFIRMED → SHIPPED → DELIVERED`; cancellation is a separate use
   case because it has inventory and financial side effects.
8. **The client never supplies prices or totals.** The server computes them.

### The payment simulation rule

No real gateway. Any card number ending in `0002` is declined; everything else is approved:

```text
4242 4242 4242 4242  -> approved
4000 0000 0000 0002  -> declined
```

### Scope boundaries

Deliberately absent:

- authentication and authorization,
- Docker / Compose / Kubernetes,
- a real payment provider or email provider,
- Alembic migrations (schema is created with `create_all()`),
- horizontal scaling, caching, message brokers.

Those belong to later phases. This phase isolates one lesson: **how to keep the domain independent of
delivery and persistence**.

---

## 2. What Problem Does This Architecture / Pattern Solve?

Phase 1's layered architecture is honest about layers but not about dependencies. A service imports
SQLAlchemy's `Session`, commits transactions, and sometimes returns ORM objects directly. That creates
three kinds of coupling.

### Problem 1: the business rule depends on the database library

A Phase 1 service looks roughly like this:

```python
from sqlalchemy.orm import Session
from app.models.order import Order

class OrderService:
    def __init__(self, db: Session, ...):
        self.db = db

    def create(self, customer_id: int, payload: OrderCreate) -> Order:
        # business rules and SQLAlchemy are mixed in one method
        ...
        self.db.commit()
        return order
```

Consequences:

- the rule cannot be executed without a database session;
- unit tests need SQLite and the ORM;
- swapping the ORM means editing business code;
- the service imports the framework, so the dependency direction points **outward**.

### Problem 2: the HTTP contract and the persistence model become the same object

When a router returns an ORM model and Pydantic serializes it with `from_attributes=True`, the API shape
is defined by database columns. Renaming a column or changing a relationship changes the public API by
accident. Database concerns leak into the contract.

### Problem 3: there is no explicit transaction boundary

If repositories commit, one business operation can accidentally produce several transactions. A failure
halfway through leaves inconsistent state. Phase 1 avoided most of this by convention, not by design.

### The anti-pattern this phase exists to prevent

```python
# DO NOT DO THIS: the domain imports the framework and the ORM
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.infrastructure.persistence.models import OrderModel

def cancel_order(db: Session, order_id: int) -> OrderModel:
    row = db.get(OrderModel, order_id)
    if row.status != "CONFIRMED":
        raise HTTPException(status_code=409)
    row.status = "CANCELLED"
    db.commit()
    return row
```

Everything is in one function: HTTP, SQL, transaction and business rule. The rule cannot be reused from
a CLI or a worker, and it cannot be tested without a running database.

### What Clean Architecture changes

| Concern | Phase 1 | Phase 2 |
|---|---|---|
| Business rules | Methods on ORM models and services | Domain entities and value objects |
| Orchestration | Service classes importing `Session` | Use-case classes depending on ports |
| Persistence | Repositories return ORM objects | Repositories map rows to domain entities |
| HTTP DTOs | Pydantic schemas double as service DTOs | Pydantic schemas only at the HTTP boundary |
| Transaction | Service calls `session.commit()` | Use case calls `UnitOfWork.commit()` |
| Errors | Service exceptions mapped in the API | Domain/application errors mapped in presentation |
| Tests | Most tests need a database | Domain tests are pure; use-case tests use fakes |

The point is not that Phase 1 is wrong. Phase 1 is cheaper to start and perfectly adequate for CRUD. The
point is that its coupling becomes expensive when the domain is long-lived or must support several
delivery mechanisms.

---

## 3. What Is the Architecture?

Clean Architecture is a set of concentric layers with one rule: **source-code dependencies point inward**.
Nothing in an inner layer may mention an outer layer.

### The layers

| Layer | Contains | May depend on |
|---|---|---|
| **Domain** | Entities, value objects, enums, domain errors, status rules | Nothing except the standard library and itself |
| **Application** | Use cases, commands, ports (`Protocol`), `UnitOfWork`, `PageResult` | Domain |
| **Infrastructure** | SQLAlchemy models, mappers, repositories, UnitOfWork, payment gateway, email sender, clock, health probe | Application ports, domain entities |
| **Presentation** | FastAPI routers, Pydantic schemas, dependency wiring, error handlers | Application use cases, domain entities |
| **Composition root** | `Container`, `build_container()`, `create_app()` | Everything; this is the only place allowed to know all concrete types |

### The dependency rule

```text
presentation ──▶ application ──▶ domain
      │                ▲
      └──▶ composition│
                      │
infrastructure ───────┘   (implements the ports the application owns)
```

- `domain` imports only `app.domain.*`.
- `application` imports only `app.domain.*`, `app.application.*`, and the standard library.
- `infrastructure` imports domain entities and application ports; it **implements** those ports.
- `presentation` imports use cases and domain entities; it never writes SQL.
- `composition.py` wires concrete adapters into use cases.
- `tests/test_architecture.py` parses imports and fails on violations.

### What each layer knows

**Domain**

- `Money` is an exact, non-negative amount in cents.
- `Email` normalizes itself once at construction.
- `Cart.add_product()` enforces availability and stock boundaries.
- `Order.cancel()` and `Order.transition_to()` enforce the state machine.
- Domain errors carry a `code`, a message and structured `details`.

**Application**

- One class per business operation: `CreateCustomerUseCase`, `CheckoutOrderUseCase`, …
- Commands are immutable dataclasses. `UNSET` distinguishes "field not sent" from "field sent as null".
- Ports are `typing.Protocol` definitions: repositories, `UnitOfWork`, `PaymentGateway`,
  `NotificationSender`, `Clock`, `HealthProbe`.
- A use case orchestrates: load → ask the domain → persist → commit → return a domain object.

**Infrastructure**

- `models.py`: dumb SQLAlchemy rows. No business methods.
- `mappers.py`: row ↔ domain translation.
- `repositories.py`: SQL, eager loading, atomic stock updates, compare-and-set status updates.
- `unit_of_work.py`: one session and one transaction shared by all repositories.
- `payments.py`, `notifications.py`, `clock.py`, `health.py`: simulated and system adapters.

**Presentation**

- Pydantic models validate HTTP input and serialize output.
- `from_entity()` classmethods map domain objects to HTTP DTOs explicitly.
- Routers translate HTTP to commands and call exactly one use case.
- `errors.py` is the only module that knows both the domain vocabulary and HTTP status codes.

### Deliberate simplifications

| Simplification | Why | What a production system would do |
|---|---|---|
| `create_all()` instead of migrations | Schema evolution is not this phase's lesson | Alembic with versioned migrations |
| Synchronous FastAPI endpoints | Keeps the use cases plain Python | Async endpoints and async ports |
| Simulated payment and email | Reproducible tests and demos | Provider SDKs, tokens, retries, idempotency keys |
| Single process, single SQLite file | Zero infrastructure | PostgreSQL, connection pooling, replicas |
| No authentication | Noise without changing the architectural comparison | OAuth2 / JWT at the edge |
| Notification recorded in the order transaction | Keeps the lab inspectable | Outbox + relay, because network I/O must not sit inside a DB transaction |

These are labeled as simplifications, not as best practices.

### WHY / WHAT / HOW / WHEN

| Question | Answer for this phase |
|---|---|
| **WHY** | To invert dependencies so business rules do not depend on FastAPI, SQLAlchemy or SQLite. |
| **WHAT** | A framework-free domain and application core, with ports implemented by outer adapters. |
| **HOW** | Entities + value objects in `domain`; use cases + `Protocol` ports in `application`; SQLAlchemy adapters + FastAPI adapters outside; a composition root wires them; an import test enforces the rule. |
| **WHEN** | When the domain is non-trivial, when multiple delivery mechanisms are plausible, or when the cost of database-dependent tests has become painful. |

---

## 4. Architecture Diagram

### Concentric layers

```mermaid
flowchart TB
    subgraph Outer["Frameworks & Drivers"]
        F1[FastAPI]
        F2[SQLAlchemy]
        F3[SQLite]
    end

    subgraph Adapters["Interface Adapters"]
        A1[Routers & Pydantic schemas]
        A2[Repositories & mappers]
        A3[Payment & email adapters]
    end

    subgraph App["Application"]
        U1[Use cases]
        U2[Commands & PageResult]
        U3[Ports / UnitOfWork]
    end

    subgraph Core["Domain"]
        D1[Entities]
        D2[Value objects]
        D3[Rules & domain errors]
    end

    Outer --> Adapters
    Adapters --> App
    App --> Core
```

The arrows show **allowed source dependencies**, not runtime calls. At runtime a request flows inward and
results flow outward, but code in the center never imports code from the outside.

### The dependency rule in detail

```mermaid
flowchart LR
    P[Presentation] --> A[Application]
    A --> D[Domain]
    I[Infrastructure] -. implements ports .-> A
    I --> D
    C[Composition root] --> P
    C --> A
    C --> I
```

- Presentation depends on application (use cases) and on domain types for mapping.
- Application depends only on domain.
- Infrastructure depends on application **ports** and domain entities.
- Composition is the only place that instantiates concrete adapters.
- The dotted arrow is the inversion: the application owns the interface, infrastructure supplies the
  implementation.

### Ports and adapters

```mermaid
flowchart LR
    subgraph Driving["Driving adapter"]
        HTTP[FastAPI routers]
    end

    subgraph Core["Application core"]
        UC[Use cases]
        P[[Ports]]
        UC --> P
    end

    subgraph Driven["Driven adapters"]
        SQL[(SQLAlchemy repositories)]
        PAY[Simulated payment gateway]
        MAIL[Simulated notification sender]
        CLOCK[System clock]
    end

    HTTP --> UC
    P -. implemented by .-> SQL
    P -. implemented by .-> PAY
    P -. implemented by .-> MAIL
    P -. implemented by .-> CLOCK
```

HTTP is a **driving** adapter (it starts a use case). Repositories, the gateway and the sender are
**driven** adapters (the use case calls them). The symmetry is the lesson Phase 3 makes explicit.

### Module-level view

```mermaid
flowchart TB
    main[app/main.py<br/>create_app]
    comp[app/composition.py<br/>build_container]
    deps[presentation/api/deps.py<br/>FastAPI dependency wiring]
    routers[presentation/api/routers]
    schemas[presentation/api/schemas]
    errors[presentation/api/errors.py]
    ucs[application/use_cases]
    ports[application/ports.py]
    domain[domain/entities + value_objects + rules]
    repos[infrastructure/persistence/repositories.py]
    uow[infrastructure/persistence/unit_of_work.py]
    adapters[infrastructure/payments.py<br/>notifications.py<br/>clock.py<br/>health.py]

    main --> comp
    main --> deps
    main --> routers
    routers --> schemas
    routers --> ucs
    deps --> ucs
    deps --> comp
    deps --> uow
    ucs --> ports
    ucs --> domain
    repos -. implements .-> ports
    uow --> repos
    adapters -. implements .-> ports
    errors --> domain
    errors --> ucs
```

---

## 5. Folder Structure

```text
02-clean-architecture/
├── app/
│   ├── domain/                         # the center: no frameworks
│   │   ├── entities/
│   │   │   ├── customer.py             # rename / change email / change phone
│   │   │   ├── product.py              # price, stock and availability invariants
│   │   │   ├── cart.py                 # merge, stock boundaries, derived total
│   │   │   ├── order.py                # snapshot lines, state machine, cancel
│   │   │   ├── payment.py              # pending / success / failed / refunded
│   │   │   └── notification.py
│   │   ├── enums.py                    # order, payment and notification statuses
│   │   ├── exceptions.py               # DomainError, ValidationError, BusinessRuleViolation
│   │   ├── rules.py                    # allowed order status transitions
│   │   ├── value_objects.py            # Money, Email
│   │   └── __init__.py
│   │
│   ├── application/                    # orchestration and contracts
│   │   ├── commands.py                 # immutable inputs + UNSET sentinel
│   │   ├── common.py                   # PageResult[T]
│   │   ├── exceptions.py               # NotFoundError, ConflictError, PaymentDeclinedError
│   │   ├── ports.py                    # repository / UoW / gateway / sender / clock Protocols
│   │   ├── use_cases/
│   │   │   ├── base.py                 # UseCase(uow, clock)
│   │   │   ├── customers.py
│   │   │   ├── products.py
│   │   │   ├── carts.py
│   │   │   ├── orders.py               # checkout, cancel, history, status
│   │   │   └── notifications.py
│   │   └── __init__.py
│   │
│   ├── infrastructure/                 # adapters
│   │   ├── persistence/
│   │   │   ├── models.py               # SQLAlchemy rows only
│   │   │   ├── mappers.py              # row <-> domain
│   │   │   ├── repositories.py         # SQL, eager loading, atomic updates
│   │   │   └── unit_of_work.py         # one session, one transaction
│   │   ├── clock.py                    # SystemClock
│   │   ├── database.py                 # engine, SQLite pragmas, create_all
│   │   ├── health.py                   # DatabaseHealthProbe
│   │   ├── notifications.py            # SimulatedEmailSender
│   │   ├── payments.py                 # SimulatedPaymentGateway
│   │   └── __init__.py
│   │
│   ├── presentation/                   # delivery mechanism
│   │   └── api/
│   │       ├── routers/
│   │       │   ├── customers.py
│   │       │   ├── products.py
│   │       │   ├── carts.py
│   │       │   ├── orders.py
│   │       │   ├── notifications.py
│   │       │   └── health.py
│   │       ├── schemas/
│   │       │   ├── common.py           # Page[T], error envelope
│   │       │   ├── customer.py         # to_command() + from_entity()
│   │       │   ├── product.py
│   │       │   ├── cart.py
│   │       │   ├── order.py
│   │       │   ├── payment.py
│   │       │   └── notification.py
│   │       ├── deps.py                 # use-case factories per request
│   │       └── errors.py               # exception -> HTTP envelope
│   │   └── __init__.py
│   │
│   ├── composition.py                  # Container + build_container()
│   ├── config.py                       # pydantic-settings
│   ├── main.py                         # create_app()
│   └── __init__.py
│
├── tests/
│   ├── domain/                         # 35 pure tests
│   ├── application/                    # 38 use-case tests with fakes
│   ├── infrastructure/                 # 8 SQLAlchemy integration tests
│   ├── api/                            # 34 HTTP contract tests
│   ├── fakes.py                        # in-memory UoW, repos, gateway, sender
│   ├── helpers.py
│   ├── conftest.py
│   └── test_architecture.py            # 3 import-rule guards
│
├── .env.example
├── pytest.ini
├── requirements.txt
├── README.md
└── README.tr.md
```

The dependency direction is visible in the folder names. If a file in `domain/` imports from
`infrastructure/`, the architecture test fails before a reviewer has to notice.

---

## 6. Technologies Used

| Concern | Choice | Version constraint |
|---|---|---|
| Language | Python | 3.12+ (verified on 3.14) |
| Web framework | FastAPI | `>=0.115,<1.0` |
| ASGI server | Uvicorn | `>=0.30,<1.0` |
| ORM | SQLAlchemy 2.x | `>=2.0.30,<3.0` |
| Validation | Pydantic 2.x | `>=2.8,<3.0` |
| Settings | pydantic-settings | `>=2.4,<3.0` |
| Email validation | email-validator | `>=2.2,<3.0` |
| Database | SQLite | standard library driver |
| Tests | Pytest + HTTPX / TestClient | `pytest>=8.3,<9.0`, `httpx>=0.27,<1.0` |

### Technologies deliberately absent

- **Alembic.** Schema evolution is not the lesson here, and `create_all()` keeps setup small. Phase 1 and
  Phase 2 both document this as a limitation.
- **A dependency-injection container library.** `build_container()` and FastAPI dependencies are enough to
  make wiring explicit.
- **Docker.** Every phase runs as a local process.
- **Redis / RabbitMQ.** Not needed until caching and messaging phases.

---

## 7. Why Did We Choose These Technologies?

**Python 3.12+.** The architecture should be visible in the code. Python lets entities, protocols and use
cases read like the diagrams instead of disappearing under boilerplate.

**FastAPI.** It provides typed request parsing, dependency injection and OpenAPI generation. Crucially, it
can be kept entirely in `presentation/`. The framework is a delivery detail, not the application.

**SQLAlchemy 2.x.** Real transactions, constraints and conditional updates matter for the stock lesson.
SQLAlchemy also makes the adapter boundary honest: the ORM appears only in `infrastructure/persistence/`.

**Pydantic 2.x.** It validates HTTP input and serializes output. In this phase it is deliberately *not*
used for domain entities or application commands. The `to_command()` / `from_entity()` methods make the
translation explicit.

**SQLite.** Zero setup, and it supports the conditional `UPDATE ... WHERE stock >= n` that prevents
overselling. Its lack of a native timezone type is handled by a `UTCDateTime` decorator in the adapter.

**Pytest + HTTPX.** Fast in-process API tests, simple fixtures, and the ability to swap the container for
one built on an in-memory SQLite engine.

**`typing.Protocol` instead of ABCs.** Ports do not require adapters to inherit from anything. A fake is a
valid implementation as long as it has the right methods, which keeps tests and adapters loosely coupled.

### Alternatives considered

| Decision | Alternative | Why we did not choose it here |
|---|---|---|
| Framework-free domain | Active Record / ORM entities with business methods | Faster to write, but couples rules to SQLAlchemy and makes pure tests impossible |
| `Protocol` ports | Abstract base classes | More inheritance and import coupling; `Protocol` is structural and lighter |
| Hand-written mappers | Pydantic `from_attributes` everywhere | Pydantic in the domain or application would violate the dependency rule |
| One use case per class | One service with many methods | Simpler for small apps; hides dependencies and grows into a mini-monolith |
| Explicit composition root | Service locator / global container | Hidden dependencies, harder tests, framework leakage |

---

## 8. Important Concepts

### Dependency inversion

High-level policy (checkout rules) must not depend on low-level detail (SQL). Both depend on an
abstraction owned by the policy. In this phase the policy is the application layer, and the abstraction is
`UnitOfWork` / the repository protocols.

```python
# app/application/ports.py
class UnitOfWork(Protocol):
    customers: CustomerRepository
    products: ProductRepository
    carts: CartRepository
    orders: OrderRepository
    payments: PaymentRepository
    notifications: NotificationRepository

    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    def close(self) -> None: ...
```

The use case imports this protocol. SQLAlchemy never appears in the use case.

### Entities vs persistence models

A domain entity is a Python object with behavior and invariants. A persistence model is a database row.
They are allowed to differ.

```python
# domain: behavior and invariants
@dataclass(slots=True)
class Product:
    id: int | None
    name: str
    price: Money
    stock_quantity: int
    is_active: bool
    ...

    def set_stock(self, stock_quantity: int, now: datetime) -> None:
        if stock_quantity < 0:
            raise ValidationError("Stock cannot be negative")
        self.stock_quantity = stock_quantity
        self.touch(now)
```

```python
# infrastructure: a row, no workflow
class ProductModel(TimestampMixin, Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    price_cents: Mapped[int] = mapped_column(Integer)
    stock_quantity: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean)
```

`mappers.py` is the only place that knows both shapes.

### Value objects

`Money` and `Email` protect invariants at construction:

```python
@dataclass(frozen=True, slots=True)
class Money:
    cents: int

    def __post_init__(self) -> None:
        if not isinstance(self.cents, int):
            raise ValidationError("Money must be expressed in integer cents")
        if self.cents < 0:
            raise ValidationError("Money cannot be negative")

    @classmethod
    def from_amount(cls, amount: Decimal | str | int) -> "Money":
        ...
        if cents != cents.to_integral_value():
            raise ValidationError("Amount must have at most two decimal places")
        return cls(int(cents))
```

No use case has to remember to lowercase an email or validate that cents are integral.

### Use cases

One class per operation. Each `execute()` has a single reason to change.

```python
class GetOrderUseCase(UseCase):
    def execute(self, order_id: int) -> Order:
        order = self.uow.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)
        return order
```

The constructor injection is explicit:

```python
class UseCase:
    def __init__(self, uow: UnitOfWork, clock: Clock) -> None:
        self.uow = uow
        self.clock = clock
```

No service locator, no hidden global state.

### Commands and `UNSET`

PATCH needs three states per field: not sent, sent with a value, sent as null. Pydantic models know
`model_fields_set`, but the application layer must not import Pydantic. The solution is an immutable
command plus a sentinel:

```python
class _UnsetType:
    __slots__ = ()

UNSET: Final = _UnsetType()

@dataclass(frozen=True, slots=True)
class UpdateCustomer:
    customer_id: int
    name: str | _UnsetType = UNSET
    email: str | _UnsetType = UNSET
    phone: str | None | _UnsetType = UNSET
```

The HTTP schema decides which fields were present and builds the command accordingly. The use case checks
`is not UNSET` before applying a change.

### Ports and adapters

Ports are defined where they are used (application), not where they are implemented (infrastructure).
That is what makes the dependency point inward.

```python
class PaymentGateway(Protocol):
    provider_name: str

    def charge(
        self,
        *,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentResult: ...

    def refund(self, *, provider_reference: str | None, amount_cents: int) -> bool: ...
```

`SimulatedPaymentGateway` and `FakePaymentGateway` both satisfy it without inheriting from it.

### Unit of Work and transaction boundary

Repositories never commit. The use case decides when the business operation is complete.

```python
class SqlAlchemyUnitOfWork:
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
        self.session.close()
```

FastAPI creates one UnitOfWork per request and closes it in a `finally` block. Closing an uncommitted
session rolls back automatically.

### Composition root

The application layer cannot import infrastructure. Something outside both must wire them. That is
`composition.py`:

```python
def build_container(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
) -> Container:
    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    return Container(
        engine=engine,
        session_factory=factory,
        gateway=gateway or SimulatedPaymentGateway(),
        notification_sender=SimulatedEmailSender(clock),
        clock=clock,
        health_probe=DatabaseHealthProbe(factory),
    )
```

Because the container accepts an engine, session factory, gateway and clock, tests can replace every
external dependency without patching internals.

### Explicit DTO mapping

The presentation layer does not rely on `from_attributes` for domain objects. It maps explicitly:

```python
class CustomerRead(BaseModel):
    ...
    @classmethod
    def from_entity(cls, customer: Customer) -> "CustomerRead":
        return cls(
            id=customer.id,
            name=customer.name,
            email=customer.email.value,
            phone=customer.phone,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )
```

The API can evolve independently of the database and the domain.

### Domain errors vs HTTP status codes

The domain raises `ValidationError` or `BusinessRuleViolation`. The application raises `NotFoundError`,
`ConflictError` or `PaymentDeclinedError`. Neither imports FastAPI. `presentation/api/errors.py` maps them
to status codes and one JSON envelope.

### Atomic stock reservation

The adapter, not the domain, owns the race condition:

```python
statement = (
    update(ProductModel)
    .where(
        ProductModel.id == product_id,
        ProductModel.is_active.is_(True),
        ProductModel.stock_quantity >= quantity,
    )
    .values(stock_quantity=ProductModel.stock_quantity - quantity)
)
result = self.session.execute(statement)
return result.rowcount == 1
```

The database is the arbiter. `rowcount == 0` means another request won the race; the use case turns that
into a conflict and rolls back.

### Compare-and-set for status transitions

Cancellation and fulfilment use the current status in the `WHERE` clause, so two concurrent requests
cannot both succeed:

```python
update(OrderModel)
.where(OrderModel.id == order_id, OrderModel.status == expected)
.values(status=target)
```

The domain still decides whether the transition is legal. The adapter only makes the write conditional.

### WHY / WHAT / HOW / WHEN in this phase

- **WHY** keep the domain pure: rules outlive frameworks, databases and transports.
- **WHAT** entities + value objects, use cases + ports, adapters, composition root, HTTP mapping.
- **HOW** dependency inversion with `Protocol`; `UnitOfWork` for transactions; mappers for row/entity
  translation; explicit DTOs; an import test in CI.
- **WHEN** the domain is complex or long-lived, or when tests are slow because every rule needs a
  database.

---

## 9. How Does a Request Travel Through the Application?

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant R as FastAPI router
    participant S as OrderCreate schema
    participant UC as CheckoutOrderUseCase
    participant U as UnitOfWork
    participant DB as SQLite
    participant G as PaymentGateway
    participant N as NotificationSender

    C->>R: POST /api/v1/customers/1/orders
    R->>S: validate JSON
    S-->>R: Checkout command
    R->>UC: execute(command)
    UC->>U: customers.get(1)
    U->>DB: SELECT customer
    UC->>U: carts.get_by_customer(1)
    U->>DB: SELECT cart + items + products
    UC->>UC: validate availability and stock
    UC->>UC: Order.create() snapshots lines and total
    UC->>U: orders.add(order)
    U->>DB: INSERT order + items
    UC->>U: products.reserve_stock(product, qty)
    U->>DB: UPDATE products ... WHERE stock >= qty
    UC->>G: charge(amount, card, order reference)
    alt approved
        G-->>UC: PaymentResult(success, SIM-...)
        UC->>U: payment.mark_succeeded(), order.mark_confirmed()
        UC->>U: cart.clear(), notifications.add(...)
        UC->>U: commit()
        UC-->>R: Order
        R-->>C: 201 CONFIRMED
    else declined
        G-->>UC: PaymentResult(declined)
        UC->>U: payment.mark_failed(), order.mark_payment_failed()
        UC->>U: release_stock() for every line
        UC->>U: commit() failure record
        UC-->>R: PaymentDeclinedError
        R-->>C: 402 payment_declined
    end
```

The router does four things: validate, build a command, call one use case, map the result. It does not
know SQL, stock rules or payment rules.

### A read request: `GET /api/v1/products?search=keyboard`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant R as Product router
    participant UC as ListProductsUseCase
    participant U as UnitOfWork
    participant DB as SQLite

    C->>R: GET /api/v1/products?search=keyboard
    R->>UC: execute(ListProducts(...))
    UC->>U: products.list(...)
    U->>DB: SELECT ... WHERE name ILIKE '%keyboard%'
    DB-->>U: rows
    U-->>UC: PageResult[Product]
    UC-->>R: PageResult[Product]
    R->>R: ProductRead.from_entity() per item
    R-->>C: 200 Page[ProductRead]
```

Reads follow the same path. There is no shortcut from a router to SQLAlchemy.

### The anti-pattern this prevents

```python
# This does not exist in Phase 2.
@router.get("/products")
def list_products(db: Session = Depends(get_db)):
    return db.scalars(select(ProductModel)).all()
```

That shortcut would couple the HTTP contract to the persistence model and bypass validation and mapping.

---

## 10. Step-by-Step Execution Flow

### Application startup

1. `create_app()` reads settings through `get_settings()`.
2. If no container was passed, `build_container(settings)` creates the engine, session factory, gateway,
   notification sender, clock and health probe.
3. `create_app()` stores the container on `app.state.container`.
4. The FastAPI lifespan calls `init_database(container)` unless tests disabled it.
5. `init_db()` imports the persistence models (registering mappers) and runs `Base.metadata.create_all()`.
6. Routers are included under `/api/v1`; `/health` is outside the versioned prefix.

### Happy-path checkout

1. The router validates `OrderCreate`; `to_command()` produces a `Checkout` command.
2. `get_uow()` creates a `SqlAlchemyUnitOfWork` for this request.
3. `CheckoutOrderUseCase` loads the customer and cart through ports.
4. The use case validates product availability and current stock.
5. `Order.create()` snapshots product names and prices and computes the total with `Money`.
6. `orders.add(order)` inserts the order and its lines, assigning the order id.
7. Each line is reserved with a conditional `UPDATE`. A lost race raises a conflict and rolls back.
8. A `Payment` entity is created as `PENDING` and attached to the order.
9. The gateway charges the total. On success the payment becomes `SUCCESS` and the order `CONFIRMED`.
10. The cart is cleared and an `ORDER_CREATED` notification is recorded.
11. `commit()` makes the order, stock, payment, cart and notification changes durable together.
12. The use case reloads the order and returns a domain entity.
13. The router maps it with `OrderRead.from_entity()` and returns `201`.

### Declined payment

1. Stock has already been reserved.
2. The gateway returns a failure with a reason.
3. The payment becomes `FAILED`, the order becomes `PAYMENT_FAILED`.
4. `release_stock()` restores every reserved line.
5. `commit()` records the failed attempt.
6. The use case raises `PaymentDeclinedError`.
7. The presentation layer maps it to `402` with `code = payment_declined` and the order id.
8. The cart is intentionally kept so the customer can retry with another card.

### Cancellation

1. The order is loaded with its items and payment.
2. `order.cancel(now)` checks the state machine and sets `CANCELLED` + `cancelled_at`.
3. `orders.try_transition(expected=CONFIRMED, target=CANCELLED, cancelled_at=now)` performs a
   compare-and-set. A concurrent cancellation loses and gets a `409`.
4. Stock is released for every order line.
5. A successful payment is refunded through the gateway and marked `REFUNDED`.
6. An `ORDER_CANCELLED` notification is recorded.
7. `commit()` makes all of it durable.
8. The response is `200` with the cancelled order.

### Fulfilment status

1. The order is loaded.
2. `order.transition_to(target)` validates `CONFIRMED → SHIPPED → DELIVERED`.
3. `orders.try_transition(expected=current, target=target)` makes the write conditional.
4. An invalid transition raises `BusinessRuleViolation`, mapped to `409 invalid_transition`.
5. `PATCH /orders/{id}/status` can never cancel; cancellation is a separate use case.

---

## 11. Important Code Files Explained

### `app/domain/value_objects.py`

Defines `Money` and `Email`. `Money` stores integer cents and exposes a two-decimal `Decimal` view. It
rejects floats, negative values and fractional cents. `Email` trims and lowercases at construction and
validates the shape once.

Why it matters: every use case gets exact money and a normalized email without repeating validation.

Alternative: a money library or `Decimal` directly. We chose a value object so invalid money cannot exist.

### `app/domain/entities/order.py`

The order is the richest entity. `Order.create()` snapshots lines; `attach_payment()` links the attempt;
`cancel()` and `transition_to()` enforce the state machine.

```python
def cancel(self, now: datetime) -> None:
    if self.status == OrderStatus.CANCELLED:
        raise BusinessRuleViolation(
            "Order is already cancelled",
            details={"reason": "already_cancelled", "order_id": self.id},
        )
    if self.status != OrderStatus.CONFIRMED:
        raise BusinessRuleViolation(
            f"Order in status {self.status.value} cannot be cancelled",
            details={
                "reason": "invalid_transition",
                "current_status": self.status.value,
                "allowed_statuses": [OrderStatus.CONFIRMED.value],
            },
        )
    self.status = OrderStatus.CANCELLED
    self.cancelled_at = now
    self.touch(now)
```

The error details are intentionally structured: the presentation layer returns them unchanged, so clients
can react to `reason` without parsing prose.

### `app/application/ports.py`

The contract between the application and the outside world. Repositories return domain entities, never ORM
rows. `UnitOfWork` exposes the repositories and the transaction methods. `PaymentGateway`,
`NotificationSender`, `Clock` and `HealthProbe` are ports too.

This file is the dependency-inversion point. If it imports SQLAlchemy, the architecture is broken. The
guard test enforces that it does not.

### `app/application/use_cases/orders.py`

The checkout orchestration is the clearest illustration of the phase. It:

- loads through ports,
- asks the domain to validate and snapshot,
- reserves stock atomically,
- calls the payment port,
- records a notification,
- decides the transaction boundary,
- raises application errors instead of HTTP exceptions.

```python
if not result.success:
    reason = result.failure_reason or "declined"
    payment.mark_failed(reason, now)
    order.mark_payment_failed(now)
    for product, quantity in lines:
        self.uow.products.release_stock(product.id or 0, quantity)

    self.uow.orders.save(order)
    self.uow.payments.save(payment)
    self.uow.commit()
    raise PaymentDeclinedError(order_id=order.id, reason=reason)
```

Note the deliberate difference from Phase 1: Phase 1 also committed the failure record, but the
transaction boundary sat in a service that imported `Session`. Here the use case owns the boundary while
depending only on a protocol.

### `app/infrastructure/persistence/mappers.py`

Pure functions: `to_customer(row)`, `to_product(row)`, `to_cart(row)`, `to_order(row)`,
`to_notification(row)`, and `apply_*` functions for the reverse direction. No business rules, no queries.

Keeping mapping separate makes both sides testable and prevents ORM models from becoming domain objects by
accident.

### `app/infrastructure/persistence/repositories.py`

The SQL adapter. Two details deserve attention:

1. **Eager loading.** `selectinload(CartModel.items).selectinload(CartItemModel.product)` avoids the N+1
   queries that mapping every line would otherwise cause.
2. **Conditional writes.** `reserve_stock()` and `try_transition()` put the precondition in the `WHERE`
   clause.

```python
statement = (
    update(ProductModel)
    .where(
        ProductModel.id == product_id,
        ProductModel.is_active.is_(True),
        ProductModel.stock_quantity >= quantity,
    )
    .values(stock_quantity=ProductModel.stock_quantity - quantity)
)
result = self.session.execute(statement)
return result.rowcount == 1
```

### `app/infrastructure/persistence/unit_of_work.py`

One session, all repositories sharing it. `commit()`, `rollback()` and `close()` are the only transaction
operations the application can invoke. Closing an uncommitted session rolls back.

### `app/composition.py`

The composition root. It is the only module that knows `SimulatedPaymentGateway`,
`SimulatedEmailSender`, `DatabaseHealthProbe` and `SqlAlchemyUnitOfWork` together. Tests call
`build_container(...)` with an in-memory engine and a fake gateway.

### `app/presentation/api/schemas/customer.py`

Shows both directions of the boundary:

```python
def to_command(self) -> CreateCustomer:
    return CreateCustomer(name=self.name, email=str(self.email), phone=self.phone)

@classmethod
def from_entity(cls, customer: Customer) -> "CustomerRead":
    return cls(
        id=customer.id,
        name=customer.name,
        email=customer.email.value,
        ...
    )
```

`model_fields_set` is used only here to build a command with `UNSET` for unsent fields.

### `app/presentation/api/deps.py`

The FastAPI wiring. It creates one UnitOfWork per request and one use case per dependency. The use cases
receive the container's clock, gateway and sender, so the HTTP layer never instantiates infrastructure.

```python
def get_uow(container: Container = Depends(get_container)):
    uow = container.unit_of_work()
    try:
        yield uow
    finally:
        uow.close()
```

### `app/presentation/api/errors.py`

Maps domain and application errors to HTTP. It imports FastAPI, SQLAlchemy's `IntegrityError` and the two
inner error hierarchies. No inner module imports it.

### `tests/test_architecture.py`

The rule is enforced, not merely documented:

```python
def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules
```

If `app/domain/` imports `sqlalchemy` or `app/infrastructure`, the suite fails with the exact file and
module.

### Where to look first

1. `app/domain/entities/order.py` — the rules.
2. `app/application/ports.py` — the inversion.
3. `app/application/use_cases/orders.py` — the orchestration.
4. `app/infrastructure/persistence/repositories.py` — the adapter.
5. `app/presentation/api/schemas/customer.py` — the boundary mapping.
6. `tests/test_architecture.py` — the guard.

---

## 12. Database Design

The schema is intentionally the same as Phase 1. The architecture changed; the data model did not.

### ER diagram

```mermaid
erDiagram
    CUSTOMERS ||--|| CARTS : owns
    CUSTOMERS ||--o{ ORDERS : places
    CUSTOMERS ||--o{ NOTIFICATIONS : receives

    CARTS ||--o{ CART_ITEMS : contains
    PRODUCTS ||--o{ CART_ITEMS : referenced_by

    ORDERS ||--o{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : referenced_by
    ORDERS ||--o| PAYMENTS : has
    ORDERS ||--o{ NOTIFICATIONS : about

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
        int customer_id FK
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
        datetime created_at
        datetime updated_at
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
        datetime created_at
    }
```

### Tables and constraints

| Table | Important constraints |
|---|---|
| `customers` | `email` unique and indexed; lowercased by the `Email` value object |
| `products` | `price_cents > 0`; `stock_quantity >= 0` |
| `carts` | `customer_id` unique, one cart per customer |
| `cart_items` | unique `(cart_id, product_id)`; `quantity > 0` |
| `orders` | `total_cents >= 0`; index `(customer_id, created_at)` |
| `order_items` | `unit_price_cents > 0`; `quantity > 0`; `line_total_cents > 0` |
| `payments` | `amount_cents > 0`; one-to-one relationship with an order |
| `notifications` | indexed by customer; `order_id` nullable with `ON DELETE SET NULL` |

### Why prices are integers

SQLite has no exact `DECIMAL` storage class. Floating point makes `0.1 + 0.2 != 0.3`. Integer cents are
exact everywhere: in the database, in `Money`, and in arithmetic.

### Why order items are snapshots

`order_items.product_name`, `unit_price_cents` and `line_total_cents` are copied at checkout. The domain
`OrderItem` is a frozen snapshot. A later price change must not rewrite history.

### Why cart totals are not stored

`Cart.total` sums `CartItem.line_total`, and each line uses the product's current price. A stored total
would go stale as soon as a price changed. This is a deliberate trade-off: reads do more work, but the
cart is always correct.

### Why one cart per customer

The customer aggregate owns exactly one cart. `CreateCustomerUseCase` creates it in the same transaction,
so `GET /cart` never has to invent state.

### Status values

- `OrderStatus`: `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED`.
- `PaymentStatus`: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.
- `NotificationType`: `ORDER_CREATED`, `ORDER_CANCELLED`.
- `NotificationStatus`: `SENT`, `FAILED`.

SQLAlchemy stores enums as strings (`native_enum=False`, length 32), which keeps SQLite portable and
avoids PostgreSQL-only enum types.

### No migrations

`Base.metadata.create_all()` is used. This is acceptable for a lab that starts from an empty database and
is explicitly not a deployment strategy. Adding a column requires deleting the SQLite file.

A production system would use Alembic, and the infrastructure layer is the right place for it.

---

## 13. API Endpoints and Example Requests

The HTTP contract is **identical to Phase 1**: 14 paths and 19 operations.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/customers` | Create a customer and their cart |
| `GET` | `/api/v1/customers/{customer_id}` | Read a customer |
| `PATCH` | `/api/v1/customers/{customer_id}` | Partially update a customer |
| `POST` | `/api/v1/products` | Create a product |
| `GET` | `/api/v1/products` | List, paginate, search, filter |
| `GET` | `/api/v1/products/{product_id}` | Read a product |
| `PATCH` | `/api/v1/products/{product_id}` | Partially update a product |
| `PATCH` | `/api/v1/products/{product_id}/stock` | Set stock |
| `GET` | `/api/v1/customers/{customer_id}/cart` | Read the cart |
| `POST` | `/api/v1/customers/{customer_id}/cart/items` | Add or merge an item |
| `PATCH` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Change quantity |
| `DELETE` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Remove an item |
| `POST` | `/api/v1/customers/{customer_id}/orders` | Checkout |
| `GET` | `/api/v1/customers/{customer_id}/orders` | Order history |
| `GET` | `/api/v1/orders/{order_id}` | Read an order |
| `POST` | `/api/v1/orders/{order_id}/cancel` | Cancel and refund |
| `PATCH` | `/api/v1/orders/{order_id}/status` | Advance fulfilment |
| `GET` | `/api/v1/customers/{customer_id}/notifications` | List simulated emails |
| `GET` | `/health` | Service and database health |

### Example flow (bash / curl)

```bash
BASE=http://127.0.0.1:8000

# 1. Customer (a cart is created automatically)
curl -s -X POST $BASE/api/v1/customers \
  -H "Content-Type: application/json" \
  -d '{"name":"Ada Lovelace","email":"ada@example.com","phone":"555-0100"}'

# 2. Product
curl -s -X POST $BASE/api/v1/products \
  -H "Content-Type: application/json" \
  -d '{"name":"Mechanical Keyboard","price":"129.90","stock_quantity":10}'

# 3. Add two units to the cart
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":2}'

# 4. Inspect the cart
curl -s $BASE/api/v1/customers/1/cart

# 5. Checkout — approved card
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Declined card (on a non-empty cart) -> HTTP 402
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 7. Cancel an order -> stock restored + payment refunded
curl -s -X POST $BASE/api/v1/orders/1/cancel

# 8. Fulfilment status
curl -s -X PATCH $BASE/api/v1/orders/1/status \
  -H "Content-Type: application/json" \
  -d '{"status":"SHIPPED"}'

# 9. History and notifications
curl -s "$BASE/api/v1/customers/1/orders?limit=10&offset=0"
curl -s "$BASE/api/v1/customers/1/notifications"
```

### Filter parameters

| Endpoint | Parameter | Rules |
|---|---|---|
| `GET /products` | `limit` | 1–100, default 20 |
| | `offset` | ≥ 0, default 0 |
| | `search` | 1–100 characters, case-insensitive name match |
| | `is_active` | boolean |
| `GET /customers/{id}/orders` | `limit` | 1–100, default 20 |
| | `offset` | ≥ 0, default 0 |
| | `status` | one of the order statuses |
| `GET /customers/{id}/notifications` | `limit` | 1–100, default 20 |
| | `offset` | ≥ 0, default 0 |

---

## 14. Example Responses

### `201 Created` — customer

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": "555-0100",
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:00:00Z"
}
```

### `201 Created` — product

```json
{
  "id": 1,
  "name": "Mechanical Keyboard",
  "description": "Hot-swappable",
  "price": "129.90",
  "stock_quantity": 10,
  "is_active": true,
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:00:00Z"
}
```

Money is serialized as a decimal string with two places. It is never a JSON float.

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
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:05:00Z"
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
    "provider_reference": "SIM-444AD8CD6C16",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-01T10:05:00Z"
  },
  "created_at": "2026-01-01T10:05:00Z",
  "updated_at": "2026-01-01T10:05:00Z",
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
    "provider_reference": "SIM-444AD8CD6C16",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-01T10:05:00Z"
  },
  "created_at": "2026-01-01T10:05:00Z",
  "updated_at": "2026-01-01T10:10:00Z",
  "cancelled_at": "2026-01-01T10:10:00Z"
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
      "total": "259.80",
      "items": [],
      "payment": null,
      "created_at": "2026-01-01T10:10:00Z",
      "updated_at": "2026-01-01T10:10:00Z",
      "cancelled_at": null
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

(The abbreviated item above shows the envelope only; real responses always include order lines and
payment.)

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

The failed order remains readable at `GET /orders/{id}` with status `PAYMENT_FAILED`, and the cart still
contains the items.

### `409 Conflict` — insufficient stock

```json
{
  "error": {
    "code": "conflict",
    "message": "Only 2 unit(s) of 'Mechanical Keyboard' are available",
    "details": {
      "reason": "insufficient_stock",
      "product_id": 1,
      "requested": 3,
      "available": 2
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
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the clean architecture lab.",
      "status": "SENT",
      "created_at": "2026-01-01T10:10:00Z"
    }
  ],
  "total": 1,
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
    "code": "not_found",
    "message": "Customer 999 was not found",
    "details": {
      "resource": "customer",
      "id": 999
    }
  }
}
```

The same shape covers business errors, validation errors, HTTP errors and database constraint violations.
Clients can switch on `error.code` and inspect `error.details.reason`.

### Mapping table

| Source | Exception | HTTP | `error.code` |
|---|---|---|---|
| Domain | `ValidationError` | 422 | `validation_error` |
| Domain | `BusinessRuleViolation` | 409 | `conflict` |
| Application | `NotFoundError` | 404 | `not_found` |
| Application | `ConflictError` | 409 | `conflict` |
| Application | `PaymentDeclinedError` | 402 | `payment_declined` |
| FastAPI | `RequestValidationError` | 422 | `validation_error` |
| SQLAlchemy | `IntegrityError` | 409 | `conflict` with `reason = constraint_violation` |
| Starlette | `HTTPException` 404 | 404 | `not_found` |
| Starlette | `HTTPException` 405 | 405 | `method_not_allowed` |
| Starlette | other `HTTPException` | same | `http_error` |

### Why the inner layers do not raise `HTTPException`

The domain and application layers are framework-free. A CLI, a worker or a test can reuse them. Only
`presentation/api/errors.py` knows that `NotFoundError` means `404`.

### Validation errors

Pydantic rejects malformed requests before a use case runs. The handler preserves the error locations:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {
      "errors": [
        {
          "loc": ["body", "payment", "card_number"],
          "msg": "String should have at least 13 characters",
          "type": "string_too_short"
        }
      ]
    }
  }
}
```

Domain `ValidationError` uses the same status and code, so a value-object rejection is indistinguishable
from a request-shape rejection at the transport level. That is intentional: both are client errors.

### Database constraint races

Use cases pre-check duplicates, but two concurrent requests can still reach the unique constraint. The
`IntegrityError` handler logs the SQL and returns a generic `409`. It never leaks table or column names.

### What is intentionally not handled

- No retry policy for gateway failures.
- No idempotency keys for checkout or cancellation.
- No dead-letter queue, because there is no broker.
- No distinction between a declined card and a provider outage; both are failures in this simulation.

These are documented limitations, not hidden behavior. Later phases address them.

---

## 16. Testing Strategy

### Test layout

```mermaid
flowchart TB
    A["3 architecture tests<br/>import rules"]
    B["34 API tests<br/>FastAPI + in-memory SQLite"]
    C["8 infrastructure tests<br/>SQLAlchemy + in-memory SQLite"]
    D["38 application tests<br/>use cases + in-memory fakes"]
    E["35 domain tests<br/>pure entities and value objects"]

    E --> D --> C --> B --> A
```

| Suite | Count | What it proves | Dependencies |
|---|---:|---|---|
| `tests/domain` | 35 | Value objects, cart rules, order state machine, stock invariants | none |
| `tests/application` | 38 | Use-case orchestration, transactions, oversell prevention, notifications | in-memory fakes only |
| `tests/infrastructure` | 8 | Mapping, eager loading, cart item sync, atomic stock, rollback | in-memory SQLite |
| `tests/api` | 34 | HTTP contract, status codes, error envelope, OpenAPI parity | FastAPI + in-memory SQLite |
| `tests/test_architecture.py` | 3 | Domain/application import rules | source files only |
| **Total** | **118** | | |

### The test database

Every API or infrastructure test gets a fresh in-memory SQLite engine:

```python
@pytest.fixture()
def engine() -> Iterator[Engine]:
    test_engine = build_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(test_engine)
    try:
        yield test_engine
    finally:
        Base.metadata.drop_all(test_engine)
        test_engine.dispose()
```

`StaticPool` keeps one connection alive so the in-memory database is visible to every session. Tests never
touch `ecommerce.db`.

### Fakes instead of a database for use cases

`tests/fakes.py` implements every port in memory:

- `InMemoryUnitOfWork` owns all repositories.
- `commit()` stores a snapshot; `rollback()` restores the last committed snapshot.
- `InMemoryCartRepository` rehydrates each line from the product repository, like a JOIN.
- `InMemoryOrderRepository` rehydrates the payment from the payment repository, like a separate table.
- `FakePaymentGateway` reproduces the `0002` decline rule and records charges/refunds.
- `RecordingNotificationSender` composes messages without I/O.
- `FakeClock` advances one second per call, making timestamps deterministic.

This is the central testability claim of the phase. Phase 1's service tests needed SQLite. Phase 2's
use-case tests run in milliseconds with no database, no FastAPI and no network.

The fakes are intentionally faithful to the adapters: when a fake drifts, the API tests against real
SQLAlchemy catch the difference.

### Domain tests are true unit tests

No fixtures, no database, no framework. For example:

```python
def test_cart_total_uses_current_product_price() -> None:
    cart = _cart()
    product = make_product(price="10.00")
    cart.add_product(product, 2, NOW)

    product.price = Money.from_amount(Decimal("11.00"))

    assert cart.total.amount == Decimal("22.00")
```

### The architecture guard

```python
FORBIDDEN_IMPORTS = {
    "domain": (*FRAMEWORK_MODULES, "app.application", "app.infrastructure", "app.presentation"),
    "application": (*FRAMEWORK_MODULES, "app.infrastructure", "app.presentation"),
}
```

The test walks every `.py` file in the layer, parses imports with `ast`, and fails with
`<file> imports <module>` if a forbidden dependency appears. This is the difference between an
architecture diagram and an architecture.

### OpenAPI contract test

`tests/api/test_openapi_contract.py` asserts the exact 19 operations across 14 paths. If a route is
renamed, added or dropped, the test fails. It makes the Phase 1 / Phase 2 comparison trustworthy: both
implementations expose the same contract.

### What the tests prove

- Money arithmetic is exact and rejects fractional cents.
- The cart merges duplicates, respects stock and uses current prices.
- Order lines are immutable snapshots.
- Checkout reserves stock, charges, confirms, clears the cart and notifies.
- A declined payment restores stock, keeps the cart, records `PAYMENT_FAILED` and returns `402`.
- Two customers cannot oversell the last unit.
- Cancellation restores stock, refunds exactly once and notifies.
- Invalid transitions return `409`.
- The unified error envelope is stable.
- Outer layers never leak into the domain or application.

### Running the tests

```bash
pytest
# or
python -m pytest -q
```

Expected result:

```text
118 passed
```

### A note on the deprecation warning

Starlette's `TestClient` currently warns about `httpx` versus `httpx2`. It is harmless and unrelated to
the architecture. Pinning a newer `httpx` or switching the test client would remove it.

---

## 17. How to Run Locally

### Requirements

- Python 3.12 or newer
- `pip`
- no Docker, no external database, no broker

### Windows (PowerShell)

```powershell
cd 02-clean-architecture
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# tests
python -m pytest -q

# run
python -m uvicorn app.main:app --reload
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
cd 02-clean-architecture
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python -m pytest -q
python -m uvicorn app.main:app --reload
```

### What starts

- API: <http://127.0.0.1:8000>
- Swagger UI: <http://127.0.0.1:8000/docs>
- ReDoc: <http://127.0.0.1:8000/redoc>
- OpenAPI JSON: <http://127.0.0.1:8000/openapi.json>
- Health: <http://127.0.0.1:8000/health>

The first startup creates `ecommerce.db` and all tables.

### Reset the database

Stop the server and delete the SQLite file:

```powershell
Remove-Item ecommerce.db
```

```bash
rm ecommerce.db
```

The next startup recreates an empty schema.

### Configuration

Copy `.env.example` to `.env` if you want to override defaults:

```text
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO
```

`Settings` is loaded from environment variables or `.env`, and `get_settings()` caches one instance per
process.

---

## 18. Common Mistakes

### 1. Putting business logic in the router

```python
# wrong: the HTTP layer now knows stock and payment rules
@router.post("/customers/{customer_id}/orders")
def checkout(customer_id: int, payload: OrderCreate, db: Session = Depends(get_db)):
    cart = db.scalar(select(CartModel).where(...))
    if not cart.items:
        raise HTTPException(409)
    ...
```

The router should validate, build a command, call one use case and map the result.

### 2. Letting ORM models become domain entities

If `OrderModel` has `cancel()` and `transition_to()`, the domain depends on SQLAlchemy and pure tests are
impossible. Keep behavior in `app/domain/entities/` and mapping in `mappers.py`.

### 3. Importing Pydantic into the domain or application

Pydantic is a delivery/validation detail. Commands are dataclasses; ports return domain entities; DTOs
live in `presentation/api/schemas/`. The architecture test fails if this is violated.

### 4. Putting SQL in a use case

```python
# wrong: the application now depends on SQLAlchemy
self.uow.session.execute(update(ProductModel)...)
```

The use case should call `products.reserve_stock(...)`. The adapter owns SQL.

### 5. Committing inside a repository

A repository that commits breaks the unit of work. One business operation can then produce several
transactions, and a later failure cannot roll back earlier writes.

### 6. Forgetting to close the UnitOfWork

An uncommitted session that is never closed keeps a connection and can hold locks. The FastAPI dependency
closes it in a `finally` block for exactly this reason.

### 7. Treating the cart as a stock reservation

Adding to the cart must not decrement stock. Abandoned carts would lock inventory forever. Stock is
reserved atomically at checkout.

### 8. Check-then-update stock

```python
if product.stock_quantity >= quantity:      # two requests can both pass
    product.stock_quantity -= quantity
```

The conditional `UPDATE ... WHERE stock_quantity >= quantity` makes the database the arbiter.

### 9. Using floats for money

`0.1 + 0.2 != 0.3`. `Money` stores integer cents and rejects fractional cents at construction.

### 10. Forgetting price snapshots

If `order_items` reference the current product price, historical orders change whenever the catalogue
changes. Snapshot the name and price at checkout.

### 11. Cancelling through the status endpoint

`PATCH /orders/{id}/status` advances `CONFIRMED → SHIPPED → DELIVERED`. Cancellation has stock and refund
side effects, so it is a separate use case and a separate endpoint.

### 12. Sending a real email inside the database transaction

This phase records a simulated notification inside the transaction so the lab is inspectable. A real
network call there is dangerous: it can succeed while the transaction rolls back, or fail after the
database committed. Phase 8 uses an outbox.

### 13. Mapping HTTP DTOs with `from_attributes` on domain objects

The API then follows domain internals by accident. Use explicit `from_entity()` methods so the contract is
a deliberate decision.

### 14. Making every class a use case

One class per *business operation* is the rule. A class per field or per query fragment is over-
engineering. `GetProductUseCase` is fine because it has its own error handling and mapping.

### 15. Letting ports leak framework types

```python
class ProductRepository(Protocol):
    def list(self, session: Session) -> list[ProductModel]: ...  # wrong
```

A port must speak domain types only. Otherwise the dependency inversion is cosmetic.

### 16. Forgetting `UNSET` when handling PATCH

Using `None` as both "not sent" and "clear this field" makes it impossible to clear a phone number without
also treating an omitted field as a clear. The sentinel keeps the three states distinct.

### 17. Assuming `create_all()` is a migration tool

It creates missing tables; it does not alter existing ones. Adding a column to an existing SQLite file
requires a migration or a reset. This is documented as a limitation.

### 18. Sharing one UnitOfWork across requests

A session is not thread-safe and carries transaction state. Create one per request, as `get_uow()` does.

### 19. Testing only through HTTP

HTTP tests are valuable, but they cannot isolate a domain rule. If a checkout test fails, is it the
router, the use case, the adapter or the entity? The layered suite answers that faster.

### 20. Letting fakes drift from real adapters

A fake that returns different data hides integration bugs. The API and repository tests must exercise the
real SQLAlchemy adapter so the fake remains honest.

---

## 19. Advantages

- **Framework independence.** The domain and application code contain no FastAPI, SQLAlchemy or Pydantic
  imports. The architecture test proves it.
- **Fast, focused tests.** 38 use-case tests run without a database. Failures point at orchestration, not
  at SQL.
- **Explicit dependencies.** A use case's constructor lists exactly the ports it needs. There is no hidden
  service locator.
- **Replaceable adapters.** SQLite can become PostgreSQL, or the simulated gateway a real provider, by
  changing infrastructure and composition.
- **Stable API contract.** HTTP DTOs are mapped explicitly, so database changes do not silently change the
  public API.
- **Clear transaction boundaries.** The use case commits once, through `UnitOfWork`.
- **Rules live in one place.** The order state machine and stock boundaries are in entities, reusable from
  any transport.
- **Better onboarding for complex domains.** A new developer can read the domain without learning the
  framework first.
- **The architecture is enforced.** The import test turns a convention into a failing build.

---

## 20. Disadvantages

- **More files and more indirection.** The same checkout needs an entity, a command, a use case, a port, a
  repository, a mapper and a DTO. Phase 2 has ~3,233 lines of app code versus Phase 1's ~1,793 for the same
  features.
- **Mapping cost.** Row ↔ entity and entity ↔ DTO mapping is manual and easy to forget when a field is
  added.
- **Steeper learning curve.** A new developer must understand ports, adapters, composition and the
  dependency rule before making a safe change.
- **Over-engineering risk for CRUD.** If the system is mostly forms over tables, the domain layer becomes
  anemic boilerplate.
- **Duplicated models.** Domain entities and persistence models often carry the same fields. That
  duplication is deliberate but real.
- **Transaction design is manual.** Choosing where to commit and what to roll back is now explicit, which
  is powerful and also easy to get wrong.
- **No free consistency across adapters.** A fake can pass while the real adapter has a bug; integration
  tests remain necessary.
- **Not a distributed architecture.** It still has one deployable and one database; scaling out is a later
  phase's problem.

---

## 21. When Should We Use This Architecture?

Use Clean Architecture when:

- the business rules are non-trivial and likely to outlive the current framework;
- the same rules may be invoked from HTTP, a CLI, a worker or a message consumer;
- the team wants fast tests for use cases without a database;
- infrastructure is expected to change (database, payment provider, email provider);
- multiple teams need a shared, explicit domain vocabulary;
- the cost of a bug in checkout, inventory or payments is high enough to justify explicit boundaries;
- the project is long-lived and onboarding clarity matters.

A good signal: you have written a comment like "this service is hard to test because it needs the
database." Clean Architecture directly addresses that.

---

## 22. When Should We NOT Use This Architecture?

Avoid it when:

- the application is a thin CRUD admin over a few tables;
- the domain has almost no behavior beyond validation;
- the team is small and the deadline is short, and a layered monolith is easier to review;
- there is exactly one transport and no plausible plan to add another;
- the extra mapping and indirection would slow down changes more than they prevent bugs;
- the organization cannot maintain the discipline, so the domain will quietly import SQLAlchemy anyway
  (the guard test helps, but culture matters);
- you need a quick prototype to discover the domain. Start simple, then extract boundaries when the
  behavior stabilizes.

Clean Architecture is a cost paid up front for changeability later. If the system will not change much, the
cost is not repaid.

---

## 23. Comparison With Previous Implementations

### Phase 1 — Layered vs Phase 2 — Clean

| Dimension | Phase 1 Layered | Phase 2 Clean |
|---|---|---|
| Organizing principle | Technical layers (HTTP, service, repository, model) | Distance from the domain (domain, application, adapters) |
| Dependency direction | Top-down; services import SQLAlchemy | Inward; domain imports nothing, application imports domain, adapters implement ports |
| Business rules | Methods on ORM models + service checks | Domain entities and value objects |
| Persistence | Repositories return ORM objects | Repositories map rows to domain entities |
| HTTP DTOs | Pydantic schemas double as service DTOs | Pydantic schemas only at the boundary; explicit `to_command()` / `from_entity()` |
| Transactions | Services call `session.commit()` | Use cases call `UnitOfWork.commit()` |
| Errors | Service exceptions mapped in the API | Domain + application errors mapped in presentation |
| Test strategy | Most tests need SQLite | Domain tests are pure; use-case tests use in-memory fakes |
| Test count | 87 | 118 |
| App code | ~1,793 lines | ~3,233 lines |
| Test code | ~1,148 lines | ~2,033 lines |
| Framework coupling | Services and routers know SQLAlchemy/FastAPI | Domain/application know neither; an import test enforces it |
| Time to first feature | Lower | Higher |
| Cost of change | Rises with domain complexity | Lower for domain and infrastructure changes |
| Best fit | CRUD, admin tools, MVPs | Long-lived products with real business rules |

### What actually improved

1. **Use-case tests no longer need a database.** Phase 1's `test_order_service.py` needed fixtures, a
   session and SQLite. Phase 2's `tests/application/test_orders.py` wires use cases with fakes in
   milliseconds. This is the most concrete win.
2. **The domain is reusable.** `Order.create()`, `Order.cancel()` and `Cart.add_product()` can run in a
   CLI or a worker without FastAPI.
3. **HTTP and persistence can evolve separately.** A database column rename does not automatically rename
   a JSON field.
4. **Transaction boundaries are explicit.** `UnitOfWork` shows exactly where a business operation becomes
   durable.
5. **The architecture is testable.** A lint-like test fails if the dependency rule is broken.

### What became harder

1. **More code.** Roughly 80% more application code and 77% more test code for the same 19 operations.
2. **Mapping overhead.** Every new field may need changes in the entity, the row, the mapper, the DTO and
   the command.
3. **More concepts.** Ports, adapters, composition, `UNSET`, `PageResult`, `UnitOfWork`.
4. **Indirection when debugging.** A stack trace crosses more files before reaching SQL.
5. **Duplication.** Domain entities and ORM models repeat field definitions on purpose.

### The honest conclusion

Phase 1 is not "bad architecture". It is a cost-effective architecture for simple domains. Phase 2 is not
"free". It buys independence with code volume and indirection. The right choice depends on how much the
domain will change and how many delivery mechanisms it must support.

The most useful outcome of comparing the two is not picking a winner. It is seeing exactly which lines of
Phase 1 encode coupling, and what it costs to remove them.

---

## 24. Further Learning Exercises

1. **Break the dependency rule.** Add `import sqlalchemy` to a domain entity and watch
   `tests/test_architecture.py` fail. Restore it and confirm the suite is green again.
2. **Swap the database.** Add a PostgreSQL URL and run the infrastructure tests against it. What changes in
   the adapters? What does not change in the domain?
3. **Replace the gateway.** Implement a second `PaymentGateway` that always approves and wire it in
   `build_container()`. Which files did you touch?
4. **Add a use case.** Implement `ListCustomersUseCase` with a `ListCustomers` command and a new port
   method. List every layer you had to edit.
5. **Remove `selectinload`.** Delete the eager loading in `SqlAlchemyCartRepository.get_by_customer()` and
   observe the N+1 queries. Add query counting to a test.
6. **Make the fake honest.** Introduce a deliberate bug in `InMemoryProductRepository.reserve_stock()` and
   see which tests still pass. Then fix the fake and explain why integration tests matter.
7. **Add an idempotency key.** Make checkout accept a client-supplied key and ensure a retry returns the
   same order instead of charging twice. Where does the key belong: domain, application, or adapter?
8. **Move notifications out of the transaction.** Record a `PENDING` notification and add a simulated
   dispatcher invoked after commit. What new failure modes appear?
9. **Add a CLI adapter.** Write a small script that uses `CreateCustomerUseCase` and
   `CheckoutOrderUseCase` without FastAPI. Prove that the core is transport-independent.
10. **Test the transaction boundary.** Make the notification repository raise after stock has been
    reserved. Assert that the order, stock and payment changes are rolled back.
11. **Replace `Protocol` with ABCs.** Compare readability and test wiring. Which do you prefer, and why?
12. **Measure the cost.** Use `pytest --durations` and compare Phase 1 and Phase 2 suites. How much faster
    are the use-case tests?
13. **Introduce a second domain rule.** For example, reject checkout when the customer already has an
    unpaid `PAYMENT_FAILED` order. Where does the rule live, and how do you test it without HTTP?
14. **Review the API contract.** Change a domain field name and confirm the JSON response does not change
    unless you edit the DTO. Then change the DTO and confirm the domain is untouched.

---

## Start Here

→ [Phase 1 — Layered Architecture](../01-layered-architecture/README.md) ·
[Türkçe](README.tr.md)

→ [Phase 3 — Hexagonal Architecture](../03-hexagonal-architecture/README.md) ·
[Türkçe](../03-hexagonal-architecture/README.tr.md)
