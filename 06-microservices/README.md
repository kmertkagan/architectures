# Phase 6 — Microservices

An educational **E-Commerce / Order Management API** built with **FastAPI, SQLAlchemy, Pydantic,
SQLite and HTTP**.

This is the sixth implementation in the Software Architecture Learning Lab. Phase 5 kept one process and
one database, and separated only the notification with an event. Phase 6 removes both shared assumptions:

> Five independently runnable services — **customers**, **catalog**, **ordering**, **payments** and
> **notifications** — each with its own FastAPI app, its own Python package, its own SQLite database and
> its own TCP port. An **API gateway** exposes the same nineteen operations as Phases 1–5 and forwards
> every request to the service that owns the data.

That single decision moves the central trade-off of this phase from "one transaction, four modules" to:

```text
Phase 5: one process, one database            Phase 6: five processes, five databases
------------------------------------          --------------------------------------------
BEGIN                                       no shared transaction
  order  +  stock  +  payment  +  notify      reservation  --HTTP-->  catalog
COMMIT                                        charge       --HTTP-->  payments
                                              order commit   (ordering database)
                                              e-mail       --HTTP-->  notifications
all-or-nothing, locally                       every step is local; failures need compensation
```

Checkout is no longer atomic. It is a **distributed workflow** with explicit compensation:

```text
create PENDING order (local)
  -> reserve stock in catalog          (remote, reversible)
  -> charge the card in payments       (remote, reversible by refund)
  -> decline: release stock, keep PAYMENT_FAILED
  -> success: mark CONFIRMED, clear cart, commit locally
  -> after commit: ask notifications for the e-mail (best effort)
```

Everything that can go wrong between those steps is named in this document instead of hidden. The missing
saga, outbox, retries and idempotency store are the subject of Phase 8.

The public API is deliberately identical to Phases 1–5: **19 operations on 14 paths** (18 business
operations plus `/health`). A client written for Phase 1 still works. The architecture behind the API is
what changes.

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

### The six deployables

| Deployable | Package | Port | Owns | Database |
|---|---|---:|---|---|
| Customers service | `customer_service` | 8001 | Customer identity | `customers.db` |
| Catalog service | `catalog_service` | 8002 | Products and stock | `catalog.db` |
| Ordering service | `ordering_service` | 8003 | Carts and orders | `ordering.db` |
| Payments service | `payment_service` | 8004 | Payment records | `payments.db` |
| Notifications service | `notification_service` | 8005 | Sent-message log | `notifications.db` |
| API gateway | `gateway` | 8000 | Routing only | none |

Every service is a complete FastAPI application with its own `main.py`, its own configuration, its own
error handlers, its own database file and its own tests. `python -m uvicorn ordering_service.main:app`
works in the ordering directory with nothing else running except the peers it calls at request time.

### Shared business rules

These rules are deliberately identical to Phases 1–5. Keeping them identical is what makes the comparison
fair.

1. **Money is exact.** Stored as integer cents, exposed as `Decimal`.
2. **Order history is immutable.** Order lines freeze the product name and unit price.
3. **A cart is intent, not a reservation.** Stock is reserved only during checkout.
4. **Overselling is impossible.** Stock reservation is atomic in the catalog service.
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

The rule lives in the **payments service**, not in ordering. That is the visible difference from Phase 5,
where the ordering module owned the simulated provider.

### What is new in this phase

| Addition | Why it exists |
|---|---|
| Five service packages | A boundary is real only when a deployable can be built, started and tested alone. |
| Five SQLite databases | Data ownership replaces shared tables; no service reads another service's file. |
| Internal HTTP endpoints | Stock reservation, payment charging and notification writes are reachable only as service APIs. |
| Ordering as orchestrator | One service owns the workflow; the others never call sideways. |
| Outbound ports (`CustomersPort`, `CatalogPort`, `PaymentsPort`, `NotificationsPort`) | The application code depends on protocols, so tests can run the real workflow with fakes. |
| HTTP adapters | `httpx` clients translate transport errors into two application errors. |
| API gateway | The public contract stays stable while services evolve; routing and edge validation live in one place. |
| Distributed checkout | Local order + remote reservation + remote charge + explicit compensation. |
| After-commit hooks | The e-mail is requested only after the order transaction commits; a failure cannot corrupt the order. |
| Business-key idempotency | Payments charges once per `order_id`; documented as a narrow guard, not a general solution. |
| End-to-end transport test | All six deployables run in one process and talk through the real adapters. |
| Architecture guardrails | Tests fail if a service imports another package, shares a database or grows a payment table. |

### Scope boundaries

Deliberately absent:

- Docker, Compose and Kubernetes; every deployable is a local process,
- service discovery and a configuration server; URLs are static environment variables,
- authentication, authorization and mutual TLS between services,
- retries, timeouts beyond a single request timeout, circuit breakers and bulkheads,
- a saga orchestrator, a saga log and compensation retries (Phase 8),
- a transactional outbox and an idempotency store (Phase 8),
- dead-letter queues, message brokers and asynchronous messaging (Phase 5 covered the broker),
- distributed tracing, correlation IDs, metrics and log aggregation,
- multiple instances, load balancing and health-based routing,
- Alembic migrations (`create_all()` builds each schema),
- Redis, caching and read-model projections.

These belong to later phases. This phase isolates one lesson: **independent deployability is a real
architectural boundary, and it converts the cheap local transaction into a distributed workflow whose
failure modes must be designed, not discovered in production.**

---

## 2. What Problem Does This Architecture / Pattern Solve?

Phase 5 had a property that every monolith enjoys and every microservice system loses: the checkout was
one database transaction in one process.

```python
order = Order.create(...)
orders.add(order)
catalog.reserve(...)       # same database, same transaction
payments.charge(...)       # same database, same transaction
notifications.record(...)  # same database, same transaction
# one COMMIT
```

If anything failed, everything rolled back. No compensating action was needed because no partial state
could survive.

Microservices exist because that convenience has organizational and operational limits.

### Problem 1: one deployment blocks every team

In a modular monolith, four modules share one release. A one-line fix in notifications requires rebuilding
and redeploying the catalog code too. Every team waits for the slowest test suite and the riskiest change.

Independent deployment means each service has its own build artifact, its own release cadence and its own
rollback. In this lab that is visible in the folder layout and in `run_all.py`: six processes, six
directories, six package names.

### Problem 2: one process couples availability and scale

If the notification module leaks memory, the whole API dies. If product search needs ten times the CPU of
cancellation, the whole API needs ten times the hardware.

Split services can fail and scale separately. The lab demonstrates the failure part directly: stopping or
breaking the catalog service produces a `502` on catalog-dependent routes, not a crash of the ordering
process. The same separation makes independent scaling possible, even though this lab does not add load
balancers.

### Problem 3: a shared schema is a hidden contract

In Phase 4 and Phase 5, the modules agreed not to read each other's tables, but the rule was enforced by
tests and discipline inside one codebase. Any developer could still `select(OrderModel)` from the
notification module.

Separate databases make the boundary physical. The ordering service cannot join `catalog_products`,
because that table is in a file it never opens. The only way to read a product is to call the catalog
service. That is a stronger guarantee than a code review.

### Problem 4: the checkout is now a distributed transaction

This is the cost the phase exists to make visible. There is no `BEGIN` that spans five databases. The
workflow must be built from local transactions and remote calls:

```text
ordering:   INSERT order (PENDING)                 local, uncommitted
catalog:    UPDATE stock WHERE stock >= qty        local transaction, committed
payments:   INSERT payment (SUCCESS)               local transaction, committed
ordering:   UPDATE order SET status = CONFIRMED    local transaction, committed
```

Between those lines the network can fail, a process can crash, a duplicate request can arrive, and a
compensation can itself fail. Phase 6 handles the common path explicitly and names the gaps.

### Problem 5: the API surface would fragment

Naive extraction gives the client five base URLs and five error formats. A mobile app would need to know
which service owns which field.

The **API gateway** restores one public contract. It validates input, routes to the owner and forwards the
answer. It is deliberately thin: no database, no business rules, no response merging. That is what keeps
it replaceable.

### Problem 6: testing a distributed flow is expensive

A workflow that spans five processes is hard to test if the only test is "start everything and hope". The
lab solves this at two levels:

- **ports plus fakes** for the ordering business logic, so compensation paths are fast unit-level tests;
- **real adapters plus an in-process transport** for one end-to-end suite, so serialization and error
  envelopes are exercised without sockets.

### The anti-pattern this phase exists to prevent

The most common failure of a microservice migration is the **distributed monolith**:

| Symptom | What it looks like here |
|---|---|
| Shared database | All services connect to one `ecommerce.db` and join across tables. |
| Shared code package | Every service imports a common `models.py` and `service.py`. |
| Lockstep deployment | A schema change requires releasing all five services together. |
| Synchronous chain | Every request fans out to five services, so availability multiplies downward. |
| No compensation | A failure after the charge leaves a paid order that does not exist. |
| Gateway with business logic | The gateway computes totals or writes orders, becoming a second source of truth. |

Phase 6 avoids the first three structurally and mitigates the last three with explicit compensation,
narrow responsibilities and tests. It does **not** solve them completely, and the disadvantages section
says so.

### What microservices buy, concretely

| Benefit | Visible in this codebase |
|---|---|
| Independent deployability | Six directories, six `main.py` files, six ports, no shared package. |
| Independent data ownership | Five separate SQLite files; architecture tests assert the filenames differ. |
| Failure isolation | A dead catalog yields `502` on the affected route; other services keep serving. |
| Local reasoning | The payments service is about 740 lines; it can be understood without the rest. |
| Replaceable internals | The ordering service reaches peers through four protocols, not concrete modules. |
| Stable public contract | The gateway keeps the exact 19-operation surface of Phases 1–5. |

### What microservices cost, concretely

| Cost | Visible in this codebase |
|---|---|
| Network latency | Checkout makes at least 6 remote calls; listing orders makes one payment call per order. |
| Partial failure | Charge can succeed while the local commit fails; the code logs and stops. |
| No atomicity | Declines require explicit stock release; cancellation requires refund plus release. |
| Duplicate data | Order lines copy product names and prices; the payment snapshot is copied into responses. |
| Versioned contracts | A field rename in payments breaks ordering unless both sides change together. |
| Operational surface | Six processes, six logs, six databases, six health endpoints to watch. |
| Harder tests | The repository carries fakes, an in-process stack and boundary guard tests. |
| Harder debugging | A failure has a service name but no correlation ID; logs must be read side by side. |

The rest of this document shows exactly where each of those costs appears.

---

## 3. What Is the Architecture?

### The shape

```text
                        ┌──────────────────────────────┐
   client ──HTTP──────► │   API gateway      :8000     │
                        │   validation + routing only  │
                        └───────┬───────────┬──────────┘
                                │           │
             ┌──────────────────┘           └─────────────────┐
             ▼                                                ▼
   ┌───────────────────┐                            ┌────────────────────┐
   │ customers  :8001  │◄───────┐                   │ notifications :8005│
   │ customers.db      │        │                   │ notifications.db   │
   └───────────────────┘        │                   └────────────────────┘
                                │                             ▲
   ┌───────────────────┐        │                             │
   │ catalog    :8002  │◄───────┤                             │
   │ catalog.db        │        │                             │
   └───────────────────┘        │                             │
                        ┌───────┴────────────┐                │
                        │ ordering   :8003   │────────────────┘
                        │ ordering.db        │  after commit
                        └───────┬────────────┘
                                │
                                ▼
                        ┌───────────────────┐
                        │ payments   :8004  │
                        │ payments.db       │
                        └───────────────────┘
```

These are six independent OS processes. The arrows are HTTP calls over `127.0.0.1`, not function calls.
The diagram is a deployment view; the next section shows the call graph and the data ownership.

### The workflow in one sentence

The gateway authenticates nothing and owns nothing; it validates the public request and forwards it to
the service that owns the data, and the ordering service is the only component that coordinates several
owners during a write.

### The rules

1. **One database per service.** The filename is asserted by a test; a service never opens another's file.
2. **No cross-service imports.** `ordering_service` must not import `catalog_service`; a regex-based
   architecture test enforces it.
3. **Only published endpoints are used.** The ordering service calls `/api/v1/...` for reads and
   `/internal/...` for stock and payment mutations, exactly as an external team would.
4. **The orchestrator is ordering.** Catalog, payments, customers and notifications never call each other.
5. **Local transactions only.** Each request-scoped session commits its own database and nothing else.
6. **Remote failure is explicit.** It becomes a `4xx`, a `502`, or a logged compensation attempt; never a
   silent success.
7. **The gateway is a router.** It validates shape, forwards body and query parameters, and returns the
   upstream status and body unchanged.
8. **The public contract is frozen.** Nineteen operations, no accidental extras.

### What each part knows

| Deployable | Knows | Does not know |
|---|---|---|
| Gateway | Service URLs, request shapes, the 19-operation public contract | Any domain rule, any table, any total |
| Customers | Customer rows, e-mail uniqueness | Carts, products, orders, payments |
| Catalog | Products, prices, stock levels | Who buys, how many carts contain a product |
| Ordering | Carts, order snapshots, the checkout workflow | How a payment is authorized, how stock is stored |
| Payments | One payment per `order_id`, provider reference, refund state | Customer identity, product lines, order totals' origin |
| Notifications | Self-contained e-mail messages | Whether the customer exists |
| Tests | Every boundary above | Nothing; fakes live only in `tests/` |

### Deliberate simplifications

- **Static URLs.** Service addresses come from environment variables, not a registry. A real deployment
  would use DNS plus a platform service or a discovery mechanism.
- **Synchronous HTTP everywhere.** There is no broker in this phase. Phase 5 showed the asynchronous
  alternative; Phase 6 shows the synchronous one. A real system usually mixes them.
- **SQLite per service.** It proves data ownership without asking the reader to run a database server.
  The code uses SQLAlchemy uniformly, so PostgreSQL is a URL change plus migrations.
- **No gateway-level resilience.** No retries, no circuit breaker, no rate limiting, no caching.
- **Best-effort notification.** A failed e-mail call is logged, not retried; the order stays valid.
- **No distributed transaction.** The flow is orchestration with compensation, not two-phase commit.
- **Business-key idempotency only.** Payments deduplicates by `order_id`. That is not a general
  idempotency key and does not protect checkout retries at the HTTP edge.
- **No authorization on internal endpoints.** They are reachable on localhost; a real deployment would
  keep them on a private network with identity-based access.
- **One composed read.** The gateway checks customer existence before listing notifications, because the
  notifications service refuses to know customers. That is the only place it calls two services.

### WHY / WHAT / HOW / WHEN

| Question | Answer for this phase |
|---|---|
| **WHY** microservices? | To make deployment, scaling and data ownership independent, and to learn what that independence costs. |
| **WHAT** is split? | Identity, catalog/stock, carts/orders/checkout, payments, notifications, plus an edge gateway. |
| **HOW** do they communicate? | Synchronous HTTP through typed adapters and a thin gateway; local transactions plus explicit compensation. |
| **WHEN** is it appropriate? | When teams, scaling or release cadence genuinely differ per capability, and the organization can operate distributed systems. |

---

## 4. Architecture Diagram

### Deployment view

```mermaid
flowchart LR
    Client([Client]) -->|HTTP :8000| Gateway[API Gateway<br/>no database]
    Gateway -->|/api/v1/customers| Customers[Customers :8001<br/>customers.db]
    Gateway -->|/api/v1/products| Catalog[Catalog :8002<br/>catalog.db]
    Gateway -->|/api/v1/cart, /orders| Ordering[Ordering :8003<br/>ordering.db]
    Gateway -->|/api/v1/.../notifications| Notifications[Notifications :8005<br/>notifications.db]

    Ordering -->|customer facts| Customers
    Ordering -->|products + reserve/release| Catalog
    Ordering -->|charge/get/refund| Payments[Payments :8004<br/>payments.db]
    Ordering -.->|e-mail after commit| Notifications

    subgraph Databases[One database per service]
        Customers
        Catalog
        Ordering
        Payments
        Notifications
    end
```

The gateway never talks to payments. Payment state reaches the public API only through ordering, which
attaches a payment snapshot to its order responses.

