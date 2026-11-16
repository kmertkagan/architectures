# Phase 4 — Modular Monolith

An educational **E-Commerce / Order Management API** built with **FastAPI, SQLAlchemy, Pydantic and
SQLite**.

This is the fourth implementation in the Software Architecture Learning Lab. Phase 3 proved that a single
core can be driven by two different adapters. Phase 4 keeps **one process and one database**, but splits
the application into four business modules:

| Module | Owns |
|---|---|
| `customers` | Customer accounts |
| `catalog` | Products and stock |
| `ordering` | Carts, orders and payments |
| `notifications` | Simulated e-mail records |

Each module has a private inside and exactly one public file, `contract.py`. Modules talk to each other
through those contracts and through nothing else. All four still share one request-scoped database
transaction, so a checkout can write an order, reserve stock and record a notification atomically.

The goal is not to build microservices early. The goal is to make the seams real **before** distribution
makes them expensive:

```text
one deployable
├── customers      ── contract ──┐
├── catalog        ── contract ──┤
├── notifications  ── contract ──┼── ordering ── HTTP edge
└── shared kernel                 ┘
        │
        └── one SQLAlchemy session, one transaction per request
```

The API surface is exactly the same 19 operations on 14 paths as Phases 1–3. The business rules are the
same. Only the boundaries change, which makes this phase directly comparable with the previous three.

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
10. [Step-by-Step Workflow](#10-step-by-step-workflow)
11. [Explanation of Important Code Files](#11-explanation-of-important-code-files)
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
23. [Comparison with Previous Implementations](#23-comparison-with-previous-implementations)
24. [Advanced Learning Exercises](#24-advanced-learning-exercises)

---

## 1. What Are We Building?

An order-management backend with the same capabilities as the earlier phases:

| Capability | Behavior |
|---|---|
| Customers | Create, read, partially update. Carts are created lazily by ordering. |
| Products | Create, list, search, read, update, set stock. |
| Cart | Add, merge, change quantity, remove, compute totals from current prices. |
| Checkout | Turn a cart into an order, freeze prices, reserve stock, simulate payment. |
| Payments | Simulated provider: approve, decline, keep a reference, refund on cancellation. |
| Orders | Detail, history, cancellation, fulfilment status transitions. |
| Inventory | Atomic reservation, release after decline or cancellation, oversell prevention. |
| Notifications | Simulated e-mails persisted and visible through the API. |

### Shared business rules

These rules are deliberately identical to Phases 1–3. Keeping them identical is what makes the
comparison fair.

1. **Money is exact.** Stored as integer cents, exposed as `Decimal`.
2. **Order history is immutable.** Order lines freeze the product name and unit price.
3. **A cart is intent, not a reservation.** Stock is reserved only during checkout.
4. **Overselling is impossible.** Stock reservation is atomic in the catalog module.
5. **A declined payment must not consume stock.** Stock is released before the response is built.
6. **Cancellation happens once.** It restores stock and refunds the successful payment exactly once.
7. **Fulfilment is a state machine.** `CONFIRMED → SHIPPED → DELIVERED`; cancellation is a separate
   operation because it has inventory and financial side effects.
8. **The client never supplies prices or totals.** The server computes them.

### Payment simulation rule

There is no real payment gateway. Any card number ending in `0002` is declined; everything else is
approved:

```text
4242 4242 4242 4242  -> approved
4000 0000 0000 0002  -> declined
```

### What is new in this phase

| Addition | Why it exists |
|---|---|
| Four business modules | The code is grouped by business capability, not only by technical layer. |
| `contract.py` per module | A narrow, explicit public surface: Protocol + frozen snapshot DTOs. |
| Module-private internals | `domain`, `models`, `repository` and `service` are not importable from outside. |
| Shared kernel | A small vocabulary that every module may use: `Money`, `Email`, errors, clock, pagination. |
| Module-owned tables | Every table is prefixed with its owner; no foreign key crosses a module boundary. |
| Request-scoped `AppScope` | One session, one transaction, all modules participate in it. |
| `app/schema.py` | Registers every module's tables without teaching the shared kernel about modules. |
| Boundary tests | Cross-module imports, table ownership, foreign keys and commits are enforced by tests. |

### Scope boundaries

Deliberately absent:

- authentication and authorization,
- Docker / Compose / Kubernetes,
- a message broker or eventual consistency,
- a real payment or e-mail provider,
- Alembic migrations (`create_all()` builds the schema),
- Redis, caching and read models,
- physically separate databases or services.

These belong to later phases. This phase isolates one lesson: **a monolith can have real module
boundaries, and those boundaries can be enforced without a network.**

---

## 2. What Problem Does This Architecture / Pattern Solve?

Phase 3 was a clean hexagonal application. The core did not import FastAPI or SQLAlchemy, adapters were
substitutable, and the tests proved it. So what was still missing?

### Problem 1: layers are not features

A hexagonal or clean architecture tells you **how** code depends on other code. It does not tell you
**which feature** is allowed to touch which data. In a single-core application, every use case can load
every repository through the unit of work:

```python
class CheckoutOrderUseCase(UseCase):
    def execute(self, command: Checkout) -> Order:
        customer = self.uow.customers.get(command.customer_id)
        cart = self.uow.carts.get_by_customer(command.customer_id)
        product = self.uow.products.get(cart.items[0].product_id)
        # ... and any future use case can do exactly the same
```

Nothing prevents a future "reviews" feature from writing directly to the orders table. The dependency
rule keeps the arrows pointing inward, but it does not keep teams or features apart.

### Problem 2: one model hides ownership

When every entity lives in one `domain/entities` package and every repository lives in one
`persistence/repositories.py`, there is no answer to "who owns the order status?" or "may notifications
read the orders table?". The code compiles, so the answer is effectively "anyone".

### Problem 3: the transaction boundary is implicit

Phase 3 commits inside the unit of work. That is convenient for one deployable, but it makes it unclear
which operations must be atomic. Once the code is split into modules, "who commits?" becomes a design
question with correctness consequences. If ordering commits and then notifications fails, the customer
has an order but no confirmation record.

### Problem 4: extraction is a rewrite

If the goal is eventually to run catalog separately, a shared table and a direct repository import are
not a small obstacle. They are the rewrite:

- the ordering code imports `ProductRepository` directly;
- `orders.product_id` has a foreign key to `products.id`;
- both features share one SQLAlchemy model and one migration history;
- there is no DTO at the boundary, so the internal model leaks everywhere.

### Problem 5: contracts are invented too late

Teams often discover the public surface of a module only when another team needs it. By then, the
"public surface" is whatever internal classes happen to be importable. A modular monolith makes the
surface explicit while the cost of changing it is still low.

### The anti-pattern this phase exists to prevent

```python
# DO NOT DO THIS: ordering reaches into catalog's repository and table.
# The modules now share an implementation detail, so neither can evolve alone.
from app.modules.catalog.repository import ProductRepository
from app.modules.catalog.models import ProductModel


class OrderingService:
    def __init__(self, session: Session) -> None:
        self.products = ProductRepository(session)

    def checkout(self, product_id: int) -> None:
        row = self.session.get(ProductModel, product_id)
        row.stock_quantity -= 1  # bypasses the catalog's rules and contract
```

The import is the symptom. The real damage is that stock rules now live in two modules, and a future
extraction has to untangle both.

### What the modular monolith changes

| Concern | Phase 3 | Phase 4 |
|---|---|---|
| Primary grouping | Technical layer (`core`, `adapters`) | Business module (`customers`, `catalog`, …) |
| Public surface | Ports for the whole core | One `contract.py` per module |
| Cross-feature access | Any use case may use any repository | Only the other module's contract |
| Data ownership | One shared schema | Prefixed tables owned by one module |
| Cross-module references | Foreign keys | Plain integer IDs |
| Transaction boundary | Committed by the unit of work | Committed once by the request scope |
| Extraction readiness | Requires redesign | Contracts and tables already aligned |
| Enforcement | Import guard per layer | Import, ownership, FK and commit guards |

The point is not that Phase 3 was wrong. It was a correct single-core design. The point is that
architecture must answer **feature ownership** questions too, not only dependency-direction questions.

---

## 3. What Is the Architecture?

A **modular monolith** is one deployable unit with explicit, internally enforced module boundaries. It
keeps the operational simplicity of a monolith and borrows the ownership discipline of services.

### The shape

| Part | Contains | May depend on |
|---|---|---|
| **HTTP edge** (`app/api`) | Routers, Pydantic schemas, error mapping, `get_scope` | Module contracts, shared kernel, composition types |
| **Module contract** | Protocol, frozen snapshots, public enums | Shared kernel and the standard library |
| **Module service** | Contract implementation, orchestration, transactions participation | Its own domain/repository, other modules' contracts |
| **Module domain** | Entities, value objects, rules | Shared kernel and its own contract vocabulary |
| **Module repository** | SQLAlchemy queries, mapping, `flush()` | Its own domain and models |
| **Module models** | Table definitions for that module only | Shared `Base` and timestamp helpers |
| **Shared kernel** (`app/shared`) | `Money`, `Email`, errors, clock, `PageResult`, `UNSET`, `Base` | Standard library and SQLAlchemy primitives only |
| **Composition root** (`app/composition.py`) | `Application`, `AppScope`, module wiring | Every module; the only place that knows all concrete services |

### The four modules

| Module | Public contract | Responsibilities | Depends on contracts |
|---|---|---|---|
| `customers` | `Customers`, `CustomerSnapshot` | Create/read/update accounts, unique e-mail | none |
| `catalog` | `Catalog`, `ProductSnapshot` | Product CRUD, stock, atomic reserve/release | none |
| `notifications` | `Notifications`, `OrderEmail`, `NotificationSnapshot` | Compose and persist simulated messages | none |
| `ordering` | `Ordering`, `CartSnapshot`, `OrderSnapshot`, `CheckoutResult` | Carts, checkout, cancellation, fulfilment | customers, catalog, notifications |

The dependency graph is acyclic. `ordering` is the coordinator because checkout genuinely needs customer,
catalog and notification data. The other three modules are independent.

### The rules

1. **One public file per module.** Another module or the HTTP edge may import only
   `app.modules.<name>.contract`.
2. **Contracts are self-contained.** A contract does not import another module's contract. Ordering's
   dependency is expressed in its service, not in its public surface.
3. **The shared kernel knows nothing about modules.** It contains vocabulary, not business workflows.
4. **Each module owns its tables.** Table names are prefixed with the module name.
5. **No cross-module foreign keys.** `customer_id`, `product_id` and `order_id` are plain integers when
   they point at another module. Within-module foreign keys are allowed.
6. **Only the request scope commits.** Module services and repositories call `flush()`, never `commit()`.
7. **The HTTP edge talks to contracts.** Routers never import a service, repository, model or domain
   class.
8. **Mutations in one request share one transaction.** The order, its payment, the stock reservation and
   the notification either all commit or all roll back.

### What each part knows

**Customers module**

- `Customer.create()` trims the name and validates it.
- The e-mail is normalized by the shared `Email` value object, so uniqueness is case-insensitive in
  practice.
- The service pre-checks duplicates and returns snapshots, never ORM rows.

**Catalog module**

- `Product` protects price, stock and name invariants.
- `reserve_stock()` is a single conditional `UPDATE ... WHERE stock_quantity >= :quantity`. The database
  is the arbiter, so two checkouts cannot both win.
- `release_stock()` returns stock after a decline or cancellation.
- The repository owns every SQL statement and never commits.

**Ordering module**

- A cart line stores only `product_id` and `quantity`. Product names and prices are read through the
  catalog contract when a snapshot is built.
- `Order` freezes line snapshots at checkout. Historical orders do not follow catalog price changes.
- `Order.cancel()` and `Order.transition_to()` enforce the state machine.
- `OrderingService` is the only service that coordinates several modules.
- The payment gateway port belongs to this module because payment is part of the ordering use case.

**Notifications module**

- Accepts a self-contained `OrderEmail` DTO with the recipient, customer name and amount.
- It does not import the customers or ordering contracts, which keeps the dependency graph acyclic and
  the module easy to extract.
- It records a message in the same transaction as the order that triggered it.

**HTTP edge**

- Validates input, calls exactly one contract, maps the snapshot to a response schema.
- Checks customer existence before listing notifications because the notifications module deliberately
  knows nothing about customers.
- Maps declined checkout to `402` while still allowing the request transaction to commit the failed
  payment record.

**Composition root**

- Creates one `Session` per request and one service per module on that session.
- Injects the clock and payment gateway.
- Provides `initialize()` and `drop()` so the edge manages the schema.
- Never lets a router see a repository or a concrete service.

### Deliberate simplifications

| Simplification | Why | What a production system would do |
|---|---|---|
| One database, prefixed tables | Keeps the lab runnable with SQLite | Schema per module or database per service |
| Plain integer cross-module IDs | Avoids cross-module foreign keys | IDs plus eventual consistency checks |
| Synchronous in-process contract calls | Makes the transaction story observable | Queues, events or RPC with retries |
| `create_all()` instead of migrations | Schema evolution is not this phase's lesson | Alembic with per-module versions |
| Snapshot DTOs instead of shared domain objects | Prevents internal models from leaking | Versioned API contracts |
| Notification persisted in the order transaction | Keeps the demo inspectable | Outbox + relay, because network I/O must not be in a DB transaction |
| One process, one SQLite file | Zero infrastructure | PostgreSQL, pooling, replicas |
| No authentication | Does not change the boundary comparison | OAuth2 / JWT at the edge |

These are labeled simplifications, not best practices.

### WHY / WHAT / HOW / WHEN

| Question | This phase's answer |
|---|---|
| **WHY** | To make feature ownership explicit and enforceable while keeping the operational simplicity of one deployable. |
| **WHAT** | Four modules with one public contract each, a shared kernel, module-owned tables, and one request-scoped transaction. |
| **HOW** | Protocols plus frozen DTOs, contract-only imports, prefixed tables, no cross-module foreign keys, a single `get_scope` commit point, and AST/metadata architecture tests. |
| **WHEN** | When one team or a small group owns a system that is growing by feature, when a future split is plausible, or when "who may touch this table?" keeps coming up in reviews. |

---

## 4. Architecture Diagram

### One process, four modules

```mermaid
flowchart TB
    subgraph Process["One process - one deployable - app/main.py"]
        direction TB

        subgraph Edge["HTTP edge - app/api"]
            R["Routers<br/>customers, products, carts, orders, notifications"]
            S["Pydantic schemas<br/>snapshot to response"]
            D["get_scope<br/>one session per request"]
        end

        subgraph Modules["Business modules - app/modules"]
            C["customers"]
            K["catalog"]
            O["ordering"]
            N["notifications"]
        end

        SK["Shared kernel - app/shared<br/>Money, Email, errors, clock, PageResult, UNSET, Base"]
        DB[("SQLite<br/>one database, prefixed tables")]

        R --> S
        R --> D
        D --> C
        D --> K
        D --> O
        D --> N

        O -. "contract" .-> C
        O -. "contract" .-> K
        O -. "contract" .-> N

        C --> DB
        K --> DB
        O --> DB
        N --> DB

        C --- SK
        K --- SK
        O --- SK
        N --- SK
    end
```

The process boundary is unchanged. What changed is the **internal** boundary: a module is not allowed to
reach into another module's implementation.

### Module dependency graph

```mermaid
flowchart TB
    API["HTTP edge<br/>app/api"]
    CUS["customers<br/>accounts"]
    CAT["catalog<br/>products and stock"]
    ORD["ordering<br/>carts, orders, payments"]
    NOT["notifications<br/>messages"]
    SK["shared kernel"]

    API --> CUS
    API --> CAT
    API --> ORD
    API --> NOT

    ORD --> CUS
    ORD --> CAT
    ORD --> NOT

    CUS --- SK
    CAT --- SK
    ORD --- SK
    NOT --- SK
```

Arrows mean "depends on". There is no edge from `notifications` to `ordering` or from `catalog` to
`ordering`, so the graph is acyclic. A cycle would be caught by `tests/test_architecture.py`.

### Inside a module

```mermaid
flowchart LR
    subgraph Module["app/modules/name"]
        CON["contract.py<br/>Protocol + frozen snapshots"]
        SRV["service.py<br/>implements the contract"]
        DOM["domain.py<br/>entities and rules"]
        REP["repository.py<br/>queries and flush"]
        MOD["models.py<br/>owned tables"]
        SRV --> CON
        SRV --> DOM
        SRV --> REP
        REP --> DOM
        REP --> MOD
    end

    OUT["other modules / HTTP edge"] --> CON
```

The contract points outward. The domain is the innermost part and has no framework imports. The
repository is the only place in the module that knows SQLAlchemy models.

### Data ownership

```mermaid
flowchart TB
    subgraph Customers["customers module"]
        CA[("customers_accounts")]
    end

    subgraph Catalog["catalog module"]
        CP[("catalog_products")]
    end

    subgraph Ordering["ordering module"]
        OC[("ordering_carts")]
        OCI[("ordering_cart_items")]
        OO[("ordering_orders")]
        OOI[("ordering_order_items")]
        OP[("ordering_payments")]
        OCI -->|"FK within module"| OC
        OOI -->|"FK within module"| OO
        OP -->|"FK within module"| OO
    end

    subgraph Notifications["notifications module"]
        NE[("notifications_entries")]
    end

    OC -. "plain customer_id" .-> CA
    OCI -. "plain product_id" .-> CP
    OO -. "plain customer_id" .-> CA
    OOI -. "plain product_id" .-> CP
    NE -. "plain customer_id and order_id" .-> CA
```

Solid arrows are real foreign keys and stay inside one module. Dotted lines are references by value, not
by database constraint. That is the trade-off that lets a module be extracted later without first
untangling a shared schema.

---

## 5. Folder Structure

```text
04-modular-monolith/
├── app/
│   ├── shared/                             # small vocabulary; no module knowledge
│   │   ├── errors.py                       # AppError, ValidationError, NotFoundError, ConflictError
│   │   ├── money.py                        # Money, Email
│   │   ├── pagination.py                   # PageResult[T]
│   │   ├── updates.py                      # UNSET sentinel for PATCH semantics
│   │   ├── clock.py                        # Clock Protocol
│   │   ├── health.py                       # HealthProbe Protocol
│   │   └── database.py                     # Base, UTCDateTime, TimestampMixin, build_engine
│   │
│   ├── modules/
│   │   ├── customers/
│   │   │   ├── contract.py                 # Customers Protocol + CustomerSnapshot
│   │   │   ├── domain.py                   # Customer entity
│   │   │   ├── models.py                   # customers_accounts
│   │   │   ├── repository.py               # customer queries
│   │   │   └── service.py                  # contract implementation
│   │   ├── catalog/
│   │   │   ├── contract.py                 # Catalog Protocol + ProductSnapshot
│   │   │   ├── domain.py                   # Product entity
│   │   │   ├── models.py                   # catalog_products
│   │   │   ├── repository.py               # product queries + atomic stock
│   │   │   └── service.py
│   │   ├── ordering/
│   │   │   ├── contract.py                 # Ordering Protocol + snapshots + enums
│   │   │   ├── domain.py                   # Cart, Order, OrderItem, Payment
│   │   │   ├── rules.py                    # allowed fulfilment transitions
│   │   │   ├── payments.py                 # PaymentGateway port + PaymentResult
│   │   │   ├── models.py                   # ordering_* tables
│   │   │   ├── repository.py               # cart, order, payment repositories
│   │   │   └── service.py                  # checkout, cancellation, coordination
│   │   └── notifications/
│   │       ├── contract.py                 # Notifications Protocol + OrderEmail
│   │       ├── domain.py                   # Notification entity
│   │       ├── models.py                   # notifications_entries
│   │       ├── repository.py
│   │       └── service.py
│   │
│   ├── adapters/                           # small driven adapters
│   │   ├── clock.py                        # SystemClock
│   │   ├── payments.py                     # SimulatedPaymentGateway
│   │   └── health.py                       # DatabaseHealthProbe
│   │
│   ├── api/                                # driving edge
│   │   ├── routers/                        # customers, products, carts, orders, notifications, health
│   │   ├── schemas/                        # Pydantic request/response DTOs
│   │   ├── dependencies.py                 # get_application, get_scope
│   │   └── errors.py                       # exception to HTTP envelope
│   │
│   ├── composition.py                      # Application, AppScope, build_application()
│   ├── schema.py                           # registers every module's models
│   ├── config.py                           # pydantic-settings
│   ├── main.py                             # create_app()
│   └── __init__.py
│
├── tests/
│   ├── domain/                             # 34 pure entity/value-object tests
│   ├── modules/                            # 43 contract-level module tests
│   ├── api/                                # 39 HTTP contract tests
│   ├── test_architecture.py                # 22 boundary, ownership and wiring guards
│   ├── fakes.py                            # deterministic clock + payment gateway
│   ├── helpers.py                          # HTTP helpers
│   ├── conftest.py                         # in-memory SQLite and scope fixtures
│   └── __init__.py
│
├── .env.example
├── pytest.ini
├── requirements.txt
├── README.md
└── README.tr.md
```

The folder names answer the ownership question directly. `modules/ordering/service.py` is private to
ordering. `modules/catalog/contract.py` is the only catalog file another module may import. `api/` is the
edge, not a business layer.

---

## 6. Technologies Used

| Concern | Choice | Version constraint |
|---|---|---|
| Language | Python | 3.12+ (verified on 3.14.10) |
| Web framework | FastAPI | `>=0.115,<1.0` |
| ASGI server | Uvicorn | `>=0.30,<1.0` |
| ORM | SQLAlchemy 2.x | `>=2.0.30,<3.0` |
| Validation | Pydantic 2.x | `>=2.8,<3.0` |
| Settings | pydantic-settings | `>=2.4,<3.0` |
| E-mail validation | email-validator | `>=2.2,<3.0` |
| Database | SQLite | standard-library driver |
| Tests | Pytest + HTTPX / TestClient | `pytest>=8.3,<9.0`, `httpx>=0.27,<1.0` |

No new library was added for this phase. A modular monolith is an organizational and boundary decision,
not a dependency. That is precisely why it is attractive: the same stack can be reorganized without a
platform migration.

### Technologies deliberately not present

- **Alembic.** Schema evolution is not this phase's lesson; `create_all()` keeps setup small.
- **A dependency-injection container.** `build_application()` and FastAPI dependencies keep the wiring
  explicit. A container would hide the module arrows this phase is about.
- **Docker / Compose / Kubernetes.** Every phase runs as a local process.
- **Redis / RabbitMQ.** Caching and messaging belong to later phases.
- **Separate databases or schemas per module.** The lab demonstrates logical ownership first; physical
  separation belongs to the microservices phase.
- **A module framework such as Spring Modulith.** Python has no equivalent with the same maturity, and
  writing the guards by hand is educational.

---

## 7. Why Did We Choose These Technologies?

| Choice | Reason |
|---|---|
| **Python 3.12+** | The domain code stays plain and readable; dataclasses and protocols are enough for explicit boundaries. |
| **FastAPI** | The API is a thin edge. Dependency injection keeps the request scope visible without a container. |
| **SQLAlchemy 2.x** | Conditional `UPDATE` statements are essential for atomic stock reservation, and the ORM makes table ownership explicit. |
| **Pydantic 2.x** | Request validation and response serialization belong at the edge, not in the modules. |
| **SQLite** | One file, no infrastructure; the transaction boundary is easy to demonstrate and test. |
| **Pytest** | Parametrized tests make the boundary guards compact and readable. |
| **No message broker** | Phase 5 introduces asynchronous communication. Adding it now would hide the synchronous transaction trade-off. |

### Alternatives considered

| Alternative | Why not in this phase |
|---|---|
| **One package per technical layer** | That is Phase 3. It answers "where does SQL live?", not "who owns orders?". |
| **Django apps** | A valid modular-monolith style, but the lab standardizes on FastAPI across phases. |
| **Separate packages and a private index** | Stronger enforcement, but heavy for a local lab and hides the imports the reader should see. |
| **Separate schemas from day one** | More realistic at scale, but SQLite and a single file keep the transaction story obvious. |
| **An internal event bus instead of direct calls** | Useful, but it belongs after the reader has seen a synchronous contract call. Phase 5 adds messaging. |
| **An architecture-linting library** | A hand-written AST test is short, dependency-free, and shows exactly which rules matter. |
| **Microservices now** | The most expensive way to learn boundaries. Distribution adds failure modes before the seams are understood. |

The guiding principle is: **make the boundary enforceable first, make it distributed later.** A boundary
that cannot survive a local import check will not survive a network.

---

## 8. Important Concepts

### Module versus layer

A layer answers "what kind of code is this?" A module answers "which business capability owns this
decision?" Both questions matter, but they are not the same:

```text
Layer view (Phase 3)          Module view (Phase 4)
-------------------           ---------------------
domain/                       customers/
application/                  catalog/
adapters/                     ordering/
                              notifications/
```

Phase 4 still uses layering **inside** each module. The outer grouping is now by capability, because
capability ownership is what determines whether a change is local or cross-team.

### The contract is the only public surface

Every module exposes exactly one file:

```python
# app/modules/customers/contract.py
@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    id: int
    name: str
    email: str
    phone: str | None
    created_at: datetime
    updated_at: datetime


@runtime_checkable
class Customers(Protocol):
    def create(self, *, name: str, email: str, phone: str | None = None) -> CustomerSnapshot: ...
    def get(self, customer_id: int) -> CustomerSnapshot: ...
    def find(self, customer_id: int) -> CustomerSnapshot | None: ...
    def update(self, customer_id: int, **fields: object) -> CustomerSnapshot: ...
```

Two details matter:

1. **Snapshots are frozen.** A caller cannot mutate module state by holding a returned object.
2. **The Protocol is the type the caller sees.** The concrete `CustomerService` is an implementation
   detail that the composition root wires and nobody else imports.

The AST test enforces the rule mechanically:

```python
for owner, imported in _module_imports(path):
    if owner != module:
        assert imported == f"app.modules.{owner}.contract"
```

### Why contracts are self-contained

`ordering/contract.py` imports only the shared kernel and the standard library. It does **not** import
`customers.contract` to reuse `CustomerSnapshot`. Why?

- Contracts are versioned public surfaces. If ordering's contract imports customers' contract, a change
  to a customer DTO ripples through two public surfaces.
- Self-contained contracts keep the dependency graph acyclic and make extraction easier.
- Ordering's **service** imports the other contracts; its **public surface** does not.

### Shared kernel, not shared business

`app/shared` contains only small, stable concepts:

| File | Contains | Why shared |
|---|---|---|
| `money.py` | `Money`, `Email` | Every module needs exact money and a normalized address |
| `errors.py` | `AppError`, `ValidationError`, `NotFoundError`, `ConflictError` | One error vocabulary at the edge |
| `pagination.py` | `PageResult[T]` | Every contract returns pages the same way |
| `updates.py` | `UNSET` | PATCH semantics are the same everywhere |
| `clock.py` | `Clock` Protocol | Time is injected, never read directly by a service |
| `health.py` | `HealthProbe` Protocol | Operational edge concern |
| `database.py` | `Base`, `UTCDateTime`, `TimestampMixin`, `build_engine` | One technical setup, not one data model |

The kernel has one honest exception: `database.py` imports SQLAlchemy. It is a shared infrastructure
primitive, not business vocabulary. It still knows nothing about modules: `app/schema.py`, not the
kernel, imports the module models.

If a shared type starts asking "which customer?" or "which order?", it belongs in a module.

### Logical database per module

Each module owns its tables. Ownership is visible in the name:

| Module | Tables |
|---|---|
| `customers` | `customers_accounts` |
| `catalog` | `catalog_products` |
| `ordering` | `ordering_carts`, `ordering_cart_items`, `ordering_orders`, `ordering_order_items`, `ordering_payments` |
| `notifications` | `notifications_entries` |

The prefix is not cosmetic. It makes ownership legible in a query log, a migration, a backup plan and an
architecture test. A table without an owner is a table nobody maintains.

### Plain IDs instead of cross-module foreign keys

Inside ordering, foreign keys are real:

```python
class OrderItemModel(TimestampMixin, Base):
    __tablename__ = "ordering_order_items"
    order_id: Mapped[int] = mapped_column(
        ForeignKey("ordering_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(nullable=False)  # catalog owns this ID
```

`order_id` points at an ordering row, so the database may enforce it. `product_id` points at catalog, so
it is a plain integer. The trade-off is explicit:

- **Gain:** catalog can be extracted without dropping a constraint or sharing a schema.
- **Lose:** the database cannot guarantee referential integrity across modules; the application must.

Sagas and compensating actions, introduced later, are how distributed systems handle the "lose" side.

### One request, one session, one transaction

The composition root builds a fresh scope for every request:

```python
@dataclass(slots=True)
class AppScope:
    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
```

`get_scope` is the single commit point:

```python
def get_scope(application: Application = Depends(get_application)) -> Iterator[AppScope]:
    scope = application.scope()
    try:
        yield scope
        scope.commit()
    except Exception:
        scope.rollback()
        raise
    finally:
        scope.close()
```

Why this matters: checkout writes to **three or four tables owned by three different modules**. If each
module committed independently, a failure after the order insert but before the notification insert would
leave inconsistent state. One transaction makes the local workflow atomic, which is a genuine advantage of
a monolith.

Module services never call `commit()`. The architecture test rejects it:

```python
if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "commit":
    raise AssertionError("module services must leave the transaction to the edge")
```

### Service, domain, repository: who decides what?

| Question | Answered by |
|---|---|
| Is the name long enough? Is the price positive? | Domain entity/value object |
| Does this customer exist? Which module do I call? | Module service |
| How do I load and save this row? | Repository |
| Should this request commit or roll back? | HTTP edge (`get_scope`) |
| What HTTP status does this error become? | API error handlers |

The ordering service orchestrates but does not re-implement domain rules. `Order.cancel()` decides
whether cancellation is legal; the service handles the side effects (stock, refund, notification).

### Atomic stock reservation through a contract

The catalog contract exposes an intention-revealing method, not a table:

```python
def reserve_stock(self, product_id: int, quantity: int) -> bool:
    statement = (
        update(ProductModel)
        .where(
            ProductModel.id == product_id,
            ProductModel.is_active.is_(True),
            ProductModel.stock_quantity >= quantity,
        )
        .values(stock_quantity=ProductModel.stock_quantity - quantity)
    )
    return self.session.execute(statement).rowcount == 1
```

A read-then-write would be a race. The `WHERE` clause makes the database decide, and `False` tells the
caller that somebody else won. The ordering service then raises a conflict, and the request transaction
rolls back everything it wrote.

### Compare-and-set status transitions

Cancellation and fulfilment updates use the same idea for state:

```python
statement = (
    update(OrderModel)
    .where(OrderModel.id == order_id, OrderModel.status == expected)
    .values(status=target)
)
return self.session.execute(statement).rowcount == 1
```

If another request changed the status first, `rowcount` is zero and the service returns a conflict. The
domain rule and the concurrency guard are separate: the entity says "this transition is allowed", the
repository says "and it still holds right now".

### A declined payment is a value, not an exception

Checkout returns a `CheckoutResult` with `declined=True`. It does not raise:

```python
if not result.success:
    payment.mark_failed(reason, now)
    order.mark_payment_failed(now)
    for line in lines:
        self.catalog.release_stock(line.product_id, line.quantity)
    self.orders.save(order)
    self.payments.save(payment)
    return CheckoutResult(order=self._order_snapshot(order), declined=True, reason=reason)
```

Why? The failed order and its payment record are **useful history** and must be committed. If the service
raised, `get_scope` would roll back the `PAYMENT_FAILED` record. The HTTP router turns the returned value
into `402 Payment Required`. This is a deliberately different choice from Phases 1–3, where the error was
raised and the adapter mapped it; the Phase 4 transaction boundary makes the value-based version simpler
and safer.

### Notifications accept a self-contained message

Ordering sends this DTO:

```python
@dataclass(frozen=True, slots=True)
class OrderEmail:
    kind: NotificationType
    customer_id: int
    customer_name: str
    recipient: str
    order_id: int
    amount_cents: int
```

The notifications module never imports `ordering.contract` or `customers.contract`. It receives everything
it needs by value. This keeps the module independent and makes a future event payload obvious: the DTO is
already shaped like a message.

The **listing** side needs one extra check. The notifications module does not know whether a customer
exists, so the HTTP edge validates it before asking for a page:

```python
scope.customers.get(customer_id)
result = scope.notifications.list_for_customer(customer_id, limit=limit, offset=offset)
```

This is a small, explicit edge responsibility. It preserves the same `404` behaviour as the earlier
phases without coupling notifications to customers.

### `UNSET` travels from Pydantic to the module

PATCH needs three states: field omitted, field set to null, field set to a value. Pydantic's
`model_fields_set` knows the first distinction; the kernel's `UNSET` carries it into the module:

```python
scope.customers.update(
    customer_id,
    name=payload.name if "name" in payload.model_fields_set else UNSET,
    email=str(payload.email) if "email" in payload.model_fields_set else UNSET,
    phone=payload.phone if "phone" in payload.model_fields_set else UNSET,
)
```

No module imports Pydantic, and no service has to guess whether `None` meant "clear" or "unchanged".

### Boundary tests are part of the architecture

A modular monolith without enforcement decays into a single core with folders. This phase adds tests for:

| Rule | Test |
|---|---|
| Cross-module imports go through `contract` | `test_module_cross_imports_only_the_contract` |
| Contracts do not import other contracts | `test_contracts_do_not_depend_on_other_module_contracts` |
| The module graph is acyclic | `test_module_dependency_graph_is_acyclic` |
| The API imports contracts only | `test_api_edge_imports_only_module_contracts` |
| The shared kernel does not know modules | `test_shared_kernel_does_not_know_about_modules_or_outer_layers` |
| Domain and contracts are framework-free | `test_domain_contract_rules_and_ports_are_framework_free` |
| Only the composition root commits | `test_only_the_composition_root_commits` |
| Every module shares one session | `test_every_module_shares_the_request_session` |
| Tables are prefixed by owner | `test_every_table_is_prefixed_with_its_owner` |
| No cross-module foreign keys | `test_no_foreign_key_crosses_a_module_boundary` |

These tests cannot prove the design is good. They prove the arrows in this README still match the arrows
in the code.

### WHY / WHAT / HOW / WHEN in this phase

| Question | Answer |
|---|---|
| **WHY** | To make feature ownership explicit before distribution makes mistakes expensive. |
| **WHAT** | Four modules, four contracts, a small shared kernel, module-owned tables, one request transaction. |
| **HOW** | Contract-only imports, frozen snapshots, private internals, plain cross-module IDs, `get_scope`, AST + metadata guards. |
| **WHEN** | When a single deployable is still the right operational choice but the codebase needs clear ownership and a credible path to services. |

---

## 9. How Does a Request Travel Through the Application?

### The request pipeline

```mermaid
flowchart LR
    REQ["HTTP request"] --> VAL["FastAPI validation<br/>Pydantic schemas"]
    VAL --> DEP["get_scope<br/>session + all module services"]
    DEP --> ROUTER["router<br/>contract only"]
    ROUTER --> SERVICE["module service"]
    SERVICE --> DOMAIN["module domain<br/>rules"]
    SERVICE --> REPO["module repository<br/>SQL and flush"]
    REPO --> DB[("SQLite")]
    DEP --> COMMIT["commit on success"]
    DEP --> ROLLBACK["rollback on exception"]
```

The important detail is that the dependency creates the whole scope **before** the router runs. A router
cannot accidentally use a different session for another module.

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant Client
    participant Router as Orders router
    participant Scope as get_scope
    participant Ordering as OrderingService
    participant Customers as Customers contract
    participant Catalog as Catalog contract
    participant Mail as Notifications contract
    participant DB as SQLAlchemy session

    Client->>Router: POST /customers/1/orders
    Router->>Scope: create request scope
    Scope->>Ordering: checkout(customer_id, card)
    Ordering->>Customers: get(customer_id)
    Customers->>DB: SELECT customers_accounts
    Ordering->>DB: INSERT ordering_orders (PENDING)
    loop each cart line
        Ordering->>Catalog: reserve_stock(product_id, quantity)
        Catalog->>DB: UPDATE catalog_products WHERE stock >= quantity
    end
    Ordering->>Ordering: gateway.charge(...)
    alt payment approved
        Ordering->>DB: INSERT ordering_payments (SUCCESS)
        Ordering->>DB: UPDATE ordering_orders (CONFIRMED)
        Ordering->>DB: clear ordering_cart_items
        Ordering->>Mail: send_order_created(OrderEmail)
        Mail->>DB: INSERT notifications_entries
        Scope->>DB: COMMIT
        Router-->>Client: 201 CONFIRMED
    else payment declined
        Ordering->>DB: payment FAILED + order PAYMENT_FAILED
        Ordering->>Catalog: release_stock(...)
        Scope->>DB: COMMIT
        Router-->>Client: 402 payment_declined
    end
```

Read it from the outside in:

1. FastAPI validates the body and creates the `AppScope`.
2. The router calls `scope.ordering.checkout(...)`. It does not know that catalogs, customers or
   notifications exist.
3. `OrderingService` reads the customer through the contract, builds frozen order lines from catalog
   snapshots, inserts the order, and reserves stock line by line.
4. The gateway is called. This is simulated, but the code is written where a real call would be.
5. On approval, the payment and order are updated, the cart is cleared, and the notification module
   records the message. All of it is in the same session.
6. `get_scope` commits once. On any exception it rolls back once.

### A read request: `GET /api/v1/customers/1/cart`

1. `get_scope` creates a session and all module services.
2. `scope.ordering.get_cart(1)` reads the customer through the customers contract.
3. If no cart exists, ordering creates one lazily. Customer creation stays a customers-only concern.
4. The cart row stores only product IDs and quantities. The service enriches each line through
   `catalog.find_product()`.
5. If a product has disappeared, the line still renders with `(unavailable product)` and a zero price.
6. The response schema maps `CartSnapshot` to JSON. No domain object is serialized directly.

### Listing notifications

1. The edge first calls `scope.customers.get(customer_id)` so an unknown customer still returns `404`.
2. It then calls `scope.notifications.list_for_customer(...)`.
3. Notifications returns a page of frozen snapshots ordered newest first.
4. The notifications module never looks at customers or orders tables.

### The anti-pattern this phase prevents

```python
# DO NOT DO THIS: the HTTP edge orchestrates three modules directly.
# A rule change in checkout now requires editing the router too.
customer = scope.customers.get(customer_id)
cart = scope.ordering.get_cart(customer_id)
for item in cart.items:
    scope.catalog.reserve_stock(item.product_id, item.quantity)
scope.notifications.send_order_created(...)
```

Checkout is a business workflow, not an HTTP detail. It belongs in the ordering service, where it can be
tested without a router and reused by a future worker. The edge should translate, not orchestrate.

---

## 10. Step-by-Step Workflow

### Application startup

1. `create_app()` reads `Settings` through `get_settings()`.
2. If no `Application` is supplied, it calls `build_application(settings)`.
3. `build_application()` creates the engine, a session factory, the clock, the payment gateway, the
   health probe and two callables: `initialize` and `drop`.
4. `create_app()` stores the `Application` on `app.state.application` and registers the error handlers.
5. Routers are mounted under `/api/v1`; `/health` stays outside the version prefix.
6. FastAPI's lifespan calls `core.initialize()` unless a test disabled it.
7. `initialize()` is `create_schema(engine)`: it imports every module's models and runs
   `Base.metadata.create_all()`.
8. A router never receives a service, repository or model. It receives an `AppScope` whose attributes are
   typed as module contracts.

The startup path contains **no module knowledge outside `app/schema.py` and `app/composition.py`**. The
shared kernel is not polluted with imports of business modules just because SQLAlchemy needs them
registered.

### Happy-path checkout over HTTP

1. FastAPI validates `OrderCreate`; an invalid card number or missing holder never reaches business code.
2. `get_scope()` creates one session and wires all four module services on it.
3. The orders router calls `scope.ordering.checkout(customer_id, card_number=..., card_holder=...)`.
4. `OrderingService` reads the customer through the customers contract. An unknown customer raises
   `NotFoundError`.
5. It loads the cart through its own repository. A missing or empty cart raises a `ConflictError` with
   `reason = empty_cart`.
6. `_checkout_lines()` reads every product through `catalog.find_product()`, rejects inactive or
   under-stocked products, and builds `OrderLineInput` values with frozen names and prices.
7. `Order.create()` computes the total with `Money` and inserts the order in `PENDING`.
8. Each line is reserved with `catalog.reserve_stock(product_id, quantity)`. The catalog repository runs a
   conditional `UPDATE`; a lost race raises `insufficient_stock`, and the request transaction rolls back.
9. A `PENDING` payment is created, attached to the order, and the gateway charges the total.
10. On approval: payment becomes `SUCCESS`, order becomes `CONFIRMED`, the cart is cleared, and an
    `ORDER_CREATED` `OrderEmail` is sent through the notifications contract.
11. The notifications module composes the subject and body and inserts `notifications_entries`.
12. `get_scope()` commits **once**. Order, stocks, payment, cart and notification become durable together.
13. The router maps the returned `OrderSnapshot` to `OrderRead` and returns `201`.

### Declined payment

1. Stock has already been reserved, so it must be released.
2. The gateway returns `PaymentResult(success=False, failure_reason="card_declined")`.
3. The service marks the payment `FAILED` and the order `PAYMENT_FAILED`.
4. It calls `catalog.release_stock()` for every line.
5. It saves the order and payment and returns `CheckoutResult(declined=True, reason=...)`.
6. `get_scope()` sees no exception, so it commits. The failed order is history worth keeping.
7. The router turns the returned value into `402 payment_declined` with `order_id` and `reason`.
8. The cart is intentionally kept so the customer can retry.

This is the one place where Phase 4 deliberately differs from Phases 1–3. Earlier phases raised
`PaymentDeclinedError`; here the decline is a value because the failed record **must commit**. Raising
would trigger `get_scope`'s rollback and erase the evidence.

### Cancellation

1. The order is loaded with its lines and payment.
2. `order.cancel(now)` validates the state machine and sets `CANCELLED` plus `cancelled_at`.
3. The customer is read through the customers contract so the notification has a recipient and name.
4. `orders.try_transition(expected=CONFIRMED, target=CANCELLED)` performs a compare-and-set. A concurrent
   cancellation loses and receives `409 concurrent_update`.
5. Stock is returned for every line through the catalog contract.
6. A successful payment is refunded through the gateway and marked `REFUNDED`.
7. An `ORDER_CANCELLED` `OrderEmail` is recorded by the notifications module.
8. `get_scope()` commits the state change, stock, refund and notification together.

### Fulfilment status

1. The current order is loaded; an unknown id returns `404`.
2. `order.transition_to(target)` validates `CONFIRMED → SHIPPED → DELIVERED`.
3. The expected status is captured **before** the transition and used in a compare-and-set `UPDATE`.
4. An invalid transition raises `BusinessRuleViolation` and maps to `409 invalid_transition`.
5. `PATCH /orders/{id}/status` can never cancel: cancellation has inventory and financial side effects,
   so it remains a separate operation.

### Reading a cart

1. The ordering service asks the customers contract whether the customer exists.
2. It loads the cart through its own repository. If none exists, it creates one lazily.
3. Cart rows contain only `product_id` and `quantity`; names and prices are read through
   `catalog.find_product()` while building the snapshot.
4. A product that has disappeared renders as `(unavailable product)` with a zero price instead of
   breaking the read.
5. The `CartSnapshot` is mapped to Pydantic at the edge; no ORM object is serialized.

Lazy cart creation is a deliberate ownership choice: creating a customer stays a customers-only concern,
and the ordering module owns the cart lifecycle.

### Listing notifications

1. The router first calls `scope.customers.get(customer_id)` so an unknown customer still returns `404`.
2. It then calls `scope.notifications.list_for_customer(...)`.
3. Notifications returns a page of frozen snapshots, newest first.
4. The notifications module never reads the customers or orders tables. The existence check lives at the
   HTTP edge, which is the only place allowed to combine two contracts for a response shape.

### Creating and updating a customer

1. The router maps `model_fields_set` to `UNSET` for absent PATCH fields.
2. The customers service normalizes the e-mail with the shared `Email` value object.
3. It pre-checks the unique e-mail and returns `409 email_already_exists`.
4. The repository calls `flush()` so the generated id is available; it never commits.
5. `get_scope()` commits when the request succeeds.

### Updating a product or its stock

1. The request reaches the catalog service through its contract.
2. The product entity validates positive money, non-negative stock and a non-empty name.
3. The repository flushes and returns a `ProductSnapshot`.
4. Because the phase uses conditional stock statements, a concurrent restock cannot corrupt the invariant
   `stock_quantity >= 0`.

---

## 11. Explanation of Important Code Files

### `app/modules/customers/contract.py`

The template for every module. It contains a Protocol and frozen snapshots, and nothing else:

```python
@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    id: int
    name: str
    email: str
    phone: str | None
    created_at: datetime
    updated_at: datetime


@runtime_checkable
class Customers(Protocol):
    def create(self, *, name: str, email: str, phone: str | None = None) -> CustomerSnapshot: ...
    def get(self, customer_id: int) -> CustomerSnapshot: ...
    def find(self, customer_id: int) -> CustomerSnapshot | None: ...
    def update(self, customer_id: int, **fields: object) -> CustomerSnapshot: ...
```

Two details matter:

1. **Snapshots are frozen.** A caller cannot mutate module state by holding a returned object.
2. **The Protocol is the caller's type.** The concrete `CustomerService` is an implementation detail that
   only the composition root imports.

The `find`/`get` pair is a small but useful distinction: internal workflows that tolerate absence use
`find`, while public HTTP reads use `get` and receive the standard `404`. Neither method leaks an ORM row.

### `app/modules/catalog/repository.py`

The catalog repository owns two kinds of correctness that are easy to get wrong in a monolith:

```python
def reserve_stock(self, product_id: int, quantity: int) -> bool:
    statement = (
        update(ProductModel)
        .where(
            ProductModel.id == product_id,
            ProductModel.is_active.is_(True),
            ProductModel.stock_quantity >= quantity,
        )
        .values(stock_quantity=ProductModel.stock_quantity - quantity)
        .execution_options(synchronize_session="fetch")
    )
    result = self.session.execute(statement)
    return result.rowcount == 1
```

A read-then-write would be a race. The `WHERE` clause makes the database the arbiter, and `False` tells
the ordering service that somebody else won. `release_stock()` uses the same conditional-update style in
the opposite direction. Because the repository only flushes, the reservation participates in the caller's
transaction and is undone if a later line fails.

### `app/modules/ordering/service.py`

The only service that coordinates several modules. Its constructor makes the dependencies explicit:

```python
class OrderingService(Ordering):
    def __init__(
        self,
        *,
        carts: CartRepository,
        orders: OrderRepository,
        payments: PaymentRepository,
        customers: Customers,
        catalog: Catalog,
        notifications: Notifications,
        gateway: PaymentGateway,
        clock: Clock,
    ) -> None: ...
```

Read the type annotations as the architecture: cart, order and payment repositories are its own; customer,
catalog and notification types are **contracts**, never services, repositories or models. The checkout
sequence is documented in Section 9. The important structural property is that the service contains the
workflow, so a future background worker can call it without an HTTP request.

### `app/composition.py`

The composition root and the only place that knows every concrete class together:

```python
@dataclass(slots=True)
class AppScope:
    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering

    def commit(self) -> None:
        self.session.commit()
```

`Application.scope()` creates one session, constructs four services on it, and returns them typed as
contracts. `build_application()` accepts an optional engine, session factory, gateway, clock and health
probe so tests can substitute in-memory SQLite and deterministic fakes without production code exposing
infrastructure.

`initialize` and `drop` are callables rather than methods so the composition root does not have to import
FastAPI, and the shared kernel does not have to know about modules.

### `app/api/dependencies.py`

The transaction boundary in nine lines:

```python
def get_scope(application: Application = Depends(get_application)) -> Iterator[AppScope]:
    scope = application.scope()
    try:
        yield scope
        scope.commit()
    except Exception:
        scope.rollback()
        raise
    finally:
        scope.close()
```

This is the **only** commit in the application. It makes the modular monolith's central promise true:
several modules write in one request, and a failure anywhere rolls all of it back. It is also the seam
that will disappear in Phase 6, when modules get their own transactions and consistency becomes eventual.

### `app/api/routers/orders.py`

The router translates between HTTP and one contract:

```python
def create_order(customer_id: int, payload: OrderCreate, scope: AppScope = Depends(get_scope)):
    result = scope.ordering.checkout(
        customer_id,
        card_number=payload.payment.card_number,
        card_holder=payload.payment.card_holder,
    )
    if result.declined:
        body = ErrorResponse(
            error=ErrorBody(
                code="payment_declined",
                message="Payment was declined",
                details={"order_id": result.order.id, "reason": result.reason},
            )
        )
        return JSONResponse(status_code=402, content=body.model_dump(mode="json"))
    return OrderRead.from_snapshot(result.order)
```

Every other route is the same shape: validate, call exactly one contract method, map a snapshot to a
response model. `OrderRead.from_snapshot()` is explicit on purpose; `from_attributes` on a domain object
would silently change the public API whenever an internal field changed.

Returning a `JSONResponse` bypasses `response_model` validation, which is exactly what is needed here:
the transaction still commits the failed order, while the client receives the documented error envelope.

### `app/modules/notifications/contract.py`

The notifications module proves that a contract can be dependency-free even when its caller knows more:

```python
@dataclass(frozen=True, slots=True)
class OrderEmail:
    kind: NotificationType
    customer_id: int
    customer_name: str
    recipient: str
    order_id: int
    amount_cents: int
```

The module does not import `customers.contract` or `ordering.contract`. Everything it needs arrives by
value, which keeps the module graph acyclic and makes the payload look like a future event. The HTTP edge
performs the customer-existence check for listing because that is a response-shape concern, not an email
concern.

### `app/schema.py`

A small file with a large architectural job: SQLAlchemy needs every model imported before
`Base.metadata.create_all()`, but `app/shared/database.py` must not import business modules. `schema.py`
is the assembly point:

```python
def register_models() -> None:
    from app.modules.catalog import models as _catalog  # noqa: F401
    from app.modules.customers import models as _customers  # noqa: F401
    from app.modules.notifications import models as _notifications  # noqa: F401
    from app.modules.ordering import models as _ordering  # noqa: F401
```

This is not ceremony. It is the difference between "the kernel is unaware of modules" and "the kernel
happens not to import them yet".

### `app/api/errors.py`

The only file that knows both vocabularies. Modules raise `NotFoundError`, `ConflictError`,
`BusinessRuleViolation` or `ValidationError`; the handlers map them to `404`, `409`, `409` and `422`. The
`IntegrityError` handler converts a constraint race into `409 constraint_violation` without leaking SQL.
HTTP status codes never appear inside a module.

### `tests/test_architecture.py`

The README's claims as executable checks: contract-only imports, self-contained contracts, an acyclic
module graph, a contract-only API edge, a module-free shared kernel, framework-free domain and contracts,
no `commit()` in modules, one shared session, prefixed tables, no cross-module foreign keys, and child
tables only inside ordering.

### `tests/conftest.py`

The test wiring is the same composition root as production, with different adapters:

```python
application = build_application(
    get_settings(),
    engine=engine,
    session_factory=session_factory,
    gateway=fake_gateway,
    clock=clock,
)
```

The `scope` fixture creates a request-like scope for module tests. The `client` fixture wraps the same
application in FastAPI with `init_database_on_startup=False`, so tests never touch `ecommerce.db`.

### Where to look first

1. `app/modules/customers/contract.py` — the shape every module follows.
2. `app/modules/ordering/service.py` — the only cross-module workflow.
3. `app/composition.py` — one session, four modules.
4. `app/api/dependencies.py` — the single commit point.
5. `tests/test_architecture.py` — the rules that keep the folders honest.
6. `app/modules/catalog/repository.py` — atomic stock without a distributed lock.

---

## 12. Database Design

The schema is **logically split but physically shared**. There is one SQLite file, but every table has one
owning module, and ownership is visible in the table name.

### ER diagram

```mermaid
erDiagram
    CUSTOMERS_ACCOUNTS ||..o| ORDERING_CARTS : "plain customer_id"
    CUSTOMERS_ACCOUNTS ||..o{ ORDERING_ORDERS : "plain customer_id"
    CUSTOMERS_ACCOUNTS ||..o{ NOTIFICATIONS_ENTRIES : "plain customer_id"

    CATALOG_PRODUCTS ||..o{ ORDERING_CART_ITEMS : "plain product_id"
    CATALOG_PRODUCTS ||..o{ ORDERING_ORDER_ITEMS : "plain product_id"

    ORDERING_CARTS ||--o{ ORDERING_CART_ITEMS : "FK cart_id"
    ORDERING_ORDERS ||--o{ ORDERING_ORDER_ITEMS : "FK order_id"
    ORDERING_ORDERS ||--o| ORDERING_PAYMENTS : "FK order_id"
    ORDERING_ORDERS ||..o{ NOTIFICATIONS_ENTRIES : "plain order_id"

    CUSTOMERS_ACCOUNTS {
        int id PK
        string name
        string email UK
        string phone
        datetime created_at
        datetime updated_at
    }

    CATALOG_PRODUCTS {
        int id PK
        string name
        text description
        int price_cents
        int stock_quantity
        bool is_active
        datetime created_at
        datetime updated_at
    }

    ORDERING_CARTS {
        int id PK
        int customer_id "plain reference"
        datetime created_at
        datetime updated_at
    }

    ORDERING_CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id "plain reference"
        int quantity
        datetime created_at
        datetime updated_at
    }

    ORDERING_ORDERS {
        int id PK
        int customer_id "plain reference"
        string status
        int total_cents
        datetime cancelled_at
        datetime created_at
        datetime updated_at
    }

    ORDERING_ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id "plain reference"
        string product_name
        int unit_price_cents
        int quantity
        int line_total_cents
        datetime created_at
        datetime updated_at
    }

    ORDERING_PAYMENTS {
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

    NOTIFICATIONS_ENTRIES {
        int id PK
        int customer_id "plain reference"
        int order_id "plain reference"
        string type
        string channel
        string recipient
        string subject
        text body
        string status
        datetime created_at
        datetime updated_at
    }
```

Solid lines are real foreign keys and always stay inside one module. Dashed lines are references by
value: the ID is stored, but the database cannot enforce it. This is the visual version of the extraction
trade-off.

### Tables and owners

| Module | Table | Important constraints |
|---|---|---|
| `customers` | `customers_accounts` | `email` unique and indexed; stored lowercase by `Email` |
| `catalog` | `catalog_products` | `price_cents > 0`; `stock_quantity >= 0`; indexed name |
| `ordering` | `ordering_carts` | `customer_id` unique: one cart per customer |
| | `ordering_cart_items` | `(cart_id, product_id)` unique; `quantity > 0`; FK to cart |
| | `ordering_orders` | `total_cents >= 0`; index on `(customer_id, created_at)` |
| | `ordering_order_items` | `unit_price_cents > 0`; `quantity > 0`; FK to order |
| | `ordering_payments` | `amount_cents > 0`; FK to order; one payment per order |
| `notifications` | `notifications_entries` | `customer_id` indexed; `order_id` nullable; no cross-module FK |

The architecture test asserts all of it:

```python
for model in tables:
    assert model.__tablename__.startswith(prefix)
```

### Why prefixes instead of schemas

SQLite has no per-module schema that behaves like PostgreSQL's `CREATE SCHEMA`. Prefixes give the same
review benefit with zero infrastructure: a query log line, a migration name or a backup script immediately
tells you which module owns the data. In PostgreSQL, the same ownership could be expressed as one schema
per module, and the code would not change shape.

### Why cross-module references are plain integers

`ordering_orders.customer_id` and `ordering_order_items.product_id` identify rows in other modules, but
they are not foreign keys. The consequences are deliberate:

- **Gain:** catalog and customers can be extracted without dropping a constraint or sharing a migration
  history.
- **Lose:** the database will not stop a dangling reference. The application validates before writing,
  and a future distributed version needs eventual-consistency checks.

Inside a module, foreign keys are still real and cascade where the child cannot outlive the parent:

```python
class OrderItemModel(TimestampMixin, Base):
    __tablename__ = "ordering_order_items"
    order_id: Mapped[int] = mapped_column(
        ForeignKey("ordering_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(nullable=False)  # catalog owns this ID
```

The test `test_no_foreign_key_crosses_a_module_boundary` enforces the split in both directions.

### Why the cart stores only product references

A cart is intent, not a price quote. Storing `product_name` or `price_cents` in `ordering_cart_items`
would duplicate catalog facts and go stale. The service joins through the contract at read time and
computes the total from current prices. The cost is an extra contract call per line; the benefit is that
a price change is immediately visible in every cart.

Orders do the opposite on purpose: `ordering_order_items` freezes `product_name`, `unit_price_cents` and
`line_total_cents`. History must not follow the catalog.

### Status values

- `OrderStatus`: `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED`.
- `PaymentStatus`: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.
- `NotificationType`: `ORDER_CREATED`, `ORDER_CANCELLED`.
- `NotificationStatus`: `SENT`, `FAILED`.

Enums are stored as strings (`native_enum=False`, length 32), which keeps SQLite portable and avoids
database-specific enum types. The values are defined in the module contracts because they cross the
boundary; the database representation is a module-internal decision.

### Why prices are integer cents

SQLite has no exact `DECIMAL` storage class, and floating point breaks money (`0.1 + 0.2 != 0.3`). Integer
cents are exact in the database, inside `Money`, and in every calculation. The API converts to a decimal
string with two places.

### No migrations in this phase

`create_schema()` calls `Base.metadata.create_all()`. That is acceptable for a lab that starts from an
empty file and has no deployment strategy. A real modular monolith would use Alembic, ideally with one
migration branch or version table per module, so schema changes follow the same ownership boundaries as
the code. Migrations become unavoidable in Phase 6, where modules no longer share a deployment.

### The transaction view of the schema

In one checkout request the session touches:

```text
customers_accounts   SELECT
catalog_products     UPDATE (once per line)
ordering_orders      INSERT, UPDATE
ordering_order_items INSERT
ordering_payments    INSERT, UPDATE
ordering_cart_items  DELETE
notifications_entries INSERT
```

All of it shares one transaction. That is what a monolith buys: a multi-module workflow with no saga, no
compensation and no eventual consistency. Phase 5 keeps this transaction and changes how the notification
is delivered; Phase 6 removes the shared transaction and has to pay for it.

---

## 13. API Endpoints and Example Requests

The HTTP contract is **exactly the same as Phases 1–3**: 14 paths and 19 operations. Keeping it identical
is what makes the architectural comparison meaningful. A client written for Phase 1 works here unchanged.

| Method | Path | Module used | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/customers` | customers | Create a customer |
| `GET` | `/api/v1/customers/{customer_id}` | customers | Read a customer |
| `PATCH` | `/api/v1/customers/{customer_id}` | customers | Partially update a customer |
| `POST` | `/api/v1/products` | catalog | Create a product |
| `GET` | `/api/v1/products` | catalog | List, paginate, search, filter |
| `GET` | `/api/v1/products/{product_id}` | catalog | Read a product |
| `PATCH` | `/api/v1/products/{product_id}` | catalog | Partially update a product |
| `PATCH` | `/api/v1/products/{product_id}/stock` | catalog | Set stock |
| `GET` | `/api/v1/customers/{customer_id}/cart` | ordering (+ customers) | Read the cart |
| `POST` | `/api/v1/customers/{customer_id}/cart/items` | ordering (+ customers, catalog) | Add or merge a product |
| `PATCH` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | ordering (+ customers, catalog) | Change quantity |
| `DELETE` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | ordering (+ customers) | Remove a product |
| `POST` | `/api/v1/customers/{customer_id}/orders` | ordering + all others | Checkout |
| `GET` | `/api/v1/customers/{customer_id}/orders` | ordering (+ customers) | Order history |
| `GET` | `/api/v1/orders/{order_id}` | ordering | Read an order |
| `POST` | `/api/v1/orders/{order_id}/cancel` | ordering + catalog, notifications | Cancel and refund |
| `PATCH` | `/api/v1/orders/{order_id}/status` | ordering | Advance fulfilment |
| `GET` | `/api/v1/customers/{customer_id}/notifications` | notifications (+ customers check) | List simulated e-mails |
| `GET` | `/health` | shared + database | Service and database health |

The third column is the interesting one. The **path shape** is unchanged, but the edge now calls one
contract per operation, or two when a response needs an existence check. No router imports more than
contracts.

### Example flow (bash / curl)

```bash
BASE=http://127.0.0.1:8000

# 1. Customer
curl -s -X POST $BASE/api/v1/customers \
  -H "Content-Type: application/json" \
  -d '{"name":"Ada Lovelace","email":"ada@example.com","phone":"555-0100"}'

# 2. Product
curl -s -X POST $BASE/api/v1/products \
  -H "Content-Type: application/json" \
  -d '{"name":"Mechanical Keyboard","description":"Hot-swappable","price":"129.90","stock_quantity":10}'

# 3. Add two units to the cart
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":2}'

# 4. Inspect the cart
curl -s $BASE/api/v1/customers/1/cart

# 5. Checkout - approved card
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Refill the cart and use a declined card -> HTTP 402
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1}'
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 7. Cancel -> stock restored + payment refunded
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

### One missing endpoint is deliberate

There is no `POST /customers/{id}/cart`. The cart is created lazily the first time ordering needs it.
Phase 1 created it during customer creation; Phase 4 moved that detail to the module that owns carts, and
kept the API identical by making the read self-healing. This is a small example of ownership changing an
implementation without changing the contract.

---

## 14. Example Responses

### `201 Created` — customer

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": "+90 555 000 0000",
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

Money is a decimal string with two places, never a JSON float.

### `200 OK` — empty cart

```json
{
  "id": 1,
  "customer_id": 1,
  "items": [],
  "total": "0.00",
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:00:00Z"
}
```

### `200 OK` — cart with a line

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

The product name and price above were read through `catalog.find_product()`, not stored in
`ordering_cart_items`.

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

The failed order is readable through `GET /api/v1/orders/2` with status `PAYMENT_FAILED`, its payment has
`"status": "FAILED"` and `"failure_reason": "card_declined"`, stock is restored, and the cart still has its
items. All of that was committed despite the `402`.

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

### `409 Conflict` — duplicate e-mail

```json
{
  "error": {
    "code": "conflict",
    "message": "A customer with this email already exists",
    "details": {
      "reason": "email_already_exists",
      "email": "ada@example.com"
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
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the modular monolith lab.",
      "status": "SENT",
      "created_at": "2026-01-01T10:10:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

### `200 OK` — health

```json
{
  "status": "ok",
  "database": "ok"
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

The same shape covers module errors, FastAPI validation errors, HTTP errors and database constraint
violations. Clients branch on `error.code` and inspect `error.details.reason`.

### Mapping table

| Source | Exception or value | HTTP | `error.code` |
|---|---|---|---|
| Domain | `ValidationError` | 422 | `validation_error` |
| Domain | `BusinessRuleViolation` | 409 | `conflict` |
| Module service | `NotFoundError` | 404 | `not_found` |
| Module service | `ConflictError` | 409 | `conflict` |
| Ordering service | `CheckoutResult(declined=True)` | 402 | `payment_declined` |
| FastAPI | `RequestValidationError` | 422 | `validation_error` |
| SQLAlchemy | `IntegrityError` | 409 | `conflict`, `reason = constraint_violation` |
| Starlette | `HTTPException` 404 | 404 | `not_found` |
| Starlette | `HTTPException` 405 | 405 | `method_not_allowed` |
| Starlette | other `HTTPException` | same | `http_error` |

The first four rows are shared-kernel errors. No module imports FastAPI, and no status code appears inside
`app/modules`.

### The decline is not an exception here

Phases 1–3 raised `PaymentDeclinedError` and mapped it in an exception handler. Phase 4 returns a
`CheckoutResult`:

```python
if not result.success:
    ...
    # Return normally: the request transaction must commit the failed payment
    # record. The HTTP edge maps ``declined`` to 402.
    return CheckoutResult(order=self._order_snapshot(order), declined=True, reason=reason)
```

Why the change? `get_scope()` rolls back on exceptions. Raising would erase the `PAYMENT_FAILED` order and
its `FAILED` payment, which are exactly the records an operator needs. The router builds the same error
envelope and returns `402` via `JSONResponse`, so the API contract is unchanged while the persistence
behavior is correct.

This is a general lesson: **not every business failure is an exception**. A failure that must be recorded
is a return value; a failure that must abort the request is an exception.

### Validation failures

Pydantic rejects malformed bodies before a module is called:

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

A domain `ValidationError` uses the same status and code, so a rejected value object is indistinguishable
from a rejected request shape at the transport level. Both are client errors.

### Atomicity on error

Every error raised after a partial write is followed by `scope.rollback()`. This is what makes a failed
checkout safe:

- the order row is removed,
- reservations are undone,
- no payment row survives,
- the cart is unchanged,
- no notification is recorded.

The exception to the rule is the decline path, which deliberately returns normally so the failed attempt
commits. Tests assert both behaviors: `test_insufficient_stock_at_checkout_returns_409_and_rolls_back` and
`test_declined_payment_returns_402_and_keeps_cart`.

### Constraint races

Services pre-check duplicates, but two concurrent requests can still reach the unique e-mail constraint.
The `IntegrityError` handler logs the SQL and returns a generic `409`; it never leaks table or column
names.

### Deliberately not handled

- no retry policy for gateway failures,
- no idempotency key for checkout or cancellation,
- no dead-letter queue, because there is no broker,
- no distinction between a declined card and a provider outage,
- no cross-module referential-integrity repair job, because references are plain IDs.

These are documented limitations. Later phases address them, and the modular monolith is the baseline
that shows exactly what distribution will cost.

---

## 16. Testing Strategy

### Test layout

```text
tests/
├── domain/              34  pure entity and value-object tests
├── modules/             43  contract-level service tests on a request scope
├── api/                 39  HTTP contract, error envelope, OpenAPI parity
└── test_architecture.py 22  boundary, ownership, transaction and wiring guards
                        ---
                        138
```

| Suite | Count | What it proves | Dependencies |
|---|---:|---|---|
| `tests/domain` | 34 | Money, e-mail, cart rules, order state machine, stock invariants | none |
| `tests/modules` | 43 | Each module's contract behavior, cross-module checkout, decline, cancel | in-memory SQLite + fakes |
| `tests/api` | 39 | HTTP status codes, error envelope, pagination, OpenAPI parity | FastAPI + in-memory SQLite |
| `tests/test_architecture.py` | 22 | Imports, module graph, table ownership, foreign keys, one commit point | source files + metadata |
| **Total** | **138** | | |

The counts are deliberately broken down because the total alone hides the shape of the suite. Most tests
are integration tests over a real session: a modular monolith's risk is boundary erosion, not a lack of
unit tests.

### Test database

Every suite gets a fresh in-memory SQLite engine:

```python
@pytest.fixture()
def engine() -> Iterator[Engine]:
    test_engine = build_engine("sqlite://", poolclass=StaticPool)
    create_schema(test_engine)
    try:
        yield test_engine
    finally:
        drop_schema(test_engine)
        test_engine.dispose()
```

`StaticPool` keeps one connection alive so every session sees the same database. `create_schema()` is the
same function production uses, so the tests exercise the real registration path, not a hand-written
`create_all()` list.

### The scope fixture is the unit of integration

Module tests do not build services by hand. They request an `AppScope` from the application, exactly like
a request:

```python
@pytest.fixture()
def scope(application: Application) -> Iterator[AppScope]:
    request_scope = application.scope()
    try:
        yield request_scope
    finally:
        request_scope.close()
```

This means a module test can call `scope.ordering.checkout(...)` and get the same wiring, the same fakes
and the same shared session as HTTP. The only thing missing is the router.

### Fakes

`tests/fakes.py` provides two deterministic adapters:

- `FakeClock` advances one second per call, so timestamps and ordering are stable.
- `FakePaymentGateway` reproduces the `0002` decline rule and records charges and refunds.

Everything else is real: real SQL, real repositories, real module services. The fakes stop at the system
boundary, which is where production also has a boundary.

### Domain tests are genuine unit tests

No database, no FastAPI, no fixtures:

```python
def test_order_total_freezes_prices() -> None:
    order = Order.create(
        customer_id=1,
        lines=[OrderLineInput(product_id=1, product_name="Keyboard", unit_price_cents=12990, quantity=2)],
        now=NOW,
    )

    assert order.total.cents == 25980
```

Module tests cover the behavior that needs persistence: cart merging, stock boundaries, checkout,
decline restoration, cancellation and fulfilment.

### API tests

`tests/api/test_openapi_contract.py` locks the surface at 19 operations and 14 paths and asserts that the
checkout response documents `402`. The other API files cover:

| File | Focus |
|---|---|
| `test_customers_api.py` | creation, duplicate e-mail, PATCH semantics, error envelope |
| `test_products_api.py` | money serialization, pagination, search, active filter, validation |
| `test_carts_api.py` | lazy cart, merge, stock boundaries, current price, missing resources |
| `test_orders_api.py` | checkout, decline, rollback, cancellation, refund, transitions, history |
| `test_notifications_api.py` | message content, `404` parity, pagination |
| `test_health_api.py` | database probe |

The checkout tests assert the whole observable consequence, not only the response:

```python
assert product_after["stock_quantity"] == 8
assert cart_after["items"] == []
assert notifications["total"] == 1
```

That single test crosses three modules. If any boundary is wrong, it fails.

### The architecture suite is not optional

A modular monolith without automated boundary checks is a folder convention. The 22 tests are the
enforcement mechanism:

| Rule | Test |
|---|---|
| Cross-module imports go through `contract` | `test_module_cross_imports_only_the_contract` |
| Contracts are self-contained | `test_contracts_do_not_depend_on_other_module_contracts` |
| The module graph is acyclic | `test_module_dependency_graph_is_acyclic` |
| The API imports contracts only | `test_api_edge_imports_only_module_contracts` |
| The shared kernel does not know modules | `test_shared_kernel_does_not_know_about_modules_or_outer_layers` |
| Domain, contracts, rules and ports are framework-free | `test_domain_contract_rules_and_ports_are_framework_free` |
| Shared value objects are framework-free | `test_shared_value_objects_and_errors_are_framework_free` |
| Only the composition root commits | `test_only_the_composition_root_commits` |
| Every module shares the request session | `test_every_module_shares_the_request_session` |
| Tables are prefixed by owner | `test_every_table_is_prefixed_with_its_owner` |
| No cross-module foreign keys | `test_no_foreign_key_crosses_a_module_boundary` |
| Cross-module IDs are plain columns | `test_cross_module_reference_columns_are_plain_integers` |
| Child tables stay inside ordering | `test_cart_and_order_lines_are_the_only_child_tables` |

The import tests parse files with `ast`; the data tests inspect `Base.metadata`. Neither can be satisfied
by a comment.

### Running the tests

```bash
pytest
# or
python -m pytest -q
```

Expected result:

```text
138 passed
```

### What the suite proves

- A customer, cart, checkout and cancellation flow works end to end.
- Stock is reserved atomically and released on decline and cancellation.
- A declined payment returns `402` **and** commits its failed order and payment.
- An insufficient-stock checkout rolls back every write.
- Notifications are recorded once per event and never read another module's table.
- The cart total uses current catalog prices; order lines freeze them.
- Every table is owned by exactly one module, and no foreign key crosses a boundary.
- Modules cannot reach into each other's implementation, and only `get_scope()` commits.

### A note about the deprecation warning

Starlette's `TestClient` emits a warning about `httpx` versus `httpx2`. It is harmless and unrelated to the
architecture. Pinning a newer `httpx` or switching the test client removes it.

---

## 17. How to Run Locally

### Requirements

- Python 3.12 or newer
- `pip`
- No Docker, no external database, no broker

### Windows (PowerShell)

```powershell
cd 04-modular-monolith
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# tests
python -m pytest -q

# API
python -m uvicorn app.main:app --reload
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
cd 04-modular-monolith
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

The first start creates `ecommerce.db` with all eight tables. There is one process, one Uvicorn worker and
one database file, exactly as the architecture describes.

### Reset the database

Stop the server and delete the file:

```powershell
Remove-Item ecommerce.db
```

```bash
rm ecommerce.db
```

The next start recreates an empty schema. Because there are no migrations, a schema change also requires
deleting the file.

### Configuration

Copy `.env.example` to `.env` to override defaults:

```text
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO
```

`Settings` loads from environment variables or `.env`, and `get_settings()` caches one instance per
process.

### Where the modules show up at runtime

Nothing in the startup command mentions modules; that is the point. The modularity is inside the process:

```text
uvicorn app.main:app
└── create_app()
    └── build_application()
        ├── four module services
        ├── one shared kernel
        └── one SQLAlchemy session per request
```

To see the boundary, open the Swagger UI and note that the API surface is identical to the earlier
phases. Then read the source and see that `/orders` never imports a product service.

### A five-minute tour

```bash
# 1. create data
curl -s -X POST localhost:8000/api/v1/customers -H "Content-Type: application/json" \
  -d '{"name":"Ada Lovelace","email":"ada@example.com"}'
curl -s -X POST localhost:8000/api/v1/products -H "Content-Type: application/json" \
  -d '{"name":"Mechanical Keyboard","price":"129.90","stock_quantity":10}'
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":2}'

# 2. happy path
curl -s -X POST localhost:8000/api/v1/customers/1/orders -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 3. decline path
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1}'
curl -s -X POST localhost:8000/api/v1/customers/1/orders -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 4. inspect effects
curl -s localhost:8000/api/v1/customers/1/notifications
curl -s localhost:8000/api/v1/products/1
```

Then read `app/api/routers/orders.py` and `app/modules/ordering/service.py` side by side. The router knows
HTTP; the service knows the workflow. That division is the phase.

---

## 18. Common Mistakes

### 1. Treating module folders as the architecture

Creating `modules/customers/` and `modules/ordering/` changes nothing if ordering still imports
`customers.repository`. The boundary exists only when imports, tables and transactions obey it. The
architecture tests are what make the folders meaningful.

### 2. Importing another module's service

```python
# wrong: ordering now depends on a concrete implementation, not a published surface
from app.modules.customers.service import CustomerService
```

Import `app.modules.customers.contract` and type the dependency as `Customers`. The composition root is
the only place allowed to name `CustomerService`.

### 3. Importing another module's model

```python
# wrong: two modules now share one table definition
from app.modules.catalog.models import ProductModel
```

A model is the most private part of a module: it encodes storage decisions. Reading it from ordering means
catalog can never change a column without breaking another team.

### 4. Declaring a foreign key across modules

```python
# wrong: the database now couples ordering to catalog's table
product_id = mapped_column(ForeignKey("catalog_products.id"))
```

This looks harmless in a monolith and becomes a migration blocker the moment catalog is extracted. Store a
plain integer and validate through the contract.

### 5. Letting a module commit

```python
# wrong: a later failure cannot undo this write
self.session.commit()
```

A module that commits breaks the request transaction and makes cross-module atomicity impossible. Modules
`flush()`; `get_scope()` commits.

### 6. Committing in the router for one special case

If checkout needs an extra commit "just for the failed payment", the transaction boundary has moved into
an adapter. Return a value from the service and let `get_scope()` commit normally, as this phase does.

### 7. Putting business logic in the shared kernel

`app/shared` is vocabulary, not workflow. A helper like `shared/checkout.py` would make every module depend
on a workflow it does not own and recreate the single-core problem in a different folder.

### 8. Making contracts fat

A contract that mirrors every internal method is not a boundary; it is the implementation with extra
steps. Publish only what other modules need: snapshots, intention-revealing operations and the enums that
cross the boundary.

### 9. Leaking ORM objects through contracts

Returning a SQLAlchemy row lets callers lazy-load relationships, mutate the session and depend on internal
columns. Frozen snapshot dataclasses prevent all three.

### 10. Making snapshots mutable

A mutable DTO lets a caller change a value that looks persisted but is not. `frozen=True` is not
decoration; it is part of the contract's meaning.

### 11. Letting notifications import ordering

The moment `notifications/contract.py` imports `Ordering`, the module graph has a cycle candidate and the
module can no longer be extracted alone. Accept a self-contained `OrderEmail` instead.

### 12. Orchestrating modules in the router

```python
# wrong: a business workflow in the HTTP layer
customer = scope.customers.get(customer_id)
cart = scope.ordering.get_cart(customer_id)
for item in cart.items:
    scope.catalog.reserve_stock(item.product_id, item.quantity)
```

Checkout belongs in the ordering service, where it can be tested without HTTP and reused by a worker.

### 13. Assuming one database means no ownership

One file is a deployment detail. The logical ownership rules still apply, and they are what make the
extraction cheap later.

### 14. Assuming the shared transaction will exist forever

It will not. Phase 6 removes it, and any workflow that silently relied on a rollback across modules
becomes a saga or a compensating action. Writing the workflow in one service now makes that change
visible; scattering it across routers hides it.

### 15. Using a database-generated ID across modules before flush

If ordering stores a `product_id` it invented, the reference is meaningless. Read real IDs through the
contract, and rely on `flush()` only for IDs the current module owns.

### 16. Forgetting `synchronize_session` on conditional updates

A bulk `UPDATE` that bypasses the session's identity map can leave a loaded object with stale stock. The
catalog repository uses `synchronize_session="fetch"` so in-session state stays consistent.

### 17. Check-then-update stock

```python
if product.stock_quantity >= quantity:   # two requests can both pass
    product.stock_quantity -= quantity
```

Use `UPDATE ... WHERE stock_quantity >= :quantity` and let the database arbitrate. A module boundary does
not remove race conditions; it only localizes them.

### 18. Treating the cart as a reservation

Adding to a cart must not decrement stock. Abandoned carts would lock inventory forever. Reservation
happens during checkout, atomically.

### 19. Storing prices in the cart

A stored cart price goes stale. Read current prices through catalog and compute the total; freeze prices
only when the order is created.

### 20. Publishing to a broker from inside the transaction

This phase records a notification in the same transaction so the demo is inspectable. A real network send
inside a database transaction can succeed while the transaction rolls back, or fail after it commits.
Phase 8 introduces the outbox pattern for exactly this reason.

### 21. Forgetting the customer check on notifications

Removing the edge check changes the HTTP contract: an unknown customer would return `200` with an empty
page instead of `404`. The check is deliberate, documented and tested.

### 22. Weakening a guard test to make a shortcut compile

If a boundary test fails, the boundary is broken. Fix the import or change the design; do not delete the
assertion. A modular monolith without enforcement is a monolith with folders.

---

## 19. Advantages

- **Feature ownership is explicit.** A reviewer can answer "who owns order status?" by looking at the
  folder, not by tracing every call site.
- **Contracts are small and named.** Four public surfaces instead of one implicit core; the blast radius of
  a change is visible before it is made.
- **Cross-module atomicity is free.** One session and one transaction make checkout, decline and
  cancellation consistent without sagas, retries or compensation.
- **Operational simplicity is preserved.** One process, one deployment, one database, one log stream, one
  transaction. There is no broker to run and no partial failure to debug.
- **The extraction path is real.** Contracts, snapshot DTOs, prefixed tables and plain IDs mean a module
  can become a service without first redesigning its public surface.
- **Boundaries are tested, not promised.** 22 architecture tests fail the build when an import, a foreign
  key or a commit crosses a line.
- **Refactoring inside a module is safe.** As long as the contract holds, catalog can change its schema,
  split a repository or replace a query without touching ordering.
- **A smaller codebase than Phase 3.** The CLI adapter and the port-per-operation layer are gone; the same
  business behavior takes about 3,159 non-blank application lines instead of 3,650.
- **The transaction story is teachable.** The difference between this phase and Phase 6 is exactly one
  line of code (`scope.commit()`), which makes distributed consistency concrete rather than abstract.
- **Good onboarding vocabulary.** "Module", "contract", "snapshot", "owned table" and "request scope" are
  concepts a new developer can learn in an afternoon.

---

## 20. Disadvantages

- **One deployable means one failure domain.** A memory leak, a bad migration or a CPU spike in catalog
  takes down checkout, notifications and customers together.
- **Scaling is all-or-nothing.** The checkout path and the product listing scale together even if their
  load profiles differ.
- **The database is a shared resource.** One connection pool and one SQLite file (in this lab) mean a long
  report or a lock in one module can slow every module.
- **Boundaries depend on discipline plus tests.** Python does not enforce package privacy. Without the AST
  suite, a single import can collapse a boundary in a way code review may miss.
- **Contracts add indirection.** A simple read now goes through a Protocol, a snapshot and a mapper. The
  cost is lower than Phase 3's port layer, but it is not zero.
- **Shared kernel drift.** It is tempting to put a cross-module helper in `app/shared`. Once the kernel
  knows a workflow, every module depends on it, and the architecture quietly recentralizes.
- **In-process calls hide network semantics.** `catalog.reserve_stock()` is a method call now and an RPC
  later. Latency, partial failure and retries do not exist here, so the code is easier than the distributed
  version will be.
- **Extraction is still work.** A contract and prefixed tables make it cheaper, but the data migration,
  deployment, observability and consistency model remain to be designed.
- **Test suite is integration-heavy.** Most tests need SQLAlchemy and FastAPI, so the feedback loop is
  slower than Phase 3's pure use-case tests.
- **Measured cost.** About 3,159 non-blank application lines and 1,635 test lines, compared with Phase 3's
  3,650 and 2,471. Phase 4 is smaller, not larger, because it removed an adapter and a port layer. That is
  a fair comparison of these two implementations, not a general law.

### The honest trade-off

A modular monolith is the cheapest architecture that can still answer ownership questions. It is not a
free upgrade over a layered monolith: the contracts, the snapshots and the guard tests are real work. The
return on that work arrives when the system grows by feature and the team needs to change one capability
without reading all of them.

---

## 21. When Should We Use This Architecture?

Use a modular monolith when:

- one deployable is still the right operational choice, but the codebase is growing by feature and needs
  clear ownership;
- several teams or sub-teams work in one repository and "who may touch this table?" keeps appearing in
  reviews;
- a future split into services is plausible but not funded; you want the option without paying for
  distribution now;
- transactions across features are genuinely required (checkout, stock and notification in one commit);
- you want module boundaries to be enforceable by tests rather than by convention;
- the domain has real workflows that span capabilities, and a single shared transaction keeps them simple;
- you want a low-risk migration path: extract one module at a time, starting with the one that has the
  fewest inbound dependencies.

A good signal: your architecture diagram has become a single box labelled "application", and nobody can
say which part owns which data. A modular monolith is the cheapest way to draw the internal lines.

Another signal: you have considered microservices mainly for organizational reasons, not scaling. Start
here. Distribution is an operational decision; ownership is a design decision, and you can get ownership
without distribution.

---

## 22. When Should We NOT Use This Architecture?

Avoid it when:

- the application is a small CRUD service with no meaningful module boundaries; the contracts and guard
  tests are overhead;
- one team owns everything, the domain is stable, and a layered monolith is easier to review;
- modules genuinely need independent scaling, independent release cadence or different availability
  targets; a monolith will fight you;
- regulatory or organizational boundaries require physical separation of data and deployment;
- the system must tolerate partial failure of one capability without affecting the others;
- the codebase is already a big ball of mud and nobody will invest in enforcing new boundaries; a
  half-applied modular monolith is more confusing than an honest layered one;
- you need polyglot modules or independent technology choices per capability;
- the team cannot sustain the discipline of contract-only imports. The tests help, but they are only as
  strong as the willingness to keep them green.

Also avoid it as a **pretend** microservices architecture: one process, but every module calls every other
module synchronously in a cycle, shares tables and commits independently. That combination gives you the
complexity of distribution without its benefits.

A modular monolith is a commitment to ownership. If ownership is not a problem you have, it is cost without
return.

---

## 23. Comparison with Previous Implementations

### Where Phase 4 sits

| Dimension | Phase 1 Layered | Phase 2 Clean | Phase 3 Hexagonal | Phase 4 Modular Monolith |
|---|---|---|---|---|
| Organizing principle | Technical layers | Concentric dependency rule | Core plus driving/driven adapters | Business capabilities |
| Public surface | Service classes | Use-case classes | 18 driving ports | One `contract.py` per module |
| Cross-feature access | Any service may use any repository | Any use case may use any repository | Any use case may use any port | Only another module's contract |
| Data ownership | One shared schema | One shared schema | One shared schema | Prefixed tables per module |
| Cross-module references | Foreign keys | Foreign keys | Foreign keys | Plain integer IDs |
| Transaction boundary | Service commits | Unit of work commits | Unit of work commits | Request scope commits once |
| Enforcement | Layering by convention | Import guard | Import guard | Import, graph, FK, commit and session guards |
| Deployables | 1 | 1 | 1 | 1 |
| Transports | HTTP | HTTP | HTTP + CLI | HTTP |
| Test count | 87 | 118 | 161 | 138 |
| Main new lesson | Separation of concerns | Dependency inversion | Ports and substitutability | Feature ownership and enforceable seams |
| Best fit | Simple CRUD with rules | Domain-heavy single product | Multiple transports or providers | Growing product with several capabilities |

All four expose the same 19 operations on 14 paths. That is what makes the rows comparable: the API is a
constant, so the differences are architectural, not functional.

### Measured size, Phase 3 versus Phase 4

| Metric | Phase 3 Hexagonal | Phase 4 Modular Monolith |
|---|---:|---:|
| Application files | 63 | 62 |
| Application lines (total) | 4,565 | 3,891 |
| Application lines (non-blank) | 3,650 | 3,159 |
| Test files | 35 | 24 |
| Test lines (total) | 3,201 | 2,173 |
| Test lines (non-blank) | 2,471 | 1,635 |
| Tests | 161 | 138 |

Phase 4 is about 13% smaller in non-blank application lines and 34% smaller in non-blank test lines. It is
**not** that module boundaries are cheap. It is that Phase 4 dropped the CLI adapter and the
port-per-operation layer, while Phase 3 carried both. A fair statement is: given the same behavior, the
modular monolith needed fewer moving parts than the fully hexagonal version, but more boundary-specific
tests than the layered version.

### What actually improved

1. **Ownership became a first-class question.** "Who owns the order status?" now has a file-system answer.
2. **Cross-module access became narrow.** A module has one public surface; everything else is private by
   convention and enforced by tests.
3. **Atomicity became explicit.** One `get_scope()` commit makes the multi-module checkout transaction
   visible in one place, instead of being implicit in a unit of work.
4. **Extraction stopped being a redesign.** Contracts, snapshots and plain IDs are already the shape a
   service boundary needs.
5. **The schema reflects the organization.** Table prefixes make ownership legible in logs, migrations and
   backups.
6. **The module graph is acyclic by construction.** Ordering coordinates; the other modules do not know it
   exists. That is the dependency direction a future service topology will need.

### What got harder

1. **More boundary decisions up front.** Every new operation needs a decision: which module owns it, what
   the contract looks like, and whether the data it needs crosses a line.
2. **Contract discipline is continuous.** A shortcut import compiles; only the tests and review stop it.
3. **No more "just join".** Cross-module reads go through contracts and snapshots, even when a SQL join
   would be shorter.
4. **Shared transaction is a comfort that will disappear.** The code is simpler than the distributed
   version, which makes the later change bigger, not smaller.
5. **Potentially duplicated data.** Order lines freeze product facts, notifications carry recipient data,
   and carts read catalog on every request. Each is a deliberate trade-off with a consistency cost.
6. **Fewer pure unit tests.** The suite leans on a real session, so it runs slower than Phase 3's use-case
   tests.

### The extraction seams

```mermaid
flowchart LR
    subgraph Today["Today: one process, one transaction"]
        OM["ordering module"]
        CM["customers module"]
        KM["catalog module"]
        NM["notifications module"]
        DB[("one SQLite schema<br/>prefixed tables")]

        OM -->|"Customers contract"| CM
        OM -->|"Catalog contract"| KM
        OM -->|"Notifications contract"| NM
        OM --> DB
        CM --> DB
        KM --> DB
        NM --> DB
    end

    subgraph Later["Later: services, eventual consistency"]
        OS["ordering service"]
        CS["customers service"]
        KS["catalog service"]
        NS["notifications service"]
        ODB[("ordering DB")]
        CDB[("customers DB")]
        KDB[("catalog DB")]
        NDB[("notifications DB")]

        OS -->|"HTTP or queue"| CS
        OS -->|"HTTP"| KS
        OS -->|"event"| NS
        OS --> ODB
        CS --> CDB
        KS --> KDB
        NS --> NDB
    end

    Today -. "contract becomes client + API" .-> Later
```

Three seams make that arrow cheap:

1. **The contract becomes the service API.** `Catalog.reserve_stock(product_id, quantity) -> bool` is
   already an RPC-shaped operation. The implementation changes from a method call to an HTTP client.
2. **The tables are already separate.** Extracting `catalog_products` means creating a database and moving
   one table, not untangling a shared schema.
3. **IDs are already plain integers.** There is no foreign key to drop and no cascade to redesign.

What does **not** survive the move is the shared transaction. In the extracted version, checkout cannot
atomically write an order, reserve stock and record a notification. It needs a saga with compensation or an
outbox with eventual consistency. Phase 4 keeps the simple version on purpose: it shows exactly which line
of code encodes the guarantee.

### Honest conclusion

Phases 1–3 answered "how should code depend on other code?". Phase 4 answers a different question: "which
capability owns which decision and which data?". Both questions matter, and a good architecture answers
both.

The modular monolith is not a stepping stone that exists only to be abandoned. For many systems it is the
right destination: one deployment, real boundaries, atomic workflows and a credible path to services if
the organization ever needs one. The cost is governance, not infrastructure.

The most useful outcome of comparing Phase 3 and Phase 4 is seeing that a boundary is not a folder. It is a
contract, an ownership rule, a transaction decision and a test that fails when any of them is violated.

---

## 24. Advanced Learning Exercises

1. **Break the contract rule.** Add `from app.modules.catalog.service import ProductService` to
   `ordering/service.py` and watch the architecture suite fail. Then route the same call through
   `Catalog`. Record which test reported the file.
2. **Break data ownership.** Add a `ForeignKey("catalog_products.id")` to `ordering_order_items` and run
   the metadata tests. Why does the failure message mention both modules?
3. **Break the transaction.** Add `self.session.commit()` inside `OrderingService.checkout()` and run the
   decline and insufficient-stock tests. Explain exactly which assertion changes and why.
4. **Add a module.** Implement a minimal `reviews` module with `contract.py`, `domain.py`, `models.py`,
   `repository.py` and `service.py`. It should own `reviews_entries`, reference `product_id` and
   `customer_id` as plain integers, and expose `add_review` / `list_reviews`. Then add it to
   `composition.py`, `schema.py` and the architecture test's module list. What broke first?
5. **Extract one module on paper.** Choose `notifications`. List every file, table, configuration value and
   test that would move. Which shared kernel types would need a copy, and which would become a client?
6. **Replace synchronous notification with an event.** Keep the API identical, but return the order before
   the notification is written. What new state does the system need, and what happens if the process dies
   between the two writes?
7. **Make the contract versioned.** Add `version: int` to `ProductSnapshot` and see how many call sites are
   affected. Then decide whether a version belongs in a snapshot or in the API path.
8. **Shrink the shared kernel.** Remove one type from `app/shared` and put a module-specific copy in the
   module that needs it. Which type was easiest to move, and why?
9. **Add a cross-module read without breaking the graph.** The order response should include the customer's
   name. Where does the enrichment live: ordering service, HTTP edge or a new read model? Compare the
   coupling of each option.
10. **Test the module graph.** Add a temporary import cycle between `catalog` and `ordering` and observe
    `test_module_dependency_graph_is_acyclic`. Then remove it and confirm the suite is green.
11. **Add a second database schema.** Move `catalog_products` to a separate SQLite file or a PostgreSQL
    schema and adapt the catalog repository. What breaks: the transaction, the tests or the contract?
12. **Introduce idempotency.** Let checkout accept a client-supplied key and return the same order on a
    retry. Which module owns the key: ordering, customers or the edge? What does the unique constraint
    protect?
13. **Simulate a partial failure.** Make the notifications service raise after the order insert and observe
    the rollback. Then move notifications outside the transaction and describe the new failure mode.
14. **Measure the boundaries.** Use `pytest --durations` and compare Phase 1–4 suites. Which phase has the
    slowest tests, and is that cost buying boundary evidence or integration evidence?
15. **Design the next step.** Sketch the Phase 5 change: which call becomes a message, which part stays
    synchronous, and what the API must return while a notification is pending. Bring the sketch to the
    next phase and compare it with the implementation.

---

## Start Here

← [Phase 3 — Hexagonal Architecture](../03-hexagonal-architecture/README.md) · [Türkçe](README.tr.md)

→ [Phase 5 — Event-Driven Architecture](../05-event-driven/README.md) ·
[Türkçe](../05-event-driven/README.tr.md)