### Checkout call graph

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant G as Gateway :8000
    participant O as Ordering :8003
    participant CU as Customers :8001
    participant CA as Catalog :8002
    participant P as Payments :8004
    participant N as Notifications :8005

    C->>G: POST /api/v1/customers/1/orders
    G->>O: POST /api/v1/customers/1/orders
    O->>CU: GET /api/v1/customers/1
    CU-->>O: customer
    O->>CA: GET /api/v1/products/{id} (per cart line)
    CA-->>O: name, price, stock
    O->>O: INSERT order PENDING
    loop each line
        O->>CA: POST /internal/products/{id}/reserve
        CA-->>O: {reserved: true|false}
    end
    O->>P: POST /internal/payments/charge
    P-->>O: SUCCESS | FAILED
    alt declined
        O->>CA: POST /internal/products/{id}/release (compensation)
        O->>O: UPDATE order PAYMENT_FAILED
        O-->>G: 402 payment_declined
    else confirmed
        O->>O: UPDATE order CONFIRMED, clear cart
        O-->>G: 201 order
        O-)N: POST /internal/notifications/order-placed
    end
    G-->>C: 201 or 402
```

The dashed call is the after-commit hook. It happens after the ordering database commit and is allowed to
fail without changing the response.

### Data ownership and dependency direction

```mermaid
flowchart TD
    subgraph Public edge
        GW[Gateway]
    end

    subgraph Owners
        CU[Customers<br/>customers.db]
        CA[Catalog<br/>catalog.db]
        OR[Ordering<br/>ordering.db]
        PA[Payments<br/>payments.db]
        NO[Notifications<br/>notifications.db]
    end

    GW --> CU
    GW --> CA
    GW --> OR
    GW --> NO

    OR --> CU
    OR --> CA
    OR --> PA
    OR --> NO

    CA -. "never calls" .-> OR
    PA -. "never calls" .-> OR
    CU -. "never calls" .-> OR
    NO -. "never calls" .-> OR

    style OR stroke-width:2px
```

Arrows are allowed calls. Every service owns exactly one database and nobody joins across them.
Ordering has the highest fan-out, which is precisely why it is the most expensive service to operate.

### Public versus internal surface

```mermaid
flowchart LR
    subgraph Public[Public contract: 19 operations]
        C1[Customers CRUD-ish]
        P1[Catalog read/write]
        K1[Cart]
        O1[Orders]
        N1[Notification read]
        H1[Health]
    end

    subgraph Internal[Internal endpoints: called by ordering]
        R1[stock reserve / release]
        R2[payment charge / get / refund]
        R3[notification write]
    end

    G[Gateway] --> Public
    OR[Ordering] --> Internal
    G -. "only composed read" .-> N1
```

The internal endpoints are not part of the gateway's OpenAPI document. They exist because a service
boundary needs a contract for mutations too, not only for reads.

### Failure isolation

```mermaid
flowchart LR
    Client([Client]) --> Gateway
    Gateway --> Customers
    Gateway --> Catalog
    Gateway --> Ordering

    Catalog:::down
    Ordering --> Catalog
    Ordering --> Payments

    classDef down fill:#fee,stroke:#c00,stroke-width:2px,color:#900
    linkStyle 4 stroke:#c00,stroke-width:2px
```

If catalog is down, product routes fail and checkout fails with `502`. Customer reads, order reads and
notification reads keep working. A monolith would have one health status; here failure is partial, which is
both the benefit and the operational burden.

---

## 5. Folder Structure

```text
06-microservices/
├── gateway/
│   └── gateway/
│       ├── main.py                 # gateway app factory, /health
│       ├── config.py               # service URLs, timeout
│       ├── routes.py               # the 19 public operations, forwarding only
│       ├── schemas.py              # edge validation + the shared error envelope
│       ├── handlers.py             # forwarding, validation and transport errors
│       └── upstream.py             # httpx clients, UpstreamResponse, UpstreamUnavailable
│
├── services/
│   ├── customers/
│   │   └── customer_service/
│   │       ├── main.py             # app factory, lifespan, /health
│   │       ├── config.py           # PORT 8001, data/customers.db
│   │       ├── database.py         # engine, session, Base, UTCDateTime
│   │       ├── domain.py           # Email, Customer
│   │       ├── models.py           # customers_accounts
│   │       ├── repository.py       # persistence only
│   │       ├── service.py          # use cases
│   │       ├── schemas.py          # HTTP DTOs
│   │       ├── handlers.py         # error envelope
│   │       ├── router.py           # 3 public operations
│   │       └── schema.py           # create_all / drop_all
│   │
│   ├── catalog/
│   │   └── catalog_service/
│   │       ├── main.py
│   │       ├── config.py           # PORT 8002, data/catalog.db
│   │       ├── domain.py           # Product
│   │       ├── models.py           # catalog_products
│   │       ├── repository.py       # atomic reserve/release
│   │       ├── service.py
│   │       ├── router.py           # 5 public + 2 internal operations
│   │       ├── schemas.py
│   │       └── ...
│   │
│   ├── ordering/
│   │   └── ordering_service/
│   │       ├── main.py             # wires the four HTTP adapters
│   │       ├── config.py           # PORT 8003 + peer URLs
│   │       ├── domain.py           # Cart, Order, status rules
│   │       ├── models.py           # 4 ordering_* tables, no payments table
│   │       ├── repository.py
│   │       ├── service.py          # the distributed checkout
│   │       ├── remotes.py          # the four outbound ports + snapshots
│   │       ├── http_clients.py     # the four adapters
│   │       ├── hooks.py            # AfterCommit collector
│   │       ├── routers/
│   │       │   ├── dependencies.py # session + commit + hooks
│   │       │   ├── cart.py         # 4 operations
│   │       │   └── orders.py       # 5 operations
│   │       ├── schemas.py
│   │       └── ...
│   │
│   ├── payments/
│   │   └── payment_service/
│   │       ├── config.py           # PORT 8004, data/payments.db
│   │       ├── domain.py           # Payment, PaymentStatus
│   │       ├── models.py           # payments_charges, unique order_id
│   │       ├── service.py          # simulated provider + per-order guard
│   │       └── router.py           # 3 internal operations
│   │
│   └── notifications/
│       └── notification_service/
│           ├── config.py           # PORT 8005, data/notifications.db
│           ├── domain.py           # Notification types and status
│           ├── models.py           # notifications_entries
│           ├── service.py          # composes the simulated e-mail
│           └── router.py           # 1 public read + 2 internal writes
│
├── tests/
│   ├── conftest.py                 # FakeClock, in-memory database helper
│   ├── fakes.py                    # the four outbound ports as in-process fakes
│   ├── fakes_gateway.py            # FakeUpstream with recorded calls
│   ├── stack.py                    # all six apps + in-process HTTP transport
│   ├── helpers.py                  # ordering API helpers
│   ├── services/
│   │   ├── test_customers_service.py
│   │   ├── test_catalog_service.py
│   │   ├── test_payments_service.py
│   │   ├── test_notifications_service.py
│   │   ├── test_ordering_service.py
│   │   └── test_ordering_units.py
│   ├── gateway/
│   │   ├── test_gateway.py
│   │   └── test_gateway_routes.py
│   ├── test_end_to_end.py
│   └── test_architecture.py
│
├── run_all.py                      # six uvicorn processes, Ctrl+C stops all
├── requirements.txt
├── pytest.ini                      # pythonpath includes every service package
├── .env.example
├── README.md
└── README.tr.md
```

Three details are intentional:

1. **Each service has its own package name.** If all six used `app`, running two services in one
   interpreter (or in one test process) would import the wrong module. Distinct names make the collision
   impossible and make imports self-documenting.
2. **There is no `shared/` directory.** `database.py`, `errors.py` and `clock.py` are duplicated in each
   service. The duplication is the point: a shared package would recreate the coupling the phase removes.
3. **Tests may know all six packages.** Production code may not. `pytest.ini` lists every service directory
   on `pythonpath` so the test process can import them; the architecture test restricts production imports.

### How a service is laid out

Every service repeats the same internal layers:

```text
main.py        app factory, lifespan, /health
config.py      settings from environment
database.py    engine, Base, UTCDateTime, utc_now
domain.py      entities and invariants, framework-free
models.py      SQLAlchemy tables
repository.py  queries and mapping, no business rules
service.py     use cases, no commit
schemas.py     Pydantic request/response models
handlers.py    error envelope
router.py      FastAPI endpoints, session dependency
schema.py      create_all / drop_all
```

That repetition is not a lack of imagination. A service must be liftable into its own repository without
dragging a framework from a sibling. Phase 2's clean-architecture lesson still applies **inside** each
service; Phase 6 applies the same lesson **between** services.

---

## 6. Technologies Used

| Concern | Choice | Version constraint |
|---|---|---|
| Language | Python | 3.12+ (the lab runs on 3.14) |
| Web framework | FastAPI | `>=0.115,<1.0` |
| ASGI server | Uvicorn | `>=0.30,<1.0` |
| ORM | SQLAlchemy 2.x | `>=2.0.30,<3.0` |
| Validation and DTOs | Pydantic 2.x | `>=2.8,<3.0` |
| Settings | pydantic-settings | `>=2.4,<3.0` |
| E-mail validation | email-validator | `>=2.2,<3.0` |
| Inter-service client | HTTPX | `>=0.27,<1.0` |
| Database | SQLite (one file per service) | standard library |
| Tests | Pytest + FastAPI TestClient | `>=8.3,<9.0` |

### Technologies deliberately not present

| Absent | Consequence in this phase |
|---|---|
| Docker / Compose / Kubernetes | Six local processes; deployment is `run_all.py`, not a manifest. |
| RabbitMQ or Kafka | All coordination is HTTP; Phase 5 already showed the broker path. |
| Service discovery | Fixed URLs in configuration; a real system needs DNS or a registry. |
| Redis | No cache, no distributed lock; Phase 8 introduces caching. |
| Alembic | `create_all()` builds each schema; migrations are out of scope. |
| Load balancer / reverse proxy | Each service has exactly one instance. |
| OpenTelemetry / Prometheus / Jaeger | No tracing, metrics or correlation IDs. |
| API keys or mTLS | Internal endpoints trust the network. |
| A shared Python package | Duplication per service is intentional. |

---

## 7. Why Did We Choose These Technologies?

### Why one FastAPI app per service?

Because the unit of deployment is the architectural statement. A "service" implemented as a router inside
one app is still a monolith with a naming convention. Here each service has its own `create_app()`, its
own lifespan, its own `/health`, its own error handlers and its own process. You can copy
`services/payments/` into an empty repository, run `uvicorn payment_service.main:app`, and it works.

FastAPI also gives each service a self-describing OpenAPI document, which is the closest thing this lab
has to a published contract.

### Why HTTPX and not `requests`?

HTTPX provides one client API with explicit timeouts, a base URL, JSON encoding and, importantly for this
lab, **transport injection**. `tests/stack.py` replaces the network with an in-process transport and runs
the production adapters against real service apps. `requests` would require monkey-patching or a real
socket.

### Why synchronous HTTP instead of a broker?

Phase 5 already demonstrates an event bus. If Phase 6 also used one, the reader would learn the broker
twice and never see the difference between synchronous orchestration and asynchronous choreography.

Synchronous calls make the distributed transaction **visible**: checkout has an order of operations, each
step can fail, and the response cannot be produced until the charge is known. That is the honest shape of
most order flows. Phase 7 and Phase 8 then show where events and outbox publishing fit.

### Why SQLite per service?

The lesson is **ownership**, not database operations. Five SQLite files prove that no service can join
another's tables. A PostgreSQL container per service would add setup cost without changing the lesson.

The code never relies on SQLite-only features in the service layer. The atomic reservation does use a
single conditional `UPDATE ... WHERE stock_quantity >= :quantity`, which is valid on every relational
database and is the correct concurrency primitive in all of them.

### Why a separate gateway package?

The gateway must be deployable and testable on its own, and it must not be able to reach a database. A
separate package with no `database.py` and no SQLAlchemy import (asserted by a test) makes its
responsibility unambiguous: translate HTTP to HTTP.

### Why distinct package names?

`customer_service`, `catalog_service`, `ordering_service`, `payment_service`, `notification_service` and
`gateway` are longer than `app`. They buy two things:

- six apps can run in one Python process during tests without `sys.modules` collisions;
- an import line states which service is being used, which makes a forbidden dependency obvious in review.

### Why does ordering own the orchestration?

Someone must know the order of steps. Alternatives are:

- **choreography** — each service reacts to an event and emits the next one;
- **orchestration** — one service calls the others and decides what happens on failure.

Choreography hides the workflow across services and makes compensation hard to reason about. With a
synchronous flow and no broker, orchestration is the natural choice. It also concentrates the distributed
complexity in one readable file (`ordering_service/service.py`) instead of spreading it over five
consumers.

### Alternatives considered

| Alternative | Why it was not used here |
|---|---|
| gRPC between services | Strong contracts and performance, but adds codegen and a second protocol to learn; HTTP+JSON keeps the boundary visible. |
| A shared `contracts` package | Convenient, but recreates lockstep deployment and is exactly the distributed-monolith smell. |
| Django per service | More batteries, but hides the request/transaction boundary the phase is teaching. |
| One app mounting five routers | That is Phase 4/5, not microservices; nothing would be independently deployable. |
| NGINX / Kong / Envoy as gateway | Production-grade, but opaque; a few-hundred-line FastAPI gateway shows exactly what "routing" means. |
| Two-phase commit | Not supported across these services and operationally expensive; the lab teaches compensation instead. |
| Event-driven checkout | Viable, but it would duplicate Phase 5's lesson and hide the synchronous failure modes. |

---

## 8. Important Concepts

### A service is a deployment and a data boundary

A module is a code boundary. A service is stronger: it has its own process, its own release, its own
database and its own failure domain. In this phase the difference is concrete:

```text
module boundary (Phase 4/5):   imports forbidden, tables prefixed, one database, one transaction
service boundary (Phase 6):    imports forbidden, databases separate, one HTTP contract, no shared transaction
```

### Data ownership is the hard part

Splitting code is easy. Splitting data is what makes the architecture real. Three consequences follow:

1. **No joins.** Order history must copy product names and prices at checkout; it cannot join the catalog
   later.
2. **No foreign keys across services.** `customer_id` and `product_id` in the ordering database are plain
   integers. The database cannot verify them, and it should not pretend to.
3. **No shared transaction.** Consistency between services is achieved by workflow and compensation, not
   by `COMMIT`.

### The distributed transaction

Phase 5's checkout was one transaction. Phase 6's checkout is a **saga-shaped workflow without a saga
log**:

```mermaid
stateDiagram-v2
    [*] --> OrderPending: INSERT local order
    OrderPending --> StockReserved: reserve each line
    OrderPending --> RolledBack: reservation failed
    StockReserved --> Charged: charge succeeded
    StockReserved --> Compensated: charge failed
    Charged --> Confirmed: local commit
    Charged --> OrphanCharge: local commit fails
    Compensated --> OrderFailed: release stock, mark PAYMENT_FAILED
    RolledBack --> [*]
    Confirmed --> [*]
    OrderFailed --> [*]
    OrphanCharge --> [*]
```

`OrphanCharge` is a real state in this lab: the card was charged, but the ordering database rollback
removed the order. There is no reconciliation job. The README names it instead of pretending it cannot
happen.

### Orchestration versus choreography

```mermaid
flowchart LR
    subgraph Orchestration[Phase 6: ordering decides]
        O[Ordering] -->|reserve| CA[Catalog]
        O -->|charge| PA[Payments]
        O -->|e-mail| NO[Notifications]
        O --> CU[Customers]
    end

    subgraph Choreography[Alternative: events decide]
        EV[(order.placed)] --> C1[Catalog consumer]
        EV --> C2[Payment consumer]
        EV --> C3[Notification consumer]
    end
```

Orchestration centralizes the workflow: easy to read, easy to test, one place to add a step. It also
creates a single service whose availability every checkout depends on. Choreography decentralizes it:
services react independently, but no single place shows the whole flow and compensation becomes a
distributed puzzle.

This phase chooses orchestration because the response must tell the customer whether the payment
succeeded **now**.

### Compensation, not rollback

A database rollback undoes writes it owns. A compensation is a new business action that reverses a
previous committed action:

| Forward action | Compensation | Notes |
|---|---|---|
| Reserve stock | Release the same quantity | Must be attempted for every line already reserved. |
| Charge the card | Refund the payment | Only after the payment is known to be successful. |
| Create the order | Mark `PAYMENT_FAILED` | The failed order is kept for audit and support. |
| Commit and e-mail | None | The e-mail is best effort; the order is already valid. |

Compensations are not guaranteed to succeed. The code catches release failures, logs them with the
product ID, and keeps going so one failure does not prevent the remaining releases:

```python
def _release_reserved(self, lines: list[OrderLineInput]) -> None:
    for line in lines:
        try:
            self.remotes.catalog.release(line.product_id, line.quantity)
        except Exception:  # compensation must keep going
            logger.exception(
                "Failed to release stock for product %s; manual repair needed",
                line.product_id,
            )
```

That log message is a promise the lab cannot keep automatically. A production system needs a durable
saga log and a retry worker.

### Idempotency, narrowly

Payments guarantees one charge per `order_id`:

```python
existing = self.repository.get_by_order(order_id)
if existing is not None:
    return self._snapshot(existing)
```

This protects against a duplicate `charge` call for the same order, which is the realistic retry inside
the ordering workflow. It is **not** a general idempotency layer:

- the HTTP request that triggers checkout has no idempotency key;
- a client retry creates a second order and therefore a second charge;
- notification writes are not deduplicated;
- the gateway forwards without deduplication.

Phase 8 adds the general mechanism. Phase 6 documents the narrow one.

### The after-commit hook

The notification is a separate service, so it cannot be part of the ordering transaction. The naive
options are both wrong:

```python
# Wrong: e-mail before commit
charge()
notify()          # the e-mail may describe an order that rolls back
commit()

# Wrong: e-mail inside the request, after commit, but failure fails the request
commit()
notify()          # raising here would turn a successful order into a 500
```

The lab uses a small collector:

```python
class AfterCommit:
    def add(self, action: Callable[[], None]) -> None: ...
    def run(self) -> None:
        for action in actions:
            try:
                action()
            except Exception:
                logger.exception("Post-commit side effect failed")
```

The session dependency commits, then runs the hooks. A failed hook logs and returns; the client still
receives `201`. The gap — commit succeeds, process dies before the hook — is exactly what an outbox
closes in Phase 8.

### Synchronous failure modes

| Failure | What the client sees | What state remains |
|---|---|---|
| Customer missing | `404` | Nothing written. |
| Product missing/inactive at checkout | `409 product_unavailable` | Local order rolled back. |
| Stock lost before reservation | `409 insufficient_stock` | Earlier reservations released; order rolled back. |
| Reservation call fails after some lines | `502` | Earlier reservations released best effort. |
| Charge declined | `402 payment_declined` | `PAYMENT_FAILED` order committed; stock released; cart kept. |
| Charge call fails | `502` | Stock released best effort; order rolled back. |
| Local commit fails after a successful charge | `500` | **Charge remains without an order.** |
| Notification call fails after commit | `201` | Order confirmed; e-mail missing; logged. |
| Refund succeeds, stock release fails on cancel | `502` | **Payment refunded, order not cancelled.** |
| Payment service read fails while listing orders | `502` | Reads fail; stored data unchanged. |

The two bold rows are the honest limits of this implementation. They are not bugs to hide; they are the
reason Phase 8 exists.

### The API gateway pattern

A gateway centralizes cross-cutting edge concerns:

| Responsibility | In this lab |
|---|---|
| One base URL | `http://127.0.0.1:8000` |
| One contract | 19 operations in one OpenAPI document |
| Request validation | Pydantic models at the edge, before any network call |
| Routing | One explicit call per operation, no path magic |
| Error passthrough | Upstream envelope returned unchanged |
| Transport failure | `502 upstream_unavailable` |
| Composed read | Customer existence check before notifications |

What it must **not** do: store data, compute totals, own invariants, or become the place where business
rules accumulate. If the gateway starts writing orders, the boundary has collapsed back into a monolith
with extra network hops.

### Internal endpoints are a contract too

The ordering service needs operations that no public client should call:

| Endpoint | Why internal |
|---|---|
| `POST /internal/products/{id}/reserve` | Public clients must not decrement stock directly; checkout owns that sequence. |
| `POST /internal/products/{id}/release` | Compensation is a system action. |
| `POST /internal/payments/charge` | Card charging belongs to the payment flow, not to a public API. |
| `POST /internal/payments/orders/{id}/refund` | Refunds are triggered by cancellation. |
| `POST /internal/notifications/order-placed` | Messages are composed by ordering, not by clients. |

The lab leaves them unauthenticated because everything runs on localhost. A production deployment would
keep them on a private network and require service identity. The test suite asserts the ordering service
exposes **no** internal route publicly, and the gateway does not advertise them.

### Contract evolution

Each service's OpenAPI document is a contract. Changing `payment.provider_reference` in the payments
service requires a coordinated change in `HttpPayments`, and only then in the public `PaymentRead`. The
lab performs every change in one repository, so this is easy; in separate repositories it is a versioning
problem.

This is the practical meaning of "you can deploy independently, but you cannot change independently".

### Health and startup

Each service creates its schema at startup when no session factory is injected, and `/health` performs a
real `SELECT 1`:

```json
{"status": "ok", "database": "ok", "service": "catalog", "environment": "development"}
```

The gateway's health is intentionally shallow: `{"status": "ok", "service": "gateway"}`. A gateway that
reports unhealthy because one peer is down would remove the working routes too. Real systems distinguish
liveness, readiness and dependency health; this lab keeps the distinction visible but minimal.

### Configuration as deployment

Every URL is an environment variable:

```text
CUSTOMERS_URL=http://127.0.0.1:8001
CATALOG_URL=http://127.0.0.1:8002
PAYMENTS_URL=http://127.0.0.1:8004
NOTIFICATIONS_URL=http://127.0.0.1:8005
```

The ordering code does not know ports. That is what allows the same image to run in a different
environment with different addresses. The gateway has the mirror-image configuration.

### What the architecture tests protect

A microservice repository degrades quietly. Tests in `tests/test_architecture.py` fail when:

- any service imports another service's package;
- a service loses its own `database.py`, `errors.py` or `clock.py`;
- two services point at the same SQLite filename;
- the gateway imports SQLAlchemy;
- a payment table appears in the ordering database;
- the ordering service exposes an internal route on its public app;
- a Dockerfile or Compose file appears.

These are not style checks. Each one corresponds to a way the boundaries erode in real projects.

### WHY / WHAT / HOW / WHEN in this phase

| Question | Answer |
|---|---|
| **WHY** a gateway? | To keep one public contract while six deployables change independently. |
| **WHAT** does it own? | Validation and routing. Nothing else. |
| **HOW** does checkout stay correct? | Local writes plus explicit compensation; failures become status codes, not silent success. |
| **WHEN** is a remote call the right boundary? | When another team or scaling profile owns the data, and the operation can tolerate network failure semantics. |

---

## 9. How Does a Request Travel Through the Application?

### The request pipeline

```mermaid
flowchart TD
    A[Client request] --> B[Gateway: Pydantic validation]
    B -->|invalid| B1[422 error envelope<br/>no network call]
    B --> C{Route owner}
    C -->|customers| D1[Customers service]
    C -->|products| D2[Catalog service]
    C -->|cart / orders| D3[Ordering service]
    C -->|notifications| D4[Customers check]
    D4 --> D5[Notifications service]
    D1 --> E[Service session: local transaction]
    D2 --> E
    D3 --> E
    D5 --> E
    E --> F[Commit local database]
    F --> G[Post-commit hooks<br/>ordering only]
    G --> H[Response body]
    H --> I[Gateway forwards status + JSON]
    I --> J[Client]
```

There are two independent failure boundaries in that picture: the gateway's validation, which prevents a
useless network call, and the owning service's transaction, which decides whether local state changes.

### A read request: `GET /api/v1/customers/1/cart`

1. The gateway validates the path parameter and forwards to the ordering service.
2. Ordering calls the customers service to prove the customer exists. A `404` is returned as-is.
3. Ordering loads or lazily creates the cart row in its own database.
4. For each cart line, ordering calls the catalog service to get name, price and stock.
5. Ordering builds totals in memory. No price is stored in the cart.
6. The response is serialized and forwarded by the gateway unchanged.

Two remote calls (customer + one per line) happen for a read the monolith served with two SQL queries.
That is the latency cost of ownership.

### A write request: adding to the cart

1. Gateway validates `product_id` and `quantity`.
2. Ordering verifies the customer and loads the cart.
3. Ordering asks the catalog service for the product; a missing product is `404`, an inactive product is
   `409 product_unavailable`.
4. Ordering checks `existing + requested <= available` before writing.
5. Ordering updates its cart rows and the session commits.
6. No stock is reserved. A cart is intent (rule 3), and a remote reservation here would need an expiry
   policy the lab does not have.

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant G as Gateway
    participant O as Ordering
    participant CU as Customers
    participant CA as Catalog
    participant P as Payments

    G->>O: POST orders {payment:{card_number, card_holder}}
    O->>CU: GET customer 1
    CU-->>O: name, email
    O->>CA: GET product (each line)
    CA-->>O: name, price, stock, active
    Note over O: validate lines, build Order(PENDING)
    O->>O: INSERT order + items (flush, not committed)
    loop each line
        O->>CA: POST reserve
        alt reserved=false
            CA-->>O: {"reserved": false}
            O->>CA: release previously reserved lines
            O-->>G: 409 insufficient_stock
        else reserved=true
            CA-->>O: {"reserved": true}
        end
    end
    O->>P: POST charge(order_id, total)
    alt FAILED
        P-->>O: status=FAILED, reason=card_declined
        O->>CA: release all reserved lines
        O->>O: order.status = PAYMENT_FAILED
        O-->>G: 402 payment_declined
    else SUCCESS
        P-->>O: status=SUCCESS, reference
        O->>O: order.status = CONFIRMED, cart.clear()
        O-->>G: 201 order + payment snapshot
        Note over O: commit, then run hooks
        O-)N: POST order-placed e-mail
    end
```

The order row exists in the session before any remote mutation. If the request fails, the session rolls
back and the pending order disappears; if it succeeds, the row already has its final status at commit.
This is the "reserve a local identity first" trick: the payment service needs an `order_id` to be
idempotent.

### Why the order is inserted before the charge

The payment service's idempotency key is `order_id`. It must exist before the call, so ordering flushes
the pending row to obtain an ID (still uncommitted). The row is not visible to other services; it is a
local sequence value, not shared state.

### Cancellation

```mermaid
sequenceDiagram
    autonumber
    participant G as Gateway
    participant O as Ordering
    participant P as Payments
    participant CA as Catalog
    participant CU as Customers

    G->>O: POST /api/v1/orders/1/cancel
    O->>O: load order, validate CONFIRMED
    O->>P: GET payment for order 1
    P-->>O: SUCCESS
    O->>O: conditional UPDATE status=CANCELLED
    O->>P: POST refund
    P-->>O: REFUNDED
    loop each order line
        O->>CA: POST release
    end
    O->>CU: GET customer
    CU-->>O: name, email
    O-->>G: 200 CANCELLED + REFUNDED
    Note over O: commit, then run hook
    O-)N: POST order-cancelled e-mail
```

Cancellation is the most exposed flow in the phase: it performs two irreversible remote writes and then a
local commit. If the release fails after the refund, the request returns `502` and the order stays
`CONFIRMED` locally while the customer has been refunded. The README names that state instead of hiding
it.

### Listing orders

```text
GET /api/v1/customers/1/orders
  -> customers.get(1)                     existence check
  -> SELECT orders WHERE customer_id=1    local
  -> for each order: payments.get(order)  one remote read per order
```

Phase 5 served this with one local `selectinload`. Phase 6 pays an N+1 remote cost because payment state
lives in another service. A cache or a local projection would remove it (Phase 7/8 material); the lab
keeps the naive version so the cost is measurable.

### The notifications read

The notifications service has no customer table. If it returned an empty page for an unknown customer,
the public contract would silently change. The gateway therefore performs the existence check first:

```python
customer = upstream.request("customers", "GET", f"/api/v1/customers/{customer_id}")
if customer.status_code != 200:
    return _forward(customer)
return _forward(upstream.request("notifications", "GET", ...))
```

This is the only composed read in the system, and it is explicit. Putting the check in the notifications
service would give it a customer dependency; putting it in the client would move a contract rule out of
the API.

### The lifecycle of one checkout at a glance

| Stage | Owner | Durable state | Can fail with |
|---|---|---|---|
| Validate body | Gateway | none | `422` |
| Read customer | Customers | none | `404`, `502` |
| Read products | Catalog | none | `404`, `409`, `502` |
| Insert pending order | Ordering | uncommitted row | `409` on constraint |
| Reserve stock | Catalog | committed stock decrement | `409`, `502` |
| Charge | Payments | committed payment row | `402` outcome, `502` transport |
| Commit order | Ordering | committed order | `500` (orphan charge risk) |
| Send e-mail | Notifications | committed message | logged only |

---

## 10. Step-by-Step Workflow

### Application startup

There is no orchestrator and no registry. Starting a service is starting a Python process:

```python
# services/catalog/catalog_service/main.py
engine = build_engine(settings.database_url)      # data/catalog.db
session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

@asynccontextmanager
async def lifespan(_: FastAPI):
    create_schema(engine)                         # create_all on first run
    yield
    engine.dispose()
```

`run_all.py` starts six uvicorn processes with the correct working directory, waits for nothing, and
terminates every child on Ctrl+C. Ordering and the gateway start last only for convenience; neither
performs a startup connectivity check.

A deliberate gap: there is no readiness handshake. If ordering starts before catalog, the first request
that touches catalog returns `502`, then succeeds on retry. Production systems need dependency-aware
readiness; the lab keeps startup independent to show why.

### Happy-path checkout

Precondition: a customer, a product with stock, and one or more cart lines.

1. `POST /api/v1/customers/1/orders` with a card payload reaches the gateway.
2. The gateway validates `card_number` (13–19 digits, spaces and dashes normalized) and `card_holder`.
3. The gateway forwards the body to ordering: `POST /api/v1/customers/1/orders`.
4. Ordering asks customers for the buyer. Missing buyer → `404`, no local write.
5. Ordering loads the cart. Missing or empty → `409 empty_cart`.
6. For each cart line ordering reads the product. Missing or inactive → `409 product_unavailable`;
   quantity above current stock → `409 insufficient_stock` (this is a pre-check, not the guarantee).
7. Ordering builds immutable line snapshots and `Order(PENDING)`, inserts it and flushes to get an ID.
8. For each line ordering calls `POST /internal/products/{id}/reserve`. The catalog executes a conditional
   update; `reserved=false` means the race was lost.
9. On the first failed reservation ordering releases every previously reserved line and raises `409`. The
   session rolls back, so no order survives.
10. Ordering calls `POST /internal/payments/charge` with the order ID, total, card and `ORDER-{id}`.
11. Payments returns `SUCCESS` with a provider reference (or a stored outcome for a retried order ID).
12. Ordering marks the order `CONFIRMED`, clears the cart, saves both and returns the snapshot.
13. The request-scoped session commits. The order, cleared cart and every local row become durable.
14. The after-commit hook calls `POST /internal/notifications/order-placed` with a **self-contained**
    payload: order ID, customer ID, customer name, recipient, amount.
15. Notifications composes the message, stores it, and returns `201`. If this fails, the hook logs and the
    client still receives `201`.
16. The gateway forwards the `201` body.

```mermaid
flowchart TD
    A[Gateway validates] --> B[Customers: read buyer]
    B --> C[Catalog: read each line]
    C --> D[Ordering: INSERT PENDING]
    D --> E[Catalog: reserve each line]
    E -->|all reserved| F[Payments: charge]
    E -->|one fails| E1[Release earlier lines<br/>409, rollback]
    F -->|SUCCESS| G[Mark CONFIRMED<br/>clear cart<br/>commit]
    F -->|FAILED| F1[Release all lines<br/>mark PAYMENT_FAILED<br/>402]
    G --> H[Notify after commit]
    H --> I[201 to client]
```

The response body is built from ordering's snapshot plus the payment view returned by the charge. The
ordering database never stores a payment row.

### Declined payment

1. Steps 1–9 succeed: the order is pending and all stock is reserved.
2. Payments stores a `FAILED` row with `failure_reason=card_declined` and returns `200` with that status.
   A decline is a business outcome, not an HTTP error at the payment boundary.
3. Ordering releases every reservation and marks the order `PAYMENT_FAILED`.
4. Ordering returns `CheckoutResult(declined=True)`.
5. The router returns `402` with `{"error": {"code": "payment_declined", ...}}`.
6. The session commits the failed order. The cart is untouched so the shopper can retry.
7. No after-commit hook is registered, so no e-mail is sent.

The failed order is intentionally kept. It is the audit trail of an attempt and the target of a later
retry or support action. Deleting it would hide the payment record that points at it.

### Stock race

Two shoppers check out the last unit concurrently:

```text
Request A                              Request B
---------                              ---------
pre-check: stock = 1, need 1           pre-check: stock = 1, need 1
reserve: UPDATE ... WHERE stock >= 1   reserve: UPDATE ... WHERE stock >= 1
  rowcount = 1 -> reserved=true          rowcount = 0 -> reserved=false
charge -> SUCCESS                      409 insufficient_stock
commit CONFIRMED                       rollback; no order
```

The pre-check in step 6 is a friendly fast failure, not the correctness guarantee. The guarantee is a
single atomic statement in the catalog repository:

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
return self.session.execute(statement).rowcount == 1
```

No read-then-write window exists. That is the same lesson Phase 4 taught inside one database, now enforced
inside the catalog service and trusted by ordering.

### Insufficient stock before the charge

If the pre-check already fails, ordering raises `409` before any reservation. If it passes but the race is
lost, ordering compensates the reservations it already made. Both paths leave stock unchanged and create
no order. The API tests cover both.

### Cancellation

1. Gateway forwards `POST /api/v1/orders/{id}/cancel`.
2. Ordering loads the order; missing → `404`.
3. The domain validates `CONFIRMED`; `PENDING`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED` and a second
   `CANCELLED` all raise `409` with `reason=invalid_transition` or `already_cancelled`.
4. Ordering reads the payment. A missing payment is `None`, not an error.
5. Ordering performs a conditional update `WHERE status = CONFIRMED`; a lost race is `409
   concurrent_update`.
6. If the payment is `SUCCESS`, ordering calls the refund endpoint. Refund is idempotent for an already
   refunded payment and rejects a failed one with `409`.
7. For each order line ordering releases stock.
8. Ordering reads the customer for the e-mail payload, returns the cancelled snapshot.
9. Commit, then the hook writes the cancellation message.

The returned order carries `payment.status = "REFUNDED"` because the snapshot was refreshed after the
refund call. That is a read-through composition, not stored state.

### Transport failure

| Where | Exception | Mapping |
|---|---|---|
| Gateway cannot reach a service | `UpstreamUnavailable` | `502 upstream_unavailable` |
| Ordering cannot reach a peer | `RemoteUnavailableError` | `502 upstream_unavailable` |
| A peer answers `404` | `NotFoundError` | `404 not_found` |
| A peer answers another `4xx/5xx` | `RemoteUnavailableError` (message copied) | `502` |

If the charge transport fails, ordering releases the reservations and re-raises. The local transaction
rolls back, so the shopper sees `502` and no order. If the release itself fails, the log records a manual
repair need.

If the gateway cannot reach ordering, it never learns whether the charge happened. It returns `502` and
the client must treat the outcome as unknown. There is no idempotency key, so an automatic client retry
can double-charge. This is the strongest argument for Phase 8 in the whole lab.

### Notification failure

`AfterCommit.run()` swallows exceptions by design. A notifications outage therefore produces:

```text
HTTP 201, order CONFIRMED, stock reserved, payment SUCCESS, no message row
```

The order is valid; the customer simply never receives the simulated e-mail. A production system would
either publish a durable event or queue the message in an outbox and retry. The lab logs
`Post-commit side effect failed` with a stack trace and moves on.

### Fulfilment status

`PATCH /api/v1/orders/{id}/status` is local to ordering:

1. Load the order; missing → `404`.
2. The domain permits only `CONFIRMED → SHIPPED` and `SHIPPED → DELIVERED`.
3. Ordering performs a conditional update using the status it read.
4. A lost race is `409 concurrent_update`.
5. The response includes the current payment snapshot, so it needs one remote read.

No stock or payment side effect exists here, which is why cancellation is a separate operation.

### Failure scenarios the tests cover

| Scenario | Expected result |
|---|---|
| Empty cart | `409 empty_cart`; no charge attempt |
| Missing customer at checkout | `404`; no order |
| Missing product in cart | `404` on add; `409 product_unavailable` at checkout |
| Inactive product in cart | `409 product_unavailable` |
| Quantity above stock at add | `409 insufficient_stock` |
| Stock lost before reservation | `409`; stock unchanged; no order |
| One reservation fails after another | earlier reservation released; stock unchanged |
| Declined card | `402`; `PAYMENT_FAILED`; stock restored; cart kept; no e-mail |
| Charge transport failure | `502`; stock released; no order; cart kept |
| Notification failure after commit | `201`; order confirmed; no message |
| Cancel confirmed order | refund + stock restore + cancellation message |
| Cancel twice | `409 already_cancelled` |
| Cancel failed payment | `409 invalid_transition` |
| Invalid fulfilment transition | `409 invalid_transition` |
| Dead catalog at checkout | `502`; no order |
| Dead catalog on product read | `502` at the gateway |
| Missing customer notifications | `404` via the gateway, not an empty page |

---

## 11. Explanation of Important Code Files

### `gateway/gateway/routes.py`

The entire public contract in one file. Every route does the same three things: validate with a Pydantic
model, call `upstream.request(service, method, path, ...)`, and return `forward(response)`.

```python
@router.post("/api/v1/customers/{customer_id}/orders", response_model=JSON, ...)
def create_order(customer_id: int, payload: OrderCreate, upstream=Depends(get_upstream)):
    return _forward(
        upstream.request(
            "ordering",
            "POST",
            f"/api/v1/customers/{customer_id}/orders",
            json=body(payload),
        )
    )
```

`body(payload)` uses `model_dump(exclude_unset=True)` so PATCH requests forward only the fields the
client actually sent. This matters: the services distinguish "absent" from "explicit null".

The one composed route is notifications. It checks the customer first, because the notifications service
refuses to know customers.

### `gateway/gateway/upstream.py`

`GatewayClient` holds one `httpx.Client` per service, keyed by name. `request()` returns a dataclass with
the upstream status and parsed body; a connection failure raises `UpstreamUnavailable`.

```python
try:
    response = self._clients[service].request(method, path, json=json, params=params)
except httpx.HTTPError as exc:
    raise UpstreamUnavailable(service) from exc

try:
    body = response.json()
except ValueError:
    body = None
return UpstreamResponse(status_code=response.status_code, body=body)
```

The `transport_factory` parameter is the test seam: production passes nothing, the end-to-end stack passes
an in-process transport.

### `gateway/gateway/handlers.py`

`forward()` returns the upstream body with the upstream status. A non-JSON body is a `502`, because a
gateway has nothing useful to forward. Only transport failures and request validation produce
gateway-authored errors.

### `services/ordering/ordering_service/service.py`

The heart of the phase, about 500 lines. Read it in this order:

1. `checkout()` — the distributed workflow, reservations, charge, compensation.
2. `cancel_order()` — conditional transition, refund, release, e-mail.
3. `get_cart()` / `add_cart_item()` — remote enrichment and pre-checks.
4. `list_orders()` — the N+1 payment read.
5. `_release_reserved()` — best-effort compensation.

Two comments in the file are load-bearing:

```python
# Remote reservations are not part of the local transaction.
# Every reservation made before a failure must be compensated explicitly.
```

and

```python
except Exception:
    # The charge did not happen (or its outcome is unknown). Release
    # stock and let the request transaction roll back the pending order.
    self._release_reserved(reserved)
    raise
```

The second comment is honest about ambiguity: a transport error does not prove the charge did not happen.
The lab chooses to release stock and roll back; a payment service with a business key would return the
stored outcome on retry.

### `services/ordering/ordering_service/remotes.py`

The four protocols and their snapshots:

```python
@runtime_checkable
class CatalogPort(Protocol):
    def get_product(self, product_id: int) -> ProductView: ...
    def reserve(self, product_id: int, quantity: int) -> bool: ...
    def release(self, product_id: int, quantity: int) -> None: ...
```

`Remotes` bundles them so `create_app(remotes=...)` can inject a fake bundle. The application never
imports `httpx`.

### `services/ordering/ordering_service/http_clients.py`

Four small adapters. `_HttpPort._request` is the single place where transport becomes application error:

```python
if response.status_code == 404 and not_found is not None:
    raise NotFoundError.for_resource(*not_found)
if response.status_code >= 400:
    raise RemoteUnavailableError(self.service_name, self._upstream_message(response))
if response.status_code == 204:
    return None
return response.json()
```

Money arrives as a decimal string (`"129.90"`) and is converted once, with `Decimal`, never `float`:

```python
def _to_cents(amount: str | int | float | Decimal) -> int:
    return int((Decimal(str(amount)) * Decimal("100")).to_integral_value())
```

### `services/ordering/ordering_service/hooks.py`

Twenty lines that encode "side effects run after the commit, and their failure is not the request's
failure". It is a staging list, not an outbox: a crash after commit loses the action permanently.

### `services/ordering/ordering_service/routers/dependencies.py`

The transaction boundary:

```python
session = request.app.state.session_factory()
try:
    yield session
    session.commit()
    hooks.run()
except Exception:
    session.rollback()
    raise
finally:
    session.close()
```

The order of `commit()` then `hooks.run()` is the whole after-commit design. Services never call
`commit()` themselves, which keeps the boundary in one place per service exactly as in Phases 2–5.

### `services/catalog/catalog_service/repository.py`

`reserve_stock()` is the correctness core of inventory:

```python
result = self.session.execute(
    update(ProductModel)
    .where(
        ProductModel.id == product_id,
        ProductModel.is_active.is_(True),
        ProductModel.stock_quantity >= quantity,
    )
    .values(stock_quantity=ProductModel.stock_quantity - quantity)
)
if result.rowcount == 1:
    return True
if self.session.get(ProductModel, product_id) is None:
    raise NotFoundError.for_resource("product", product_id)
return False
```

`release_stock()` is an unconditional increment, guarded by a `NotFoundError` for a missing product. It is
not capped at the original stock because there is no reservation ledger to reconcile against.

### `services/payments/payment_service/service.py`

The simulated provider and the narrow idempotency guard. A decline is stored, not raised. A refund is
idempotent for an already refunded payment and a `409` for a failed one. Card digits are reduced to the
last four for logging; the full number is never stored.

### `services/notifications/notification_service/service.py`

Composes the message from a **self-contained payload**. It does not look up the customer, the order or the
amount. That is why the public read needs the gateway's existence check.

The message footer is part of the phase's identity:

```text
This is a simulated email from the microservices lab.
```

### `tests/stack.py`

Builds all five services and the gateway with separate in-memory databases, then replaces the network with
`ServiceTransport`, a synchronous `httpx.BaseTransport` that calls a `TestClient` and returns a real
`httpx.Response`. Production adapters and production serialization run unchanged.

Its `fail` flag simulates a dead peer. That is how the end-to-end suite proves a `502` without stopping a
process.

### `tests/test_end_to_end.py`

Eight tests that start at the gateway and end in the owning database: full purchase, decline
compensation, cancellation refund, stock race, notification 404, missing-resource envelopes, dead peer,
and health. These are the tests that would catch a payload drift between two services.

### `tests/test_architecture.py`

The guardrails listed earlier. When a shortcut compiles, these tests are the reviewer that notices.

### Where to look first

1. `gateway/gateway/routes.py` — the frozen public contract.
2. `services/ordering/ordering_service/service.py` — the distributed workflow.
3. `services/ordering/ordering_service/remotes.py` — the four boundaries.
4. `services/catalog/catalog_service/repository.py` — atomic stock.
5. `tests/stack.py` and `tests/test_end_to_end.py` — how six processes are proven together.

---

## 12. Database Design

### Five databases, one owner each

```mermaid
erDiagram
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
        string description
        int price_cents
        int stock_quantity
        bool is_active
        datetime created_at
        datetime updated_at
    }

    ORDERING_CARTS {
        int id PK
        int customer_id UK
        datetime created_at
        datetime updated_at
    }
    ORDERING_CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id
        int quantity
    }
    ORDERING_ORDERS {
        int id PK
        int customer_id
        string status
        int total_cents
        datetime cancelled_at
        datetime created_at
        datetime updated_at
    }
    ORDERING_ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id
        string product_name
        int unit_price_cents
        int quantity
        int line_total_cents
    }

    PAYMENTS_CHARGES {
        int id PK
        int order_id UK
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
        int customer_id
        int order_id
        string type
        string channel
        string recipient
        string subject
        string body
        string status
        datetime created_at
    }
```

The diagram is one picture for readability. In reality these tables live in five separate files and no
foreign key crosses a file boundary.

### Tables and owners

| Database | Table | Owner | Purpose |
|---|---|---|---|
| `customers.db` | `customers_accounts` | Customers | Identity and contact data. |
| `catalog.db` | `catalog_products` | Catalog | Product facts, price in cents, stock, active flag. |
| `ordering.db` | `ordering_carts` | Ordering | One cart per customer. |
| `ordering.db` | `ordering_cart_items` | Ordering | Product ID and quantity only. |
| `ordering.db` | `ordering_orders` | Ordering | Status, total, cancellation time. |
| `ordering.db` | `ordering_order_items` | Ordering | Frozen name, unit price, quantity, line total. |
| `payments.db` | `payments_charges` | Payments | One charge per order, provider reference, refund state. |
| `notifications.db` | `notifications_entries` | Notifications | Rendered simulated e-mail. |

### Why the ordering database has no payment table

In Phase 5, ordering owned `ordering_payments`. In Phase 6 that table moved to `payments_charges` in
another database. The architecture test asserts the move is complete:

```python
tables = set(models.Base.metadata.tables)
assert tables == {
    "ordering_carts", "ordering_cart_items",
    "ordering_orders", "ordering_order_items",
}
assert not any("payment" in table for table in tables)
```

Keeping a shadow payment table would create two sources of truth and the classic distributed-monolith
failure mode. Ordering stores no payment state; it asks and attaches a snapshot.

### Why `order_id` is unique in the payments table

It is the idempotency guard. A duplicate charge request for the same order returns the stored row instead
of inserting another. The uniqueness is enforced in the database **and** checked in the service, because
the database constraint is the final arbiter under concurrency.

### Why stock is an integer column, not a reservation ledger

The lab reserves by decrementing stock atomically and compensates by incrementing. A real inventory
service usually keeps a reservation table with expiry, owner and status, so it can reconcile leaked
reservations. Without that ledger, a crash between reserve and charge leaves stock decremented with no
owner. The lab names this gap; the outbox and saga phases do not fix inventory either, but a production
system would add expiry.

### Why order lines copy the product name and price

Because there is no join. The catalog can rename a product or change its price at any time; the order must
still show what the customer bought and what they paid. This is not denormalization for speed; it is
denormalization forced by ownership.

### Why carts store only product ID and quantity

The cart is intent. Prices and names are read from the catalog at display time, so a price change is
visible before checkout. The order freezes them at checkout. This mirrors Phases 1–5 and is a business
rule, not a microservice rule.

### Cross-database references

| Reference | Stored as | Enforced by |
|---|---|---|
| `ordering_carts.customer_id` | integer | Nothing; the customer check happens in the service. |
| `ordering_cart_items.product_id` | integer | Nothing; catalog reads and pre-checks. |
| `ordering_orders.customer_id` | integer | Nothing; copied into the order snapshot. |
| `ordering_order_items.product_id` | integer | Nothing; the name and price are already frozen. |
| `payments_charges.order_id` | integer, unique | Nothing; ordering supplies the ID. |
| `notifications_entries.customer_id` | integer | Nothing; the gateway checks on read. |

Every one of these is a deliberate trade: the database cannot enforce the reference, so a service-level
check or a workflow must. Some checks are missing (notifications), and that absence is visible in the
gateway test.

### Status values

| Table | Column | Values |
|---|---|---|
| `ordering_orders` | `status` | `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED` |
| `payments_charges` | `status` | `SUCCESS`, `FAILED`, `REFUNDED` |
| `notifications_entries` | `type` | `ORDER_CREATED`, `ORDER_CANCELLED` |
| `notifications_entries` | `status` | `SENT` |
| `notifications_entries` | `channel` | `email` |

`PENDING` is short-lived in normal operation: it exists between the local insert and the confirmation or
failure. It would be long-lived only if the process crashed mid-checkout, and nothing reconciles it yet.

### Money

Prices and totals are integer cents everywhere. The HTTP layer exposes decimals (`129.90`), the adapters
convert with `Decimal`, and no `float` touches money. `Money` is a frozen dataclass that refuses negative
or non-integer cents.

### No migrations

Each service calls `Base.metadata.create_all()`. This is acceptable only because the databases are
disposable. Five independent schemas make migrations harder, not easier: a breaking change must be
coordinated across services, and each service needs its own Alembic history. That is a real cost of the
architecture and a legitimate Phase 8 or production concern.

---

## 13. API Endpoints and Example Requests

### Public surface (gateway, port 8000)

| # | Method | Path | Owner |
|---:|---|---|---|
| 1 | POST | `/api/v1/customers` | Customers |
| 2 | GET | `/api/v1/customers/{customer_id}` | Customers |
| 3 | PATCH | `/api/v1/customers/{customer_id}` | Customers |
| 4 | POST | `/api/v1/products` | Catalog |
| 5 | GET | `/api/v1/products` | Catalog |
| 6 | GET | `/api/v1/products/{product_id}` | Catalog |
| 7 | PATCH | `/api/v1/products/{product_id}` | Catalog |
| 8 | PATCH | `/api/v1/products/{product_id}/stock` | Catalog |
| 9 | GET | `/api/v1/customers/{customer_id}/cart` | Ordering |
| 10 | POST | `/api/v1/customers/{customer_id}/cart/items` | Ordering |
| 11 | PATCH | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Ordering |
| 12 | DELETE | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Ordering |
| 13 | POST | `/api/v1/customers/{customer_id}/orders` | Ordering |
| 14 | GET | `/api/v1/customers/{customer_id}/orders` | Ordering |
| 15 | GET | `/api/v1/orders/{order_id}` | Ordering |
| 16 | POST | `/api/v1/orders/{order_id}/cancel` | Ordering |
| 17 | PATCH | `/api/v1/orders/{order_id}/status` | Ordering |
| 18 | GET | `/api/v1/customers/{customer_id}/notifications` | Notifications (+ customer check) |
| 19 | GET | `/health` | Gateway |

That is 18 business operations plus health, exactly as in Phases 1–5. `OPENAPI` on the gateway is the
single public contract.

### Internal surface (not advertised by the gateway)

| Method | Path | Service | Called by |
|---|---|---|---|
| POST | `/internal/products/{product_id}/reserve` | Catalog | Ordering checkout |
| POST | `/internal/products/{product_id}/release` | Catalog | Ordering decline, failure, cancellation |
| POST | `/internal/payments/charge` | Payments | Ordering checkout |
| GET | `/internal/payments/orders/{order_id}` | Payments | Ordering reads |
| POST | `/internal/payments/orders/{order_id}/refund` | Payments | Ordering cancellation |
| POST | `/internal/notifications/order-placed` | Notifications | Ordering after commit |
| POST | `/internal/notifications/order-cancelled` | Notifications | Ordering after commit |

These are unauthenticated on localhost. They are not in the gateway's OpenAPI document and are not
reachable through the gateway.

### Example flow (bash / curl)

```bash
BASE=http://127.0.0.1:8000

# 1. Create a customer
curl -s -X POST $BASE/api/v1/customers \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada Lovelace","email":"ada@example.com","phone":"+90 555 000 0000"}'

# 2. Create a product
curl -s -X POST $BASE/api/v1/products \
  -H 'Content-Type: application/json' \
  -d '{"name":"Mechanical Keyboard","description":"Clicky","price":"129.90","stock_quantity":10}'

# 3. Read the (lazily created) cart
curl -s $BASE/api/v1/customers/1/cart

# 4. Add two units
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H 'Content-Type: application/json' \
  -d '{"product_id":1,"quantity":2}'

# 5. Check out (approved card)
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Read the simulated e-mail
curl -s $BASE/api/v1/customers/1/notifications

# 7. Cancel and observe the refund
curl -s -X POST $BASE/api/v1/orders/1/cancel

# 8. Try a declined card
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'
```

### Filter parameters

| Endpoint | Parameters |
|---|---|
| `GET /api/v1/products` | `limit` (1–100, default 20), `offset` (≥0), `search` (1–100 chars), `is_active` |
| `GET /api/v1/customers/{id}/orders` | `limit`, `offset`, `status` |
| `GET /api/v1/customers/{id}/notifications` | `limit`, `offset` |

The gateway forwards only the parameters the client actually supplied. Sending `search=null` upstream would
be a different request from omitting it.

### One missing endpoint is deliberate

There is no `GET /api/v1/payments/{order_id}` on the public surface. Phase 5 did not have one either, and
adding it would exceed the frozen contract. Payment state is visible through the order response and through
the payments service's internal API.

### The gateway's OpenAPI document

`GET http://127.0.0.1:8000/openapi.json` lists exactly 19 operations. The docstrings and response models
are intentionally shallow (`dict`) because the owning service is the source of truth. The gateway
documents *routing and status codes*, not every field of every domain object.

---

## 14. Example Responses

### `201 Created` — customer

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": "+90 555 000 0000",
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00"
}
```

### `201 Created` — product

```json
{
  "id": 1,
  "name": "Mechanical Keyboard",
  "description": "Clicky",
  "price": "129.90",
  "stock_quantity": 10,
  "is_active": true,
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00"
}
```

### `200 OK` — empty cart

```json
{
  "id": 1,
  "customer_id": 1,
  "items": [],
  "total": "0.00",
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00"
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
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00"
}
```

### `201 Created` — confirmed order

The payment object was composed from the payments service and is not stored in the order database.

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
    "provider_reference": "SIM-6FB4EDC751AA",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-15T12:00:00+00:00"
  },
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00",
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
    "provider_reference": "SIM-6FB4EDC751AA",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-15T12:00:00+00:00"
  },
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:05:00+00:00",
  "cancelled_at": "2026-01-15T12:05:00+00:00"
}
```

### `402 Payment Required` — declined payment

The order was committed as `PAYMENT_FAILED`; its ID is the handle for support.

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
    "message": "Not enough stock for 'Mechanical Keyboard' anymore",
    "details": {
      "reason": "insufficient_stock",
      "product_id": 1,
      "requested": 2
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

### `404 Not Found` — missing customer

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

### `200 OK` — simulated notifications

```json
{
  "items": [
    {
      "id": 2,
      "order_id": 1,
      "customer_id": 1,
      "type": "ORDER_CANCELLED",
      "channel": "email",
      "recipient": "ada@example.com",
      "subject": "Your order #1 has been cancelled",
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the microservices lab.",
      "status": "SENT",
      "created_at": "2026-01-15T12:05:00+00:00"
    },
    {
      "id": 1,
      "order_id": 1,
      "customer_id": 1,
      "type": "ORDER_CREATED",
      "channel": "email",
      "recipient": "ada@example.com",
      "subject": "Your order #1 is confirmed",
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been confirmed.\nTotal charged: 259.80\n\nThis is a simulated email from the microservices lab.",
      "status": "SENT",
      "created_at": "2026-01-15T12:00:00+00:00"
    }
  ],
  "total": 2,
  "limit": 20,
  "offset": 0
}
```

Notifications are returned newest first. The cancellation message appears before the confirmation because
it was written later.

### `502 Bad Gateway` — a peer is unreachable

```json
{
  "error": {
    "code": "upstream_unavailable",
    "message": "The catalog service could not be reached",
    "details": {
      "service": "catalog"
    }
  }
}
```

The message and details differ by layer. Ordering reports
`"The catalog service is unavailable: connection failed"`; the gateway wraps a connection failure to
ordering as `"The ordering service could not be reached"`. Both use the same envelope and the same code.

### `200 OK` — health

Catalog, customers, ordering, payments and notifications:

```json
{
  "status": "ok",
  "database": "ok",
  "service": "catalog",
  "environment": "development"
}
```

Gateway:

```json
{"status": "ok", "service": "gateway"}
```

### `422 Unprocessable Entity` — validation at the edge

This response never reaches a service; the gateway rejects it first.

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {
      "errors": [
        {
          "loc": ["body", "email"],
          "msg": "value is not a valid email address",
          "type": "value_error"
        }
      ]
    }
  }
}
```

---

## 15. Error Handling

### One envelope, five services, one gateway

Every service defines the same error classes and the same handlers, copied per package. A client cannot
tell which service authored an error, because it never sees a service-specific shape:

```json
{
  "error": {
    "code": "conflict",
    "message": "Not enough stock for 'Mechanical Keyboard' anymore",
    "details": {
      "reason": "insufficient_stock",
      "product_id": 1,
      "requested": 2
    }
  }
}
```

The gateway has two jobs. It forwards a service's envelope **untouched**, and it invents an envelope only
when no service produced one (invalid request at the edge, or an unreachable peer).

```python
def forward(response: UpstreamResponse) -> JSONResponse:
    """Return exactly what the owning service answered."""
    if response.body is None:
        return error_response(502, "invalid_upstream_response", ...)
    return JSONResponse(status_code=response.status_code, content=response.body)
```

### Mapping table

| Raised by | Error | HTTP | `code` |
|---|---|---|---|
| Any service | `NotFoundError` | `404` | `not_found` |
| Any service | `BusinessRuleViolation` | `409` | `conflict` |
| Any service | `ConflictError` | `409` | `conflict` |
| Any service | `ValidationError` | `422` | `validation_error` |
| Any service | `RequestValidationError` | `422` | `validation_error` |
| Any service | `IntegrityError` | `409` | `conflict` |
| Ordering | declined payment | `402` | `payment_declined` |
| Ordering adapter | peer `404` | `404` | `not_found` |
| Ordering adapter | peer `4xx/5xx` or transport failure | `502` | `upstream_unavailable` |
| Gateway | peer unreachable | `502` | `upstream_unavailable` |
| Gateway | non-JSON upstream body | `502` | `invalid_upstream_response` |
| Gateway | request validation | `422` | `validation_error` |

The same table exists in Phases 1–5 for the first five rows. The last four exist only because a request
now crosses a process boundary.

### A decline is a value, not an exception

The payments service returns `200` with `status=FAILED` for a declined card. A decline is a business
outcome, not a transport failure, and the ordering transaction must commit the `PAYMENT_FAILED` order:

```python
if payment.status != PaymentStatus.SUCCESS:
    self._release_reserved(reserved)
    order.mark_payment_failed(now)
    self.orders.save(order)
    return CheckoutResult(order=..., declined=True, reason=...)
```

If checkout raised, the session dependency would roll back and the audit trail would vanish. The router,
not the service, turns `declined=True` into `402`:

```python
result = service.checkout(customer_id, card_number=..., card_holder=...)
if result.declined:
    raise PaymentDeclined(order_id=result.order.id, reason=result.reason or "declined")
```

### Two different failure boundaries

| Boundary | Owner | Rollback possible? |
|---|---|---|
| Local database transaction | The session dependency of the service handling the request | Yes |
| Remote write already committed | The peer service | No; requires compensation |

A `404`, a `409` or a `422` raised **before** any committed remote write is clean: the local transaction
rolls back and no compensation is needed. Once the catalog has committed a reservation or the payments
service has committed a charge, the request can only compensate, and compensation is best effort.

### The compensation gap, in code

```python
for item in order.items:
    self.remotes.catalog.release(item.product_id, item.quantity)
```

If the third of four releases raises, the loop stops, the request returns `502`, and the local order stays
`CONFIRMED` while the refund has already happened. There is no retry, no saga log and no reconciliation
job. A production system would persist the intent to compensate before attempting it.

The same honesty appears in the decline path, where compensation deliberately swallows errors so one
failure does not prevent the remaining releases:

```python
except Exception:  # compensation must keep going
    logger.exception(
        "Failed to release stock for product %s; manual repair needed",
        line.product_id,
    )
```

### The orphan charge

The most important row in the failure table:

```text
ordering:   INSERT order (PENDING)          uncommitted
catalog:    reserve                          committed
payments:   charge                           committed
ordering:   COMMIT                           fails
```

The customer is charged, the stock is decremented, and the order does not exist. No service can detect it
alone: ordering rolled back, payments sees a valid `SUCCESS` row, catalog sees a valid reservation.

The lab does not hide this. It logs, returns `500`, and the README names it. A real solution needs one of:

- a saga log with a compensating action for every committed step;
- an outbox plus a reconciliation worker;
- an idempotency key so a retry can finish the same logical checkout.

Phase 8 covers those. Phase 6 demonstrates why they exist.

### Validation at the edge

The gateway validates the body before making a network call, so a malformed request costs zero hops. The
owning service validates the same body again, because the gateway is a convenience, not an authority: a
second caller inside the cluster can reach the service directly.

```python
# gateway: only the fields the client sent are forwarded
def body(payload: BaseModel) -> dict[str, Any]:
    return payload.model_dump(mode="json", exclude_unset=True)
```

`exclude_unset` is not cosmetic. A PATCH with `{"phone": "555"}` must not become `{"phone": "555",
"name": null, "email": null}`; the services use `model_fields_set` to distinguish absent from explicit
null.

### What the gateway must not swallow

| Situation | Gateway behavior | Why |
|---|---|---|
| Upstream `404` | Forward `404` + upstream body | The resource genuinely does not exist. |
| Upstream `409` | Forward `409` + upstream body | It is a business answer, not a gateway problem. |
| Upstream `500` | Forward `500` + upstream body | The client deserves the service's error, not a rewritten one. |
| Connection refused | `502 upstream_unavailable` | No answer exists to forward. |
| Timeout | `502 upstream_unavailable` | Same: the outcome is unknown. |
| Non-JSON body | `502 invalid_upstream_response` | A gateway cannot invent a contract. |

### Errors the tests pin

| Test | Assertion |
|---|---|
| `test_upstream_404_becomes_a_not_found_error` | An adapter maps `404` to `NotFoundError` with the upstream details. |
| `test_upstream_500_becomes_unavailable_with_the_upstream_message` | A `500` becomes `RemoteUnavailableError` and keeps the message. |
| `test_connection_failure_becomes_unavailable` | `httpx.ConnectError` becomes `RemoteUnavailableError`. |
| `test_a_dead_peer_surfaces_as_502_not_a_fake_success` | End to end: catalog down means `502`, and no order exists. |
| `test_notifications_keep_the_public_404_for_unknown_customer` | The gateway's composed read preserves the public contract. |

### Logging instead of tracing

There is no correlation ID. Each service logs its own line and the operator reads them side by side:

```text
ordering   Order 7 confirmed for customer 3 across four services
payments   Charged order 7: 259.80 (SUCCESS)
catalog    Reserved 2 x product 1
gateway    (no log entry: forwarding is silent)
```

That is workable for a six-process lab and unworkable for a real system. Distributed tracing is listed as
absent on purpose, not overlooked.

---

## 16. Testing Strategy

### The problem: a distributed system has no single transaction to observe

A monolith test can assert "the database contains exactly this" after one request. Here the observable
state is spread over five databases and three processes per checkout. The suite therefore uses four
levels, each cheaper than the next:

| Level | What it proves | Cost |
|---|---|---|
| Domain and value-object units | Money, transitions, cart rules | milliseconds, no I/O |
| Adapter units with `httpx.MockTransport` | Status codes and payload shapes at the wire | milliseconds, no network |
| Service API tests with fake ports | The ordering workflow and its compensations | fast, in-memory SQLite |
| End-to-end stack with real adapters | All six apps, real serialization, real error envelopes | one process, still offline |

### The numbers

| Metric | Value |
|---|---|
| Test functions | 95 |
| Collected tests (parametrization included) | 111 |
| Test files (including helpers and the stack) | 18 |
| Test lines | 2,638 |
| Production Python files | 86 |
| Production Python lines | 6,691 |

The gateway route table is parametrised over all 17 request shapes, which is why the collected count is
higher than the function count.

### Level 1: domain and adapter units

`tests/services/test_ordering_units.py` (15 tests) covers the pieces that break silently:

- `Money` adds in cents, multiplies by a quantity, refuses negative or non-integer values;
- `Order.create` snapshots names, prices and line totals;
- the transition table allows only `CONFIRMED → SHIPPED → DELIVERED`;
- cancelling twice reports `already_cancelled`;
- `Cart` merges duplicate product IDs and rejects `quantity=0`;
- each HTTP adapter sends the expected method, path and body;
- `404`, `500` and `ConnectError` map to the correct application error;
- a `204` release response is accepted without a body.

Adapters are tested with `httpx.MockTransport`, so no server and no port are involved:

```python
def _transport(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)

port = HttpCatalog("http://service.test", 5, _transport(handler))
```

### Level 2: each service's own API

Each service is tested through its own `TestClient`, with an in-memory SQLite database and a frozen
clock. The tests assert that the service is complete **without** its peers:

| File | Tests | Focus |
|---|---:|---|
| `test_customers_service.py` | 6 | Create, read, update, duplicate e-mail, validation, 404. |
| `test_catalog_service.py` | 8 | Create, list/search, update, stock, atomic reserve, release, inactive product. |
| `test_payments_service.py` | 7 | Approve, decline, one charge per order, get, refund, refund twice, refund a failed payment. |
| `test_notifications_service.py` | 6 | Order-placed and order-cancelled writes, newest-first listing, pagination, unknown recipient rules. |
| `test_ordering_service.py` | 22 | Cart CRUD, checkout, compensation, cancellation, fulfilment, remote failures. |
| `test_ordering_units.py` | 15 | Value objects, domain rules, adapters. |

`tests/fakes.py` provides in-process implementations of the four outbound ports. A fake records calls and
can be told to fail, which is how the compensation paths are exercised without a network:

```python
context.fakes.catalog.fail_reserve_for.add(2)
response = checkout(client)
assert response.status_code == 409
assert context.fakes.catalog.stock(1) == 10   # first reservation released
assert context.fakes.catalog.stock(2) == 5    # second never happened
```

The same fakes make the workflow fast enough to test every branch: empty cart, missing customer, inactive
product, stock race, decline, charge transport failure, cancellation, invalid transition.

### Level 3: the gateway

`tests/gateway/test_gateway.py` (13 tests) and `tests/gateway/test_gateway_routes.py` (17 parametrised
cases plus two tests) use `FakeUpstream`, which records `(service, method, path, json, params)` and returns
canned responses.

The route test is the one that matters: it pins, for **every** public operation, which service receives
it, with which path, body and status code.

```python
response = getattr(client, method)(url, json=payload)
call = upstream.calls[-1]
assert (call.service, call.method.upper(), call.path) == (service, method.upper(), path)
```

A second test compares the gateway's OpenAPI document against the covered set and asserts **19**
operations on both sides. An accidental extra endpoint fails the suite; a forgotten test also fails it.

### Level 4: the full stack, real adapters

`tests/stack.py` builds the five service apps and the gateway in one process, each with its own in-memory
SQLite database. It then wires the **production** `httpx` adapters with a transport that calls the target
`TestClient` directly:

```python
class ServiceTransport(httpx.BaseTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self._client.request(
            request.method, request.url.path,
            params=list(request.url.params.multi_items()),
            content=request.content,
            headers={"content-type": ...},
        )
        if self.fail:
            raise httpx.ConnectError("simulated outage", request=request)
        return httpx.Response(response.status_code, headers=..., content=..., request=request)
```

Nothing is mocked: request models, response models, status codes, the error envelope, the money
serialization and the compensation logic all run for real. Only the socket is replaced.

`tests/test_end_to_end.py` (8 tests) drives the whole system through the gateway:

| Test | Proves |
|---|---|
| `test_full_purchase_flow_crosses_all_five_services` | Customer, product, cart, order, stock decrement, payment snapshot, cart clear, e-mail. |
| `test_declined_payment_compensates_stock_across_services` | `402`, `PAYMENT_FAILED`, stock restored, cart kept, no e-mail. |
| `test_cancellation_refunds_and_restocks_through_three_services` | Refund in payments, release in catalog, cancellation message in notifications. |
| `test_stock_is_reserved_atomically_under_competition` | One winner, one `409`, final stock zero. |
| `test_notifications_keep_the_public_404_for_unknown_customer` | The gateway's composed read preserves the contract. |
| `test_missing_resources_keep_their_envelopes_end_to_end` | `404` envelopes survive three hops. |
| `test_a_dead_peer_surfaces_as_502_not_a_fake_success` | A dead catalog produces `502` and no order. |
| `test_health_endpoints_stay_local` | Every service reports its own database; the gateway stays shallow. |

This level is what catches a payload drift: rename `provider_reference` in the payments response and the
end-to-end test fails even though the payments unit tests still pass.

### Level 5: architecture guardrails

`tests/test_architecture.py` (7 tests) is a code review in executable form:

| Test | Fails when |
|---|---|
| `test_services_never_import_another_service_package` | A service imports a sibling package. |
| `test_each_service_owns_its_infrastructure_files` | A service loses its `database.py`, `errors.py` or `clock.py`, or a shared directory appears. |
| `test_services_have_distinct_database_files` | Two services configure the same SQLite filename. |
| `test_ordering_database_has_no_payment_table` | A shadow payment table returns to ordering. |
| `test_gateway_is_database_free` | The gateway imports SQLAlchemy or grows a database module. |
| `test_ordering_exposes_only_its_public_surface` | An internal route leaks onto the public app. |
| `test_no_container_or_orchestration_artifacts` | A Dockerfile, Compose file or Kubernetes manifest appears. |

These tests are boring when they pass and invaluable when someone takes a shortcut under deadline.

### What is deliberately not tested

| Not tested | Why |
|---|---|
| A real network socket | The end-to-end stack replaces only the transport; a manual smoke run covers the socket. |
| Process crashes mid-checkout | The failure is reasoned about in the README; simulating it needs fault injection at the OS level. |
| Concurrent HTTP requests against one SQLite file | SQLite locking is not the lesson; the atomic update is tested directly. |
| Notification retries | There are no retries. |
| Duplicate checkout by a client retry | There is no idempotency key. |
| Independent deployment of one service | A repository cannot prove operational independence; the folder layout is the evidence. |

### Running the suite

```bash
cd 06-microservices
python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\activate
pip install -r requirements.txt
pytest -q
```

Expected output:

```text
111 passed, 1 warning in ~6s
```

The warning is a Starlette deprecation notice about `httpx` in `TestClient`; it is not from this code.

### Debugging a failure

1. Run the failing file alone: `pytest tests/services/test_ordering_service.py -q`.
2. Add `-x -vv` to see the first assertion and the full traceback.
3. If an end-to-end test fails but the service test passes, the bug is in a payload shape or a status
   code at a boundary, not in business logic.
4. If a test fails only when the whole suite runs, suspect module import order: each service must keep its
   distinct package name for exactly this reason.

---

## 17. How to Run Locally

### Prerequisites

- Python 3.12 or newer (the lab was verified on 3.14),
- no database server, no broker, no container runtime,
- six free TCP ports: `8000`–`8005`.

### Install

```bash
cd 06-microservices
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS / Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### Start everything

```bash
python run_all.py
```

`run_all.py` launches six uvicorn processes, each with its own working directory so that the package
imports resolve to the right service:

| Process | Working directory | Module | URL |
|---|---|---|---|
| customers | `services/customers` | `customer_service.main:app` | http://127.0.0.1:8001 |
| catalog | `services/catalog` | `catalog_service.main:app` | http://127.0.0.1:8002 |
| ordering | `services/ordering` | `ordering_service.main:app` | http://127.0.0.1:8003 |
| payments | `services/payments` | `payment_service.main:app` | http://127.0.0.1:8004 |
| notifications | `services/notifications` | `notification_service.main:app` | http://127.0.0.1:8005 |
| gateway | `gateway` | `gateway.main:app` | http://127.0.0.1:8000 |

Ctrl+C terminates every child. If a child exits on its own, `run_all.py` reports the name and exits too.

Use the **gateway** for everything a client would do. The other ports exist for debugging and for
inspection of a single service's OpenAPI document.

### First run creates the databases

On startup each service calls `create_all()` against its own file:

```text
06-microservices/data/customers.db
06-microservices/data/catalog.db
06-microservices/data/ordering.db
06-microservices/data/payments.db
06-microservices/data/notifications.db
```

The directory is created automatically. Delete the five files to start from zero; there is no migration
step.

### Run one service alone

```bash
cd services/payments
python -m uvicorn payment_service.main:app --port 8004 --reload
```

It will start and serve `/health` without any peer. Its internal endpoints work too. Ordering is the only
service that needs peers to do useful work.

### Your first five minutes

```bash
# 1. Health through the gateway
curl -s http://127.0.0.1:8000/health

# 2. Create a customer
curl -s -X POST http://127.0.0.1:8000/api/v1/customers \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada Lovelace","email":"ada@example.com"}'

# 3. Create a product
curl -s -X POST http://127.0.0.1:8000/api/v1/products \
  -H 'Content-Type: application/json' \
  -d '{"name":"Mechanical Keyboard","price":"129.90","stock_quantity":10}'

# 4. Put two in the cart
curl -s -X POST http://127.0.0.1:8000/api/v1/customers/1/cart/items \
  -H 'Content-Type: application/json' \
  -d '{"product_id":1,"quantity":2}'

# 5. Check out
curl -s -X POST http://127.0.0.1:8000/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'
```

Then verify the split:

```bash
# catalog service owns the stock: 8 remains
curl -s http://127.0.0.1:8002/api/v1/products/1

# payments service owns the charge
curl -s http://127.0.0.1:8004/internal/payments/orders/1

# notifications service owns the message
curl -s http://127.0.0.1:8005/api/v1/customers/1/notifications
```

Reading the payment and notification services directly is the fastest way to see that the gateway is not
hiding a shared database.

### PowerShell equivalents

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/customers `
  -ContentType 'application/json' `
  -Body '{"name":"Ada Lovelace","email":"ada@example.com"}'
```

### Configuration

Every setting has a working default. Override them with environment variables:

| Variable | Used by | Default |
|---|---|---|
| `DATABASE_URL` | Every service | `sqlite:///.../data/<service>.db` |
| `CUSTOMERS_URL` | Ordering | `http://127.0.0.1:8001` |
| `CATALOG_URL` | Ordering | `http://127.0.0.1:8002` |
| `PAYMENTS_URL` | Ordering | `http://127.0.0.1:8004` |
| `NOTIFICATIONS_URL` | Ordering | `http://127.0.0.1:8005` |
| `REMOTE_TIMEOUT_SECONDS` | Ordering | `5` |
| `CUSTOMERS_SERVICE_URL` | Gateway | `http://127.0.0.1:8001` |
| `CATALOG_SERVICE_URL` | Gateway | `http://127.0.0.1:8002` |
| `ORDERING_SERVICE_URL` | Gateway | `http://127.0.0.1:8003` |
| `NOTIFICATIONS_SERVICE_URL` | Gateway | `http://127.0.0.1:8005` |
| `GATEWAY_TIMEOUT_SECONDS` | Gateway | `5` |

A `.env` file is read from each process's working directory. Because `run_all.py` gives every service its
own directory, a single root `.env` is **not** shared; either export variables in the shell before
starting, or place the relevant file in `services/<name>/.env`.

### A two-terminal experiment

Terminal A:

```bash
cd 06-microservices
python run_all.py
```

Terminal B:

```bash
# Break one peer.
# Stop the catalog process (Ctrl+C in a separate run) or simply point ordering at a wrong port:
CUSTOMERS_URL=http://127.0.0.1:8001 CATALOG_URL=http://127.0.0.1:9999 \
  python -m uvicorn ordering_service.main:app --port 8003
```

Then observe:

```text
GET  /api/v1/products/1          -> 502 upstream_unavailable   (gateway -> catalog)
GET  /api/v1/customers/1         -> 200                          (customers is healthy)
POST /api/v1/customers/1/orders  -> 502                          (ordering needs catalog)
```

That is failure isolation, visible without a container orchestrator.

### Changing a port

Change it in three places at most: the process command, the ordering URL variable, and the gateway URL
variable. Nothing is hard-coded in business code, which is the point of configuration-as-deployment.

### Running the tests

```bash
cd 06-microservices
pytest -q
```

`pytest.ini` puts every service directory on `pythonpath`, so one command sees six packages.

### Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `ModuleNotFoundError: customer_service` | You started uvicorn from the wrong directory. | `cd services/customers` first, or use `run_all.py`. |
| `address already in use` | A previous process is still running. | Stop it, or change the port and the URLs. |
| `502` on every product route | Catalog is not running. | Start it; check `:8002/health`. |
| `502` on checkout only | Payments or catalog is down. | Check both health endpoints. |
| Checkout `201` but no e-mail | Notifications is down; the hook logs the failure. | Expected: e-mail is best effort. |
| Stock decreased but no order | The process died between reserve and commit. | Manual repair; the README names this as the saga gap. |
| `sqlite3.OperationalError: database is locked` | Two writers hitting the same file under SQLite. | Not expected in the lab; use one process per service. |
| Turkish characters in the console look wrong | PowerShell code page. | Files are UTF-8; use `chcp 65001` or read the docs in an editor. |

### What this setup deliberately does not give you

- no supervisor, no restart policy, no log aggregation;
- no readiness ordering: start order is convenience, not a guarantee;
- no TLS, no auth, no network boundary;
- no metrics, no traces, no correlation IDs.

Those are production concerns. This phase isolates the architectural boundary; it does not pretend a
six-process lab is an operated platform.

---

## 18. Common Mistakes

### 1. Calling it microservices while sharing one database

```python
# Wrong: five services, one file, invisible coupling
DATABASE_URL = "sqlite:///data/ecommerce.db"
```

The moment two services read the same tables, the boundary is documentation only. Separate databases are
what force the HTTP contract to exist.

### 2. Sharing a Python package across services

```python
# Wrong: a shared "common" package is a lockstep deployment
from common.models import OrderModel
```

Every service compiles against the same code, so every change is coordinated. Duplication here is
cheaper than the coupling. The architecture test fails on cross-service imports for this reason.

### 3. Letting the gateway hold business rules

If the gateway computes totals, validates stock or writes orders, it becomes a second source of truth and
the split collapses into a monolith with network hops. Validate shape, route, forward. Nothing else.

### 4. Putting the notification inside the checkout transaction

```python
# Wrong: the e-mail describes an order that may roll back
session.add(order)
notify_customer(order)
session.commit()
```

A notification is a side effect of a committed fact. Either run it after the commit (this phase) or
publish it from an outbox (Phase 8).

### 5. Treating the after-commit hook as reliable

`AfterCommit` is a staging list in memory. If the process dies between the commit and the hook, the
message is lost forever. That is exactly the gap the outbox pattern removes. Do not describe this as
"guaranteed delivery".

### 6. Assuming a successful charge means a successful order

The local commit can still fail. Without a saga log or an idempotent retry, a charge without an order is a
real state. Any code that says "payment succeeded, therefore order exists" is wrong.

### 7. Retrying non-idempotent requests at the edge

A client retry of `POST /orders` creates a second order and a second charge. The only idempotency in the
lab is the payments `order_id` guard, and that key is generated by the server per checkout attempt.

### 8. Storing payment state in the ordering database

A copy looks convenient and becomes wrong the first time the two disagree. The ordering service asks for
the payment and attaches a snapshot; it does not own the row.

### 9. Joining across services in SQL

Impossible here, and that is the feature. If you find yourself exporting a table or building a shared
read-only database, you are rebuilding the monolith with worse latency.

### 10. Forgetting that order lines must be snapshots

The catalog can rename a product or change its price. If the order stores only `product_id`, history
breaks. Freeze the name and unit price at checkout.

### 11. Doing the pre-check and calling it the guarantee

```python
if product.stock_quantity >= quantity:      # friendly, not authoritative
    reserve(product_id, quantity)           # authoritative
```

Between the read and the reservation another shopper can win. Only the conditional update prevents an
oversell.

### 12. Releasing stock twice

A failed reservation must not be released. In checkout, compensation releases only the lines that were
actually reserved, tracked in `reserved`. Releasing a failed line would inflate stock.

### 13. Refunding before checking the order state

Refunds and releases are irreversible. Validate the transition to `CANCELLED` first, then refund, then
release. The lab performs a conditional update so a concurrent cancellation cannot refund twice.

### 14. Using HTTP status codes for business outcomes inconsistently

A decline is `200` from payments and `402` at the public edge. If the payments service returned `402`, the
ordering service could not tell a decline from a transport failure, and the audit row would be lost.

### 15. Forgetting that a gateway timeout is an unknown outcome

`502` does not mean "nothing happened". It means "I do not know what happened". A caller must treat it as
ambiguous, and an automatic retry without an idempotency key is unsafe.

### 16. Letting internal endpoints stay public

The lab runs everything on localhost and leaves `/internal/...` unauthenticated. Copying that into a real
deployment exposes stock and charging operations to anyone who can reach the port. Private networking and
service identity are not optional in production.

### 17. Adding retries without a timeout

A retry with no timeout multiplies the worst-case latency and can cascade an outage. Real resilience means
timeouts, bounded retries with backoff, and a circuit breaker. None are here.

### 18. Aggregating `/health` in the gateway

If `/health` fails when one peer is down, the platform removes the gateway and the healthy routes too.
Liveness of the gateway and readiness of each dependency are different questions.

### 19. Duplicating the error envelope per service "creatively"

Five slightly different error shapes make the gateway's forwarding visible to clients. Copying the same
envelope is the point: the public contract must not depend on which service answered.

### 20. Making a synchronous chain longer than necessary

Every added hop multiplies availability and latency. Checkout already calls four peers. A synchronous call
from catalog to ordering, or notifications to customers, would be a design smell: dependencies must point
one way, and reads should not be chained casually.

### 21. Splitting by technical layer instead of capability

Five services called "controllers", "services", "repositories" would share a database in a week. The
split must follow an ownership boundary: customers, catalog, ordering, payments, notifications.

### 22. Versioning nothing

A field rename in payments breaks ordering. Each service has an OpenAPI document, but the lab has no
version negotiation. In separate repositories this becomes a real contract problem; the lab shows the
first half of it.

### 23. Testing only each service in isolation

Every service can be green while the composition is broken. The end-to-end stack exists because payload
drift is invisible to unit tests.

### 24. Deleting the failed order

`PAYMENT_FAILED` is audit data and a handle for support. Rollback already removes orders that never
reached a business outcome; a declined attempt is a business outcome and must be kept.

### 25. Assuming SQLite is a production choice here

SQLite proves ownership cheaply. It has one writer, no network protocol and no operational tooling. The
SQLAlchemy code would move to PostgreSQL, but the deployment would need migrations and connection
management.

### 26. Replacing the guard tests with a code review checklist

Boundaries erode quietly. A test that fails on a cross-service import costs seconds; a review that misses
it costs a rewrite.

### 27. Calling the orchestration a saga

A saga has a durable log, defined compensations and a recovery mechanism. This phase has the **shape** of
a saga and none of the durability. Naming it honestly matters, because the difference is exactly what
Phase 8 adds.

---

## 19. Advantages

### Independent deployability, for real

Each service is a complete application with its own package, configuration, error handlers and database.
`services/payments/` can be lifted into its own repository and started with
`uvicorn payment_service.main:app`. No build step reaches into a sibling, and no import crosses a
boundary.

That is the difference between a modular monolith and microservices: the module boundary is a code review
rule; the service boundary is a process, a port and a database file.

### Independent data ownership

Five SQLite files mean no accidental join, no shared migration, no "just this once" read. The boundary is
enforced by the filesystem, not by convention. A service that needs another's data must call its API,
which makes the dependency visible and testable.

### Failure isolation

A dead catalog produces `502` on product routes and on checkout, while customer reads, order reads and
notification reads keep working. In a monolith, one leak or one unhandled exception can take everything
down; here failure is partial and observable.

```text
catalog down  ->  product routes 502, checkout 502, everything else 200
payments down ->  checkout 502, order detail 502 (payment read), customers/catalog 200
notifications down -> 201 checkout, order valid, e-mail missing
```

### Independent scaling profiles

Reads of products and writes of orders have different load shapes. Splitting makes it possible to run
three catalog instances and one ordering instance. The lab does not add a load balancer, but it removes
the structural obstacle.

### Small, comprehensible codebases

The payments service is about 740 lines including schemas, models and tests-adjacent code. A developer can
understand the whole charging model without reading carts or notifications. Local reasoning is a real
benefit that is hard to get in a large monolith.

### Replaceable internals through ports

The ordering service depends on four protocols (`CustomersPort`, `CatalogPort`, `PaymentsPort`,
`NotificationsPort`), not on concrete HTTP classes. Swapping an HTTP adapter for a gRPC adapter, or a fake
in tests, does not touch the application service.

### A stable public contract

The gateway keeps the exact 19 operations of Phases 1–5. Clients do not learn that the backend was split.
That stability is what makes the architectural change releasable at all.

### Better organizational alignment

A team can own customers end to end: schema, API, deployment, on-call. That is the actual reason most
organizations adopt microservices, and the lab's folder layout mirrors it.

### Explicit failure semantics

Because every remote call can fail, the code has to decide what a failure means. The result is a system
that returns precise status codes, keeps failed orders for audit, and logs compensation gaps instead of
hiding them. That clarity is a step up from a monolith where a partial failure often surfaces as a generic
`500`.

### Learning value that no diagram can replace

The distributed transaction cost is visible in code: the reservation loop, the compensation loop, the
after-commit hook, the orphan charge. Reading it once teaches more than any architecture slide.

---

## 20. Disadvantages

### The distributed transaction has no atomicity

This is the dominant cost. Checkout is a workflow with compensations, and compensations can fail. Three
states have no automatic repair:

1. charge committed, order rolled back (`orphan charge`);
2. refund committed, cancellation rolled back (order still `CONFIRMED`, customer refunded);
3. reservation committed, later steps failed and release failed (stock lost).

A monolith cannot enter those states because it has one `COMMIT`.

### Latency multiplies

Checkout makes at least six remote calls: customer, one product read per line, one reservation per line,
charge, then the e-mail after commit. Listing an order makes one payment call; listing twenty orders makes
twenty. A monolith served the same operations with local queries.

### Availability multiplies downward

If any peer is down, the dependent operation fails. With four dependencies at 99.9% each, a naive
synchronous chain is below 99.6% before its own failures. The lab has no retries, no circuit breaker and
no fallback, so the chain is as strong as its weakest link at every moment.

### Debugging is harder

No correlation ID, no tracing, six log streams. Reconstructing one checkout means reading ordering,
catalog, payments and notifications logs in order. A monolith has one stack trace.

### Testing is more expensive

The suite needs fakes for the workflow, a fake upstream for the gateway, an in-process stack for
serialization, and guard tests for boundaries. That is 2,638 lines of test code for 6,691 lines of
production code, and the end-to-end level still does not cover a real socket.

### Operational surface grows

Six processes, six health endpoints, six databases, six dependency sets. Someone must start them, watch
them, restart them and back them up. The lab uses an 80-line `run_all.py`; production needs an orchestrator
the lab deliberately excludes.

### Data duplication and drift

Order lines copy product names and prices; responses copy payment snapshots. Duplication is required by
ownership, but it means a bug can produce two different truths for a short time. There is no reconciliation
process.

### Contract coupling remains

Services can be deployed independently, but they cannot be **changed** independently without coordination.
A field rename in payments is a breaking change for ordering. Independent deployability is not independent
evolution.

### Consistency is eventual in places

An order response includes a payment snapshot fetched at response time. Two clients reading the same order
can see different payment states if a refund happens between reads. The lab has no read model, no cache
invalidation and no versioning.

### The gateway becomes a critical dependency

Every public request goes through it. The lab keeps it thin, which helps, but a gateway outage is a full
outage. That is a new single point of failure that the monolith did not have.

### Configuration and environment drift

Six processes read six configurations. A wrong `CATALOG_URL` in one environment produces `502`s that look
like outages. There is no service discovery and no configuration validation beyond Pydantic defaults.

### Security surface grows

Seven internal endpoints, five services, no auth, no TLS. In production, service identity, network policy
and secret management become mandatory work that a monolith did not need.

### The organizational cost is real

Microservices assume teams that can own deployments and operations. A small team adopting this shape pays
the distributed-systems tax without gaining independent teams. That is the most common failure mode, and
no amount of code quality fixes it.

---

## 21. When Should We Use This Architecture?

Use microservices when **at least one** of these is true, and the organization can pay the operational bill.

### Different scaling profiles per capability

Product browsing is read-heavy and cacheable; checkout is write-heavy and serialized by stock; payments
has strict audit and security requirements. If one capability needs ten times the resources of another,
independent scaling turns a hardware problem into a deployment setting.

### Different release cadences and ownership

If one team owns customers and another owns payments, and their changes genuinely do not need lockstep
releases, a service boundary matches the org chart. Conway's Law works for you instead of against you:
the architecture mirrors the communication structure you actually have.

### Hard isolation requirements

Payments often must be isolated for compliance: separate credentials, separate audit logs, separate
network policy. A process and a database boundary is the minimum that satisfies an auditor.

### Independent failure domains matter more than latency

If a notification bug must never take down checkout, or a catalog experiment must not risk orders, a
process boundary is a real safety mechanism — provided you add the resilience that makes failure graceful.

### The domain already has natural ownership boundaries

Customers, catalog, orders, payments and notifications are genuinely different capabilities with
different lifecycles and different consistency needs. This is close to the best case for microservices;
even here the cost is visible.

### Long-term platform, multiple clients

When a mobile app, a partner API and an internal admin all consume the same capabilities, a stable
gateway plus independently evolving services can be easier to govern than one deployable that must satisfy
everyone at once.

### A concrete checklist before you split

| Question | If the answer is no |
|---|---|
| Can each service be deployed and rolled back alone? | You have a distributed monolith. |
| Does each service own its data exclusively? | Sharing a database will erase the boundary. |
| Can the team operate six dashboards, logs and databases? | Start with a modular monolith. |
| Do you have timeouts, retries, tracing and on-call? | Fix that before splitting further. |
| Is the workflow able to tolerate eventual consistency? | Keep the transaction local. |
| Is there a real owner per service? | A service without an owner is an orphan. |

If more than one answer is "no", Phase 4 is the better starting point. A modular monolith can be extracted
later; a premature split is much harder to reverse.

---

## 22. When Should We NOT Use This Architecture?

### A small team, one deployable, one database

Two or three developers will spend more time on ports, processes, logs and boundary bugs than on the
product. The modular monolith in Phase 4 gives the same internal boundaries with one transaction and one
deployment.

### The workflow needs strong consistency

If "the order exists if and only if the card was charged and the stock was decremented" is a hard
requirement, a distributed workflow is the wrong tool. One database with one transaction is the honest
answer. Compensations are eventual repair, not atomicity.

### Latency is the product

Checkout in this phase makes at least six network calls. If the budget is tens of milliseconds, extra
hops are a direct product regression. A monolith with local calls wins.

### The domain boundaries are still unknown

Splitting before you understand the seams produces the worst outcome: many services with the wrong
boundaries, and a rewrite for every correction. Start modular, observe coupling, extract when the seam is
proven.

### There is no operational capability

No tracing, no central logs, no metrics, no on-call, no deployment automation. Microservices do not fail
loudly; they fail in ambiguous partial states. Without observability, every incident becomes archaeology.

### The data is highly relational

If most operations need joins across customers, orders, products and payments, splitting forces either
chatty composition or duplicated read models. A single database models those relationships correctly.

### Compliance or simplicity rules out network trust

Internal endpoints here are unauthenticated. A regulated environment needs service identity, mTLS and
network policy on day one; that is a project, not a footnote.

### You are doing it for the résumé

The most expensive reason. Microservices are an organizational and operational trade, not an upgrade. A
well-structured monolith is a legitimate end state, not a failure.

### The honest summary

```text
Microservices are justified when the boundary buys something specific:
  independent scaling, independent deployment, independent failure, or independent ownership.

They are not justified by:
  fashion, a desire for "modern", a large framework, or a diagram.
```

This lab is a teaching environment. It deliberately pays the cost to make it visible. Most production
systems should start where Phase 4 ends.

---

## 23. Comparison with Previous Implementations

### The same system, six times

| Phase | Architecture | Processes | Databases | Tests | Key property |
|---|---|---:|---:|---:|---|
| 1 | Layered | 1 | 1 | 87 | Technical layers |
| 2 | Clean | 1 | 1 | 118 | Dependency inversion |
| 3 | Hexagonal | 1 | 1 | 161 | Ports and adapters |
| 4 | Modular monolith | 1 | 1 | 138 | Enforced module contracts |
| 5 | Event-driven | 1 + worker | 1 | 159 | Asynchronous notification |
| 6 | Microservices | 6 | 5 | 111 | Independent deployables |

The test count is not a quality ranking. Phase 6 has fewer tests than Phase 3 and fewer than Phase 5
because each service is smaller and because end-to-end coverage is concentrated in eight tests that
exercise many assertions at once.

### Measured size, Phase 5 versus Phase 6

| Metric | Phase 5 Event-Driven | Phase 6 Microservices |
|---|---:|---:|
| Application files | 69 | 86 |
| Application lines (total) | 4,672 | 6,691 |
| Application lines (non-blank) | 3,785 | 5,375 |
| Test files | 25 | 18 |
| Test lines (total) | 2,635 | 2,638 |
| Test lines (non-blank) | 2,014 | 2,079 |
| Tests | 159 | 111 |

Phase 6 is about **42% larger in non-blank application lines** for the same nineteen operations. The growth
is duplication: each service carries its own configuration, database module, error classes, clock and
handlers, plus the gateway and four HTTP adapters.

That duplication is not laziness. It is the only way to keep each service liftable. But it is a real cost,
and it is invisible in architecture diagrams.

### Per-service size

| Deployable | Files | Lines |
|---|---:|---:|
| Customers service | 14 | 779 |
| Catalog service | 15 | 1,018 |
| Ordering service | 21 | 2,393 |
| Payments service | 14 | 740 |
| Notifications service | 14 | 793 |
| Gateway | 7 | 888 |
| Shared root scripts | 1 | 80 |

Ordering is the outlier by a wide margin: it owns carts, orders, the checkout orchestration and the four
adapters. That is the price of orchestration. If the phase continued, ordering would be the first
candidate for further decomposition (for example, a dedicated checkout service).

### The checkout, side by side

Phase 4 and Phase 5 write to one database inside one transaction:

```python
order = Order.create(customer_id, lines, now)
orders.save(order)                 # same session
catalog.reserve(lines)             # same session
payment = payments.charge(order.id, total, card)   # same session
notifications.record(order_event)  # same session (Phase 4) or after commit (Phase 5)
session.commit()                   # one atomic decision
```

Phase 6 performs the same business steps as a workflow:

```python
order = Order.create(customer_id, lines, now)
orders.add(order)                                    # local, uncommitted
for line in lines:
    if not self.remotes.catalog.reserve(line.product_id, line.quantity):
        self._release_reserved(reserved)
        raise ConflictError(...)                     # compensation, not rollback
payment = self.remotes.payments.charge(...)          # committed remotely
if payment.status is not PaymentStatus.SUCCESS:
    self._release_reserved(reserved)
    order.mark_payment_failed(now)                   # audit row
    return CheckoutResult(..., declined=True)
order.mark_confirmed(now)
cart.clear(now)
self.hooks.add(lambda: self.remotes.notifications.order_placed(...))
```

The second version is longer, has more states, and cannot guarantee all-or-nothing. The first version
cannot deploy payments independently. Both are correct answers to different constraints.

### Layered versus microservices

| Aspect | Phase 1 Layered | Phase 6 Microservices |
|---|---|---|
| Unit of deployment | One app | Six apps |
| Boundary mechanism | Layer naming and import direction | Process + database + HTTP contract |
| Transaction | One | One per service, plus compensation |
| A change to payments | Touches the monolith | Touches one service and its contract |
| Failure | Whole app | Partial |
| Data access | Direct repository calls | Remote calls |
| Debugging | One stack trace | Six logs, no correlation ID |
| Onboarding | Read one folder structure | Read six services and their contracts |

A layered monolith can be perfectly disciplined and still cannot release payments alone. Microservices can
release payments alone and cannot make checkout atomic. Those are the two ends of the trade.

### Clean architecture versus microservices

Clean architecture (Phase 2) is about **dependency direction inside a codebase**: domain at the center,
frameworks at the edge. Microservices are about **deployment and data ownership**.

They are orthogonal and compose well. Each Phase 6 service is internally clean-ish: `domain.py` has no
framework import, `repository.py` isolates SQLAlchemy, `service.py` is testable, `http_clients.py` is an
adapter behind a protocol.

The difference is the meaning of "edge". In Phase 2 the edge is a framework; in Phase 6 the edge is also
a network boundary that can fail independently.

### Hexagonal architecture versus microservices

Hexagonal (Phase 3) introduced ports and adapters. Phase 6 uses exactly that idea **between** services:
`CatalogPort` is a port, `HttpCatalog` is an adapter, and the fake catalog in tests is another adapter.

```python
class CatalogPort(Protocol):
    def get_product(self, product_id: int) -> ProductView: ...
    def reserve(self, product_id: int, quantity: int) -> bool: ...
    def release(self, product_id: int, quantity: int) -> None: ...
```

So Phase 6 is not a replacement for Phase 3; it is Phase 3 applied at the process level, with the network
as just another adapter detail. The protocols are the reason the workflow is testable without sockets.

### Modular monolith versus microservices

This is the most important comparison in the phase.

| Aspect | Phase 4 Modular Monolith | Phase 6 Microservices |
|---|---|---|
| Module boundary | Import rules + guard tests | Process + database + HTTP |
| Enforcement | Tests and discipline | Filesystem and network |
| Transaction | One, atomic | Distributed, compensated |
| Data | One schema, prefixed tables | Five databases |
| Deployment | One artifact | Six artifacts |
| Latency | In-process calls | Network calls |
| Failure | Shared fate | Isolated, partial |
| Testing | One app, fakes for adapters | Fakes, gateway fake, in-process stack |
| Refactoring across modules | IDE rename plus tests | Contract change plus two deploys |
| Operational cost | Low | High |
| Team scaling | Shared release train | Independent releases |
| Consistency | Immediate | Immediate locally, eventual across |
| Best reason to choose | Boundaries are known, consistency matters | Boundaries are known, teams and scale differ |

The critical insight: **Phase 4 already has the boundaries.** Moving from Phase 4 to Phase 6 buys
independent deployment and failure isolation, and pays with distributed transactions. If you do not need
the purchase, do not pay.

A useful rule of thumb:

```text
If a module boundary is enforced by tests and nobody bypasses it,
you already have 80% of the microservice benefit at 20% of the cost.
```

### Event-driven versus microservices

Phase 5 and Phase 6 are often confused because both "split" something. They split different things.

| Aspect | Phase 5 Event-Driven | Phase 6 Microservices |
|---|---|---|
| What is separated | The notification side effect | The whole capability and its data |
| Process count | One API + optional worker | Six |
| Communication | Event over a broker (or memory bus) | Synchronous HTTP |
| Coupling | Producer depends on an event schema | Consumer depends on an HTTP contract |
| Notification timing | After commit, asynchronously | After commit, synchronously attempted |
| Failure of notification | Logged/nacked; order valid | Logged; order valid |
| Failure of catalog | Impossible (in-process) | 502, checkout fails |
| Consistency | Eventual for the notification | Local immediate, cross-service workflow |
| Broker required | Optional in the lab | None |

Phase 5 isolates a **side effect**; Phase 6 isolates **ownership**. A production system usually wants
both: services per capability, with events for side effects. That combination is what Phase 8 approaches
with an outbox.

### Synchronous versus asynchronous, concretely

```text
Phase 5 checkout (synchronous request, asynchronous notification)
  write order + reserve stock + charge payment + stage event   one transaction
  commit
  publish OrderPlaced
  return 201
                                    consumer: write notification

Phase 6 checkout (synchronous, with compensation)
  read customer (HTTP)
  read products (HTTP)
  insert PENDING order (local)
  reserve each line (HTTP, compensable)
  charge (HTTP)
  commit order (local)
  call notifications (HTTP, best effort)
  return 201
```

Phase 5 has one consistency boundary and an asynchronous tail. Phase 6 has five consistency boundaries and
a synchronous tail. Phase 5's notification can be delayed safely; Phase 6's checkout cannot be delayed
because the client must know whether the card was charged.

The general rule:

- **Synchronous** when the caller needs the answer to continue (payment authorization).
- **Asynchronous** when the work can happen later and failure can be retried (e-mail, analytics, search
  indexing).

Most real systems mix them per step, not per system.

### Queue versus event bus, again

| Question | Queue | Event bus |
|---|---|---|
| Consumers | One worker in a group | Every subscribed consumer group |
| Intent | Distribute work | Publish facts |
| Lab phase | Phase 5 RabbitMQ queue | Phase 5 publisher/subscriber ports |
| Phase 6 analogue | HTTP call to one owner | No analogue; there is no broadcast |

Phase 6 replaces both with point-to-point HTTP because every call has exactly one owner. If two services
needed to react to `OrderPlaced`, HTTP would force ordering to call both, which is the first step back
toward a distributed monolith. That is the seam where Phase 8's outbox and events belong.

### CQRS and CRUD

Not part of this phase, but the comparison matters for what comes next.

| Aspect | CRUD (Phases 1–6) | CQRS (Phase 7) |
|---|---|---|
| Model | One model for reads and writes | Separate command and query models |
| Response | Current state | Current state, or a projection |
| Complexity | Low | Higher: two models and synchronization |
| Fit | Small domains, simple reads | Read-heavy, different read shapes, reporting |

The `list_orders` N+1 remote read in Phase 6 is exactly the kind of problem a read model solves: ordering
could keep a local projection of payment status instead of calling payments per order.

### Saga versus database transaction

| Aspect | One DB transaction | Saga |
|---|---|---|
| Atomicity | Real | Not real; compensations |
| Isolation | Provided by the database | Must be designed |
| Failure recovery | Automatic rollback | Explicit compensation, possibly failing |
| Latency | Local | Network |
| Complexity | Low | High |
| Lab phase | 1–5 | Phase 6 has the shape, Phase 8 the mechanism |

Phase 6 is a **saga without a log**: the compensations exist in code, but there is no durable record and no
recovery worker. That distinction is the entire content of Phase 8.

### Outbox versus direct publishing

| Aspect | Phase 5 direct publish | Phase 6 after-commit HTTP | Phase 8 outbox |
|---|---|---|---|
| Durability | Broker only | None | Database row |
| Crash after business commit | Event lost | Message lost | Relay retries |
| Coupling | Event schema | HTTP contract | Event schema |
| Duplicates | Possible | Possible | Possible, plus dedup |
| Recovery | Manual | None | Automatic relay |

Phase 6's `AfterCommit` list is the weakest of the three: it is an in-memory list, and a crash loses it
silently. The README says so in the concepts section and in the failure table.

### What actually improved over Phase 5

1. **Each capability has one owner**, and the owner can be deployed alone.
2. **The database boundary is physical**, not a naming convention.
3. **Failure is partial**: one dead service does not stop everything.
4. **The payment model has one home**, so card rules cannot drift between two modules.
5. **The public contract is proven stable** across a major internal change.
6. **The distributed workflow is explicit and testable**, thanks to the four ports.
7. **The boundary has automated guardrails**, not only documentation.

### What got harder than Phase 5

1. **Checkout lost atomicity** and gained compensations that can fail.
2. **Every read may need a remote call**, including a per-order payment read.
3. **Startup and configuration are six times the surface**.
4. **Debugging needs correlation**, which the lab does not have.
5. **Latency grew** from local calls to network calls.
6. **Tests need a stack and fakes** to cover the composition.
7. **The `order_id` idempotency guard is narrow** and does not protect client retries.
8. **No saga log, no outbox, no retries, no circuit breaker** — named gaps, not solved problems.

### The extraction seams

If you were to migrate Phase 4 into Phase 6 incrementally, the seams are already visible:

```mermaid
flowchart LR
    subgraph M["Phase 4: one process"]
        C[customers module]
        K[catalog module]
        O[ordering module]
        P[payments module]
        N[notifications module]
        DB[(one schema)]
    end

    subgraph S["Phase 6: five services"]
        CS[customers service<br/>customers.db]
        KS[catalog service<br/>catalog.db]
        OS[ordering service<br/>ordering.db]
        PS[payments service<br/>payments.db]
        NS[notifications service<br/>notifications.db]
    end

    C --> CS
    K --> KS
    O --> OS
    P --> PS
    N --> NS
```

The order that makes extraction safe:

1. Put ports in front of the cross-module calls while still in-process (Phase 3 discipline).
2. Move the notification side effect asynchronously (Phase 5).
3. Give payments its own tables and stop joining them from ordering.
4. Extract the smallest, least transactional service first (notifications or payments).
5. Extract catalog, which has the atomic stock invariant, only after the reservation API is stable.
6. Extract ordering last, because it owns the workflow.

Phase 6 performs the end state, not the migration. That is why it can show the destination clearly and why
it is a poor first step for a real monolith.

### Honest conclusion

Phase 6 is the first implementation in the lab where the architecture's cost is paid in production
behavior, not only in code organization:

- checkout can leave a charge without an order;
- a cancellation can refund without cancelling;
- an order can exist without its e-mail;
- a read can fail because an unrelated service is down.

Every one of those is documented, tested where possible, and left visible on purpose. The value of the
phase is not that it solves them. The value is that it makes them concrete enough that Phase 8's outbox and
saga stop being buzzwords and become obvious necessities.

---

## 24. Advanced Learning Exercises

### Exercise 1 — Make the notification reliable

Add a transactional outbox to the ordering service: a table `ordering_outbox` written in the same
transaction as the order, plus a background relay that POSTs pending rows and marks them sent.

Questions to answer:

- What happens if the relay crashes after the POST but before the update?
- Why must the outbox row be written in the same transaction as the order?
- What makes the relay retry safe, and what is still missing?

### Exercise 2 — Add a general idempotency key

Accept an `Idempotency-Key` header on `POST /orders`, store `(key, request_hash, response)` and return the
stored response for a replay. Compare with the payments `order_id` guard.

- Which failure does this fix that the current guard does not?
- Where must the key be stored, and why can it not live in the gateway's memory?
- What should happen if the same key arrives with a different body?

### Exercise 3 — Turn checkout into a real saga

Add a `saga_steps` table with `(order_id, step, status, attempts)`. Persist each step before performing it
and update it after. Add a recovery command that resumes incomplete sagas.

- Which step is safe to retry blindly, and which is not?
- How do you detect an orphan charge?
- What is the compensating action if the refund itself fails?

### Exercise 4 — Add a reservation ledger

Replace the bare stock decrement with a reservation table: `(id, product_id, quantity, order_id, status,
expires_at)`.

- How does the ledger let you detect leaked reservations?
- What should expire and release them?
- How do you keep the "no oversell" guarantee with two tables?

### Exercise 5 — Add retries with a circuit breaker

Wrap each HTTP adapter in a bounded retry with exponential backoff and a circuit breaker.

- Which operations are safe to retry? (Hint: `get` and `release` are not the same as `charge`.)
- Why is retrying `POST /internal/payments/charge` safe here, and when would it not be?
- What does the circuit breaker do to the failure isolation story?

### Exercise 6 — Add correlation IDs

Generate a request ID at the gateway, forward it as a header, log it in every service, and include it in
error details.

- Why is a header better than embedding it in the body?
- How would you propagate it across the after-commit hook?
- What does a trace need that a correlation ID does not provide?

### Exercise 7 — Replace one HTTP hop with a message

Publish `OrderPlaced` from ordering through a broker (reuse the Phase 5 `pika` code if you like) and let
notifications consume it.

- Which failure modes improve and which get worse?
- What happens to the API response if the broker is down?
- Does the system become eventually consistent anywhere else?

### Exercise 8 — Move the payment read into a projection

Ordering currently calls payments once per order when listing orders. Add a local
`ordering_order_payments` projection updated by a payment event (or by a write-through on checkout and
cancellation).

- How stale can the projection be?
- What happens when the projection is missing a row?
- This is a small CQRS read model; what did it cost and what did it buy?

### Exercise 9 — Split ordering

Ordering is 2,393 lines and owns carts and orders. Extract a checkout service that owns the workflow and
calls the ordering service for cart and order writes.

- Does the split reduce or increase the number of remote calls per checkout?
- Who owns the `PENDING` order state now?
- Which new failure mode appears?

### Exercise 10 — Version the service contracts

Add `/api/v2` to the payments service and keep `/api/v1` working. Update the ordering adapter and the
gateway.

- Why does the lab's single-repository setup make this easy and a multi-repository setup hard?
- What is a backward-compatible change? Give three examples and one counterexample.

### Exercise 11 — Add authentication between services

Require a shared token or mTLS on `/internal/...` endpoints, and keep the public API key-free.

- Why is "nobody can reach localhost" not a security argument?
- What is the difference between authentication and authorization here?
- How would the gateway prove it is allowed to call ordering?

### Exercise 12 — Prove the orphan charge with a fault injection test

Make the ordering session commit fail after a successful charge. Assert that the payment exists and the
order does not, then write a reconciliation job that finds and refunds such charges.

- What identifier links the charge to the failed order?
- How long is it safe to wait before refunding?
- This test intentionally leaves inconsistent state; how do you clean up after it?

### Exercise 13 — Add request timeouts and prove the failure

Set the ordering remote timeout to 1 ms and run checkout. Observe the `502` and the compensation log.

- Which compensation ran and which did not?
- Did the payment get charged? How would you know without reading the payments log?
- What would a circuit breaker have changed?

### Exercise 14 — Add one more consumer of order events

Add analytics that records `OrderPlaced`. Do it first with a direct HTTP call from ordering, then with an
event.

- What does ordering have to know in the first version?
- Why does the second version scale better across teams?
- Which consistency guarantee did you lose?

### Exercise 15 — Measure the latency

Add timing middleware to every service and print per-hop durations for one checkout.

- Which hop dominates?
- How much of the total is serialization versus network? (Use the in-process stack to separate them.)
- What would a cache remove, and what would it not remove?

### Exercise 16 — Build the same endpoint in both architectures

Implement `GET /api/v1/customers/{id}/orders` in Phase 4 and Phase 6 with the same response body, then
compare:

| Metric | Phase 4 | Phase 6 |
|---|---|---|
| Lines of code | | |
| Database queries / remote calls | | |
| p50 latency (local) | | |
| Failure modes | | |
| Tests needed | | |

This exercise is the whole lab in one endpoint: the same contract, two architectures, measurable costs.

### Exercise 17 — Draw the failure table before reading it

Close this README, list every remote call in checkout, and write what the client sees and what state
remains for each failure. Then compare with the tables in sections 8 and 15.

- Which row did you miss?
- Which row has no automatic repair?
- Which row would a saga log fix, and which would it not?

### Exercise 18 — Argue for the monolith

Write a two-page memo arguing that this system should be a modular monolith. Then write the counter-memo.

- Which argument is stronger for a five-person team?
- Which one is stronger for five teams of ten?
- What evidence would you collect before deciding?

---

## Summary

Phase 6 is the point in the lab where architecture stops being free.

```text
One transaction, one database        ->  five local transactions, five databases
in-process module calls              ->  HTTP with timeouts and no retries
rollback on failure                  ->  compensation that can itself fail
one deployment                       ->  six deployments
one log                              ->  six logs
exactly-once-ish local state         ->  eventual consistency and orphan states
```

It also delivers what the earlier phases could not:

```text
independent deployability
independent data ownership
partial failure isolation
one public contract over six moving parts
a workflow testable without sockets
```

The phase's most valuable artifact is not the code. It is the failure table: the list of states a monolith
cannot enter and a microservice system can. Phase 7 changes how reads are modeled. Phase 8 adds the
durability — outbox, saga, idempotency, caching — that makes this phase's gaps repairable.

Until then, the honest summary is this:

> Microservices are an organizational and operational trade, not an architectural upgrade. This lab pays
> the trade in full so that you can see the bill.

---

## Start Here

← [Phase 5 — Event-Driven Architecture](../05-event-driven/README.md) · [Lab Home](../README.md) · [Türkçe](README.tr.md)

**Next:** [Phase 7 — CQRS (implemented)](../07-cqrs/README.md).


