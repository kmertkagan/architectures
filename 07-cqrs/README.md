# Phase 7 - CQRS

> The same e-commerce order system, implemented a seventh time. This time the write model and the read
> model are different models, stored in two physically separate SQLite databases. A command changes the
> normalized write database; a projector then copies the consequences into denormalized read tables; a
> query never sees a write table. The public HTTP API is still exactly the same nineteen operations.

```text
Architecture:   CQRS with a single deployable and two databases
Write store:    sqlite:///./data/cqrs-write.db   (write_* tables)
Read store:     sqlite:///./data/cqrs-read.db    (read_* tables)
Bridge:         app/projections.py - the only module that imports both sides
Consistency:    synchronous projection after commit; stale reads are observable
Infrastructure: none beyond Python, FastAPI, SQLAlchemy, Pydantic and SQLite
Tests:          130 collected (123 test functions), all offline
```

Previous phase: [Phase 6 - Microservices](../06-microservices/README.md)  
Next phase: [Phase 8 - Advanced Patterns](../08-advanced-patterns/README.md)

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

The same business system as every other phase: customers, products, carts, checkout, simulated payments,
simulated e-mail notifications, stock control and order fulfilment status.

What changes in Phase 7 is **not** the feature list. It is the number of models:

| Side | Responsibility | Storage | Code |
|---|---|---|---|
| Write | Enforce invariants, reserve stock, charge, record the truth | `write_*` tables, normalized, foreign keys allowed | `app/write/` |
| Read | Answer GET requests with ready-to-serve shapes | `read_*` tables, denormalized, no relationships | `app/read/` |
| Projection | Translate committed write changes into read rows | Writes only to the read database | `app/projections.py` |

A single deployable owns both sides. That matters: this phase isolates **model separation**, not
distribution. Phase 6 already paid the price of network boundaries; Phase 7 deliberately keeps one
process so the only new trade-off is read/write divergence.

### The business capabilities, unchanged

- `POST /api/v1/customers` - create a customer (and, in this phase, an empty cart immediately);
- `PATCH /api/v1/customers/{id}` - change name, e-mail or phone with PATCH semantics;
- `POST/PATCH /api/v1/products...` - manage the catalog and stock;
- cart line add/update/remove;
- checkout with a simulated gateway (cards ending in `0002` are declined);
- order cancellation with refund and stock restoration;
- fulfilment status transitions `CONFIRMED -> SHIPPED -> DELIVERED`;
- notification reads for simulated e-mails.

### What is new in this phase

1. **Two databases, two declarative bases.** `WriteBase` and `ReadBase` are distinct classes.
   `create_all()` on one cannot create the other side's tables.
2. **Commands and queries are separate objects.** `CommandHandlers` and `QueryHandlers` share only the
   API-facing DTOs in `app/contracts.py`.
3. **Projection events.** Commands record `ProjectionEvent(aggregate, key)` values instead of writing
   read tables. The projector consumes them after the write commit.
4. **Fan-out.** A product change re-projects every cart that contains the product, because cart totals
   in the read model use the current price.
5. **Visible consistency window.** Set `PROJECTIONS_ENABLED=false`, write something, and the query side
   genuinely cannot see it until you run `python -m app.rebuild`.
6. **A dual-write failure mode.** If the projector fails after the write committed, the API returns
   `503 projection_error`. The write is durable; the read model is stale. That is intentional and tested.

### Scope boundaries

- one process, one HTTP edge, two SQLite files;
- no message broker, no outbox table, no saga log, no idempotency store;
- no Redis, no cache, no Alembic, no Docker, no Kubernetes;
- no shared application code with any other phase directory;
- the same nineteen operations and the same error envelope as Phases 1-6.

---

## 2. What Problem Does This Architecture / Pattern Solve?

A CRUD system uses one model for both writing and reading. That is fine until the two jobs start pulling
in opposite directions.

### Problem 1: the write model is shaped for invariants, not screens

The normalized write model has foreign keys, unique constraints and conditional updates. A checkout page
needs a cart with product names, line totals and a grand total. Serving that from the write model means
joins and repeated calculation on every request.

```python
# Write side: correct for a command, clumsy for a page.
SELECT c.id, ci.quantity, p.name, p.price_cents
FROM write_carts c
JOIN write_cart_items ci ON ci.cart_id = c.id
JOIN write_products p ON p.id = ci.product_id
WHERE c.customer_id = ?
# ...and then compute every line total in Python, again.
```

The read model stores the answer:

```python
# Read side: one row, one JSON column, one total.
SELECT items_json, total_cents FROM read_cart_views WHERE customer_id = ?
```

### Problem 2: one model cannot optimize two access patterns

Writes benefit from narrow rows, constraints and transactional updates. Reads benefit from wide rows,
precomputed values, indexes tuned for filters and no joins. A single table design is a compromise that
is rarely optimal for either.

### Problem 3: scaling is coupled

If reads outnumber writes 100 to 1, a CRUD service scales the write path to satisfy reads. With CQRS the
read store can be replaced, indexed or replicated without touching the invariant-bearing write model.
This lab does not actually scale anything, but the seam is real: `Application.queries()` and
`Application.commands()` receive different session factories.

### Problem 4: a "read" accidentally mutates state

In several simpler phases a GET creates a cart lazily. That is convenient, but it means a read has write
side effects and cannot be cached or replayed safely. Here `CreateCustomerCommand` creates the cart
eagerly, so `QueryHandlers.get_cart()` only reads.

### Problem 5: the schema leaks into the API

When controllers query tables directly, every schema change becomes an API change. In this phase the API
serializes DTOs from `app/contracts.py`. Both command results and query results produce the same
`CartRead`, `OrderRead` and `ProductRead` shapes, which is why the public contract stayed identical.

### The anti-pattern this phase exists to prevent

> A "CQRS" implementation where the command handler writes both databases and the query handler reads
> whichever table happens to be convenient. That is two tables, not CQRS. The boundaries must be
> enforced in code and by tests.

### What CQRS buys, concretely

- read shapes designed around screens, not around normalization;
- a single place where business invariants live;
- an explicit, inspectable consistency boundary;
- the ability to rebuild derived state from the source of truth;
- a natural place to later attach an outbox, a saga or a cache.

### What CQRS costs, concretely

- more types, more files, more tests;
- a consistency window and the bugs that come with it;
- projection code that must be kept correct when the write model changes;
- an operational recovery procedure (`python -m app.rebuild`);
- no free transaction across the two stores.

---

## 3. What Is the Architecture?

```mermaid
flowchart LR
    Client[HTTP client] --> API[FastAPI edge]
    API -->|POST PATCH DELETE| CS[CommandScope]
    API -->|GET| QS[QueryScope]
    CS --> CH[CommandHandlers]
    CH --> WM[(Write DB<br/>write_* tables)]
    CH -->|ProjectionEvent list| PR[Projector]
    WM -->|reload changed aggregates| PR
    PR --> RM[(Read DB<br/>read_* tables)]
    QS --> QH[QueryHandlers]
    QH --> RM
    API -.->|DTOs| Client
```

### The workflow in one sentence

A command changes the write database inside one transaction, records which aggregates changed, commits,
then the projector rewrites the corresponding read views; all GET requests read only those views.

### The rules

1. `app/write/` never imports `app/read/`.
2. `app/read/` never imports `app/write/`.
3. `app/projections.py` is the only production module that combines write models and read models.
4. A command handler never commits; `CommandScope.commit_and_project()` owns the write transaction.
5. A query handler never commits and never opens a write session.
6. The API edge serializes DTOs, never ORM rows.
7. Every projection must be derivable from the write model alone; that is what makes rebuild possible.

### What each part knows

| Part | Knows | Does not know |
|---|---|---|
| `CommandHandlers` | Write entities, repositories, events, payment port | Read tables, HTTP, query handlers |
| `QueryHandlers` | Read tables, DTOs | Write entities, commands, HTTP |
| `Projector` | Both write models and read tables | HTTP, FastAPI, business rules |
| `CommandScope` | Transaction boundary, projector, feature flag | HTTP status codes |
| Routers | DTOs, scopes | Tables, repositories, sessions |

### Deliberate simplifications

- The projector runs synchronously inside the request. It could be a background worker or a log tail;
  doing it inline keeps the lesson observable in one stack trace.
- Projection events are in-memory values, not a durable outbox. A process crash between commit and
  projection leaves a stale read model, and the test suite demonstrates that explicitly.
- The read store is SQLite rather than Elasticsearch or a materialized-view service. The shape of the
  boundary is the lesson, not the product.
- Rebuild drops and recreates the read schema. That is acceptable for a lab; production would use a
  shadow view and a swap.

### WHY / WHAT / HOW / WHEN

| Question | Answer |
|---|---|
| **Why** | One model cannot be both invariant-perfect and screen-shaped without compromising both. |
| **What** | Two models, two stores, one projector, one shared DTO vocabulary. |
| **How** | Commands emit aggregate keys; after commit the projector reloads those aggregates and rewrites read rows. |
| **When** | Read-heavy systems, complex listing/dashboard queries, independent read scaling, or when a read model must be rebuilt for other consumers. |

---

## 4. Architecture Diagram

### Deployment view

```mermaid
flowchart TB
    subgraph Process["One Python process - 07-cqrs"]
        HTTP["FastAPI /api/v1 + /health"]
        W["app/write/<br/>domain, repositories, commands, events"]
        P["app/projections.py<br/>the bridge"]
        R["app/read/<br/>models, queries"]
        K["app/shared/<br/>money, errors, clock, pagination"]
        HTTP --> W
        HTTP --> R
        W --> P
        P --> R
        K --- W
        K --- R
        K --- HTTP
    end
    WDB[("cqrs-write.db<br/>normalized")]
    RDB[("cqrs-read.db<br/>denormalized")]
    W --> WDB
    P --> WDB
    P --> RDB
    R --> RDB
```

### Write request sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant Route as Router
    participant Scope as CommandScope
    participant Cmd as CommandHandlers
    participant W as Write DB
    participant P as Projector
    participant R as Read DB

    C->>Route: POST /customers
    Route->>Scope: get_commands()
    Route->>Cmd: create_customer(...)
    Cmd->>W: INSERT customer + cart, flush
    Cmd-->>Route: CustomerView + recorded events
    Route->>Scope: commit_and_project()
    Scope->>W: COMMIT
    Scope->>P: apply(events)
    P->>W: reload changed aggregates
    P->>R: UPSERT read rows, COMMIT
    Route-->>C: 201 CustomerRead
```

### Read request sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant Route as Router
    participant Scope as QueryScope
    participant Q as QueryHandlers
    participant R as Read DB

    C->>Route: GET /customers/1/cart
    Route->>Scope: get_queries()
    Route->>Q: get_cart(1)
    Q->>R: SELECT read_customers, read_cart_views
    R-->>Q: rows
    Q-->>Route: CartView
    Route-->>C: 200 CartRead
    Note over Q,R: No write session is opened. No commit is issued.
```

### Projection fan-out

```mermaid
flowchart LR
    PE["PRODUCT event<br/>product 7 price changed"] --> PP["Project read_products"]
    PE --> OW["Query write_carts<br/>joined to write_cart_items"]
    OW --> C1["CART event customer 1"]
    OW --> C2["CART event customer 4"]
    C1 --> PC1["Recompute read_cart_views total"]
    C2 --> PC2["Recompute read_cart_views total"]
```

### Consistency timeline

```mermaid
sequenceDiagram
    participant W as Write DB
    participant P as Projector
    participant R as Read DB
    participant C as Client

    C->>W: command commits
    W-->>C: write is durable
    Note over C,R: A GET in this window can return the old view
    C->>R: GET (stale)
    R-->>C: old CartRead
    W->>P: events applied
    P->>R: read rows updated
    C->>R: GET (fresh)
    R-->>C: new CartRead
```

### Rebuild flow

```mermaid
flowchart TD
    A["python -m app.rebuild"] --> B["build_application(settings)"]
    B --> C["drop_read_schema(read_engine)"]
    C --> D["create_read_schema(read_engine)"]
    D --> E["collect_rebuild_events(write_factory)"]
    E --> F["Projector.apply(all events)"]
    F --> G["Read model matches write model again"]
```

### The bridge, visually

```mermaid
flowchart TD
    WC["write/domain.py"] --> CMD["write/commands.py"]
    WM["write/models.py"] --> REPO["write/repositories.py"]
    CMD --> REPO
    CMD --> EV["write/events.py"]
    EV --> PJ["projections.py"]
    REPO --> PJ
    PJ --> RM["read/models.py"]
    RM --> Q["read/queries.py"]
    Q --> API["api/routers/*"]
    CMD --> API
```

---

## 5. Folder Structure

```text
07-cqrs/
├── app/
│   ├── __init__.py
│   ├── main.py                    # create_app(), mounted routers, lifespan
│   ├── config.py                  # WRITE_DATABASE_URL, READ_DATABASE_URL, PROJECTIONS_ENABLED
│   ├── contracts.py               # enums and API-facing DTOs shared by both sides
│   ├── composition.py             # build_application, CommandScope, QueryScope, Application
│   ├── schema.py                  # independent create/drop for write and read schemas
│   ├── projections.py             # THE bridge: Projector, rebuild helpers
│   ├── rebuild.py                 # python -m app.rebuild
│   ├── shared/
│   │   ├── clock.py               # Clock port
│   │   ├── database.py            # UTC timestamp type, engine factory, parent-dir creation
│   │   ├── errors.py              # AppError family, including ProjectionError
│   │   ├── health.py              # HealthProbe port
│   │   ├── money.py               # Money and Email value objects
│   │   ├── pagination.py          # PageResult
│   │   └── updates.py             # UNSET sentinel for PATCH
│   ├── adapters/
│   │   ├── clock.py               # SystemClock
│   │   ├── health.py              # probes both database session factories
│   │   └── payments.py            # deterministic simulated gateway
│   ├── write/
│   │   ├── database.py            # WriteBase + register_models()
│   │   ├── domain.py              # Customer, Product, Cart, Order, Payment, Notification
│   │   ├── models.py              # write_* SQLAlchemy tables
│   │   ├── repositories.py        # load/save/flush; never commit
│   │   ├── commands.py            # CommandHandlers: every mutation
│   │   ├── events.py              # Aggregate and ProjectionEvent
│   │   ├── notifications.py       # pure e-mail composition
│   │   └── payments.py            # PaymentGateway port and PaymentResult
│   ├── read/
│   │   ├── database.py            # ReadBase + register_models()
│   │   ├── models.py              # read_* denormalized tables
│   │   └── queries.py             # QueryHandlers: every GET
│   └── api/
│       ├── dependencies.py        # get_commands, get_queries, get_application
│       ├── errors.py              # error envelope + handlers, including 503
│       ├── routers/               # customers, products, carts, orders, notifications, health
│       └── schemas/               # Pydantic request/response models
├── tests/
│   ├── conftest.py                # two in-memory engines, deterministic ports
│   ├── fakes.py                   # FakeClock, FakePaymentGateway, failing projector
│   ├── helpers.py                 # HTTP helpers shared with earlier phases
│   ├── api/                       # public-contract parity tests
│   ├── domain/                    # write-side domain units
│   ├── write/                     # command-handler tests
│   ├── read/                      # query-handler tests
│   ├── test_projections.py        # consistency, fan-out, 503, rebuild
│   ├── test_rebuild_cli.py        # fresh-checkout recovery regression
│   └── test_architecture.py       # boundary guards
├── .env.example
├── pytest.ini
└── requirements.txt
```

### Why the folders look like this

The directory names are the architecture. `app/write/` and `app/read/` are siblings, not layers of one
another. A developer looking for "where do I add a GET field?" has one obvious answer. A developer
looking for "where do I enforce stock?" also has one obvious answer. `app/projections.py` sits above
both because it is the only code allowed to know both.

---

## 6. Technologies Used

| Technology | Role in this phase |
|---|---|
| Python 3.12+ | Language; dataclasses for entities, DTOs and events |
| FastAPI | HTTP edge, dependency injection, OpenAPI generation |
| Pydantic / pydantic-settings | Request validation, response serialization, environment configuration |
| SQLAlchemy 2.x | ORM, two engines, two declarative bases, two metadata objects |
| SQLite | Two local files (and two in-memory engines in tests) |
| Pytest + TestClient | Offline unit, API, projection and architecture tests |
| Alembic | **Not used** - `create_all()` builds both schemas |
| RabbitMQ | **Not used** - projection is in-process |
| Redis | **Not used** - Phase 8 adds caching |
| Docker / Compose / Kubernetes | **Not used** - one process, two files |

### Technologies deliberately not present

- **A message broker.** A durable outbox and a worker are Phase 8 material. Here the projection event
  list lives only for the duration of one command scope.
- **A second framework for the read side.** Both sides use SQLAlchemy because the lesson is the model
  split, not polyglot persistence.
- **An ORM-level automatic sync.** No SQLAlchemy event listener writes read rows behind your back; the
  projection is visible code you can step through.

---

## 7. Why Did We Choose These Technologies?

### Why two declarative bases instead of one database with two schemas?

One base would make it too easy to add a foreign key from a read table to a write table, which would
silently re-couple the sides. Two bases make the boundary structural: `WriteBase.metadata.create_all()`
cannot create a single `read_*` table. Two engines make it physical: a query handler cannot even open a
write connection through its injected session.

### Why in-memory projection events instead of a broker?

Because the trade-off we want to teach is *write commits before read updates*, and that already happens
with an in-process projector. A broker would add delivery guarantees, ordering questions and a consumer
process. Phase 8 adds the durable version; Phase 7 keeps the failure mode visible and cheap.

### Why synchronous projection?

A background projector would hide the consistency window in a test suite. Running it inline lets one
test assert "the write committed but the read is stale" without sleeps or polling. It also makes the
`503 projection_error` path reachable with a fake projector.

### Why are cart totals recomputed from current prices?

The existing public API defines cart totals using the product's current price. If the projector copied a
price into the cart only when an item was added, a product price change would leave a stale total. The
projector therefore fans a `PRODUCT` event out to `CART` events for every cart containing that product.

### Why is the cart created eagerly?

Because the query side must never write. A lazily created cart would require `GET /cart` to mutate the
write database outside a command scope and would break the claim that reads are pure.

### Why `ProjectionError` maps to 503 and not 500?

A 500 suggests the write failed and the client may retry it. Here the write succeeded; retrying the
mutation could double-charge. A 503 says "the service is temporarily unable to give you a consistent
answer; retry the read later or run a rebuild."

### Alternatives considered

| Alternative | Why not here |
|---|---|
| One model, one database | That is Phases 1-6; it does not teach model separation. |
| CQRS plus event sourcing | Event sourcing changes what is stored; Phase 7 keeps state-stored write entities. Phase 8 compares them. |
| Materialized views in one database | Less code, but no independent read store and no explicit projector to reason about. |
| Asynchronous worker projection | Realistic, but hides the consistency window behind a queue. |
| Search engine as read store | Excellent in production, excessive for this lab. |
| `get_commands` committing in teardown | Starlette sends the response before dependency teardown, so a projection failure becomes an unhelpful "response already started" error. Routes call `commit_and_project()` while still executing. |

---

## 8. Important Concepts

### A command is a request to change state

`CommandHandlers` methods are imperative: `create_customer`, `set_product_stock`, `add_cart_item`,
`checkout`, `cancel_order`, `update_order_status`. They validate through the write domain, mutate
through repositories and return DTOs. They never ask the read database what happened.

### A query is a request for a read-made answer

`QueryHandlers` methods never call a repository. They select from `read_*` tables and build the same DTOs
a command returns. `get_cart()` performs a primary-key lookup and parses a JSON column instead of
joining three tables.

### Projection events are facts, not commands

```python
@dataclass(frozen=True, slots=True)
class ProjectionEvent:
    aggregate: Aggregate
    key: int
```

The event says "customer 7 changed", not "set customer 7's name to X". The projector reloads current
state. This makes duplicate events harmless (`seen` de-duplicates within a batch) and makes rebuild reuse
the same code path.

### Aggregate keys, not row versions

Customers, products, orders and notifications use their primary key. Carts are keyed by `customer_id`
because a customer has exactly one cart. There is no version column: this lab does not implement
concurrent projection of the same aggregate from two commands.

### The dual-write gap

```mermaid
sequenceDiagram
    participant Cmd as CommandScope
    participant W as Write DB
    participant P as Projector
    participant R as Read DB

    Cmd->>W: COMMIT (durable)
    Note over Cmd,W: From here on there is no rollback
    Cmd->>P: apply(events)
    P--xCmd: raises
    Cmd-->>API: ProjectionError -> 503
    Note over R: Still shows the old state
    API->>Ops: run `python -m app.rebuild`
    Ops->>R: drop, recreate, replay from write DB
```

This is the honest picture. An outbox in Phase 8 closes the gap by making the event part of the same
transaction as the write.

### Rebuild is a first-class operation

`python -m app.rebuild` drops the read schema, recreates it, collects every write aggregate and reruns
the projector. It is idempotent. Because it exists, the read database is disposable: losing it is an
inconvenience, not data loss.

### WHY / WHAT / HOW / WHEN in this phase

| Question | Answer |
|---|---|
| **Why** separate handlers? | So a read can be optimized and scaled without touching invariant code. |
| **What** is the source of truth? | Only the write database. Every `read_*` row is derived. |
| **How** is the read model kept honest? | Events after commit, plus a rebuild tool and architecture guards. |
| **When** is the read model allowed to be wrong? | Briefly, in the window between commit and projection, or until a rebuild repairs a failure. |

---

## 9. How Does a Request Travel Through the Application?

### The HTTP pipeline

```mermaid
flowchart TD
    A["Request"] --> B["FastAPI routing + Pydantic validation"]
    B --> C{"Method"}
    C -->|GET| D["get_queries() -> QueryScope"]
    C -->|POST PATCH DELETE| E["get_commands() -> CommandScope"]
    D --> F["QueryHandlers -> read_* tables"]
    E --> G["CommandHandlers -> write_* tables"]
    G --> H["scope.commit_and_project()"]
    H --> I{"Projection OK?"}
    I -->|yes| J["DTO -> JSON 2xx"]
    I -->|no| K["ProjectionError -> 503"]
    F --> J
    B -->|invalid payload| L["422 unified error envelope"]
```

### A read request: `GET /api/v1/customers/1/cart`

1. `get_queries()` opens a read-only `Session`.
2. `QueryHandlers.get_cart(1)` checks `read_customers` for existence.
3. It selects `read_cart_views` by primary key `customer_id`.
4. `items_json` is parsed into `CartItemView` objects.
5. `CartRead.from_view()` converts cents to `Decimal` strings.
6. The session closes without a commit.

### A write request: `POST /api/v1/customers/1/cart/items`

1. `get_commands()` opens a write `Session`.
2. `add_cart_item()` loads the customer, cart and product from write tables.
3. Domain rules check availability and aggregate stock.
4. `CartRepository.save()` diffs the item collection and flushes.
5. A `CART` event is recorded.
6. The route calls `scope.commit_and_project()`.
7. The projector rewrites `read_cart_views`.

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    participant C as Client
    participant H as CommandHandlers
    participant W as Write DB
    participant G as Payment gateway
    participant P as Projector
    participant R as Read DB

    C->>H: checkout(customer_id, card)
    H->>W: load cart + products
    H->>W: INSERT order with frozen price snapshots
    H->>W: conditional UPDATE stock for each line
    H->>W: INSERT pending payment
    H->>G: charge(total, card)
    alt approved
        G-->>H: SUCCESS + reference
        H->>W: payment SUCCESS, order CONFIRMED, clear cart
        H->>W: INSERT ORDER_CREATED notification
    else declined
        G-->>H: card_declined
        H->>W: payment FAILED, order PAYMENT_FAILED
        H->>W: release stock, keep cart, no notification
    end
    H-->>C: CheckoutResult
    C->>W: COMMIT via commit_and_project()
    W->>P: events
    P->>R: product, cart, order and notification views
```

Why the order row is inserted before the charge: a declined payment still produces a durable
`PAYMENT_FAILED` order, so the client can inspect what happened. Stock is released in the same write
transaction, and the cart is kept so the shopper can try another card.

### Cancellation

`cancel_order()` loads the order, checks that it is `CONFIRMED`, performs a conditional status update,
restores stock for every line, refunds through the gateway, writes an `ORDER_CANCELLED` notification and
records `ORDER`, `PRODUCT` and `NOTIFICATION` events.

### Listing orders

`GET /customers/{id}/orders` reads `read_order_views` ordered by created time, filters by a stored string
status, and parses `items_json`. No join to products is needed because order lines are immutable
snapshots.

---

## 10. Step-by-Step Workflow

### Application startup

```python
# app/main.py (excerpt)
def create_app(*, application=None, init_database_on_startup=True) -> FastAPI:
    core = application or build_application(get_settings())

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if init_database_on_startup:
            core.initialize()  # creates BOTH schemas, independently
        yield
    ...
```

`build_application()` creates two engines from the two settings URLs, two session factories, one
projector, one dual-database health probe and the two handler groups. Tests inject two in-memory engines
instead.

### Happy-path checkout, step by step

1. Create customer -> write `write_customers` and `write_carts`; read side gets customer and empty cart.
2. Create product -> write `write_products`; read side gets `read_products`.
3. Add item -> write `write_cart_items`; read cart view gets a JSON line and a computed total.
4. Checkout -> write order, items, payment, stock decrement, cart clear and notification.
5. Projection -> `read_order_views`, `read_notifications`, refreshed product and cart views.
6. GET order -> the projected snapshot, with the original price even if the catalog changes later.

### Declined payment

```mermaid
flowchart TD
    A["checkout with card ending 0002"] --> B["Order PENDING"]
    B --> C["Reserve stock"]
    C --> D["Payment FAILED"]
    D --> E["Order PAYMENT_FAILED"]
    E --> F["Release stock"]
    F --> G["Keep cart"]
    G --> H["Commit + project"]
    H --> I["402 payment_declined"]
    I --> J["No ORDER_CREATED notification"]
```

The important property: `402` is returned as a value from the command, not as an exception, because the
write transaction must commit the failed payment and order.

### Stock race

Two shoppers filling carts is safe because `reserve_stock()` uses a conditional `UPDATE ... WHERE
stock_quantity >= :quantity`. The row count decides the winner. If a reservation fails, the command
raises `ConflictError`, the dependency rolls back the write and no projection runs.

### Stale-read experiment

```bash
# .env
PROJECTIONS_ENABLED=false
```

Create a customer, then immediately `GET /api/v1/customers/{id}`: the read database returns 404. The write
row exists. Re-enable projections and run `python -m app.rebuild`; the customer appears.

### Projection failure experiment

Inject a projector that raises (the test suite does this with `FailingProjector`):

```text
POST /customers  ->  503 { "error": { "code": "projection_error", ... } }
write_customers  ->  1 row
read_customers   ->  0 rows
python -m app.rebuild  ->  both sides agree again
```

### Status transitions

Only `CONFIRMED -> SHIPPED` and `SHIPPED -> DELIVERED` are legal. Cancellation is a separate command
with side effects, not a generic status edit. The write domain owns these rules; the read model simply
displays the resulting status.

---

## 11. Explanation of Important Code Files

### `app/composition.py` - the transaction boundary

```python
def commit_and_project(self) -> None:
    self.session.commit()
    events = self.commands.take_events()
    if self.projections_enabled and events:
        try:
            self.projector.apply(events)
        except Exception as exc:
            raise ProjectionError(
                "Write committed but the read model could not be updated",
                details={"reason": "projection_failed", "events": len(events)},
            ) from exc
```

Read the order of those lines carefully. It is the whole consistency story of Phase 7.

### `app/projections.py` - the bridge and the fan-out

```python
elif event.aggregate is Aggregate.PRODUCT:
    self._project_product(write, read, event.key)
    for customer_id in self._cart_owners(write, event.key):
        queue.append(ProjectionEvent(Aggregate.CART, customer_id))
```

A price change is not just a product row update. It changes every cart total that uses the product.

### `app/write/commands.py` - the invariant owner

```python
for line in lines:
    if not self.products.reserve_stock(line.product_id, line.quantity):
        raise ConflictError(...)
```

The pre-check in `_checkout_lines()` gives a friendly error message; the conditional update is the actual
guarantee. Never confuse the two.

### `app/read/queries.py` - the screen-shaped reader

```python
def get_cart(self, customer_id: int) -> CartView:
    self._require_customer(customer_id)
    row = self.session.get(ReadCartViewModel, customer_id)
    ...
    return CartView(items=_parse_items(row.items_json, CartItemView), ...)
```

One primary-key lookup, one JSON parse, no joins.

### `app/api/dependencies.py` - two scopes, one edge

```python
def get_commands(...) -> Iterator[CommandScope]:
    scope = application.commands()
    try:
        yield scope
    except Exception:
        scope.rollback()
        raise
    finally:
        scope.close()
```

The router calls `scope.commit_and_project()` before returning, so projection errors are ordinary
endpoint exceptions that the error handler can map to 503.

### `app/schema.py` - independent schemas

```python
def create_schemas(write_engine: Engine, read_engine: Engine) -> None:
    create_write_schema(write_engine)
    create_read_schema(read_engine)
```

Each side registers its own models; this module never imports a model class directly.

### `app/rebuild.py` - the repair tool

A ten-line wrapper around `Application.rebuild_read_model()`. It exists as a CLI entry point and as a
statement of ownership: the read model is derived data.

### `tests/test_rebuild_cli.py` - the recovery regression

This test sets temporary database URLs, clears the cached settings, calls `app.rebuild.main()` and checks
that both prefixed schema sets were created. It is the guard against a rebuild tool that only works after
the API has already initialized the databases.

### `tests/test_architecture.py` - the boundary guards

The tests parse imports with `ast` and inspect both metadata objects. They fail if:
- either side imports the other;
- a module other than the projector combines write and read persistence;
- a GET receives a command scope or a mutation receives a query scope;
- a mutation route forgets to commit and project;
- a handler calls `commit()` directly;
- a `read_*` table gains a foreign key.

### Where to look first

1. `app/composition.py` for the transaction boundary.
2. `app/projections.py` for consistency.
3. `app/write/commands.py` and `app/read/queries.py` for the split.
4. `tests/test_projections.py` for the failure modes.

---

## 12. Database Design

### Two databases, two metadata objects

```mermaid
erDiagram
    WRITE_CUSTOMERS ||--o| WRITE_CARTS : has
    WRITE_CUSTOMERS ||--o{ WRITE_ORDERS : places
    WRITE_CUSTOMERS ||--o{ WRITE_NOTIFICATIONS : receives
    WRITE_CARTS ||--o{ WRITE_CART_ITEMS : contains
    WRITE_PRODUCTS ||--o{ WRITE_CART_ITEMS : referenced_by
    WRITE_ORDERS ||--o{ WRITE_ORDER_ITEMS : contains
    WRITE_ORDERS ||--o| WRITE_PAYMENTS : has

    READ_CUSTOMERS {
        int id PK
    }
    READ_PRODUCTS {
        int id PK
        int price_cents
        int stock_quantity
    }
    READ_CART_VIEWS {
        int customer_id PK
        text items_json
        int total_cents
    }
    READ_ORDER_VIEWS {
        int id PK
        text items_json
        text payment_status
    }
    READ_NOTIFICATIONS {
        int id PK
        int customer_id
    }
```

### Write tables (`cqrs-write.db`)

| Table | Purpose | Notable constraints |
|---|---|---|
| `write_customers` | source of truth for customers | unique lowercase `email` |
| `write_products` | source of truth for catalog | `price_cents > 0`, `stock_quantity >= 0` |
| `write_carts` | one cart per customer | unique `customer_id`, FK to customer |
| `write_cart_items` | cart lines | unique `(cart_id, product_id)`, `quantity > 0` |
| `write_orders` | order headers and status | FK to customer, indexed by customer/created |
| `write_order_items` | frozen name and price snapshots | positive price and quantity |
| `write_payments` | one payment per order | unique `order_id`, amount > 0 |
| `write_notifications` | simulated e-mail records | FK customer, nullable FK order |

Stock is a plain integer. Conditional updates prevent overselling; no reservation ledger is needed for
this lab.

### Read tables (`cqrs-read.db`)

| Table | Purpose | Shape |
|---|---|---|
| `read_customers` | customer GETs | flat copy of projected customer columns |
| `read_products` | product GETs and list filters | flat copy with index on `name` |
| `read_cart_views` | cart GETs | `items_json`, `item_count`, precomputed `total_cents` |
| `read_order_views` | order GET and list | `items_json` plus flat payment columns |
| `read_notifications` | notification list | flat row, indexed by customer and time |

There are deliberately **no foreign keys and no relationships** on the read side. A read row is a
cached answer, not an invariant enforcement point.

### Why order lines copy the price

If a product price changes after checkout, a historical order must not change. The write model snapshots
name and unit price into `write_order_items`, and the projector copies those snapshots into
`items_json`. The cart is the opposite: it deliberately uses current prices, hence the fan-out.

### Money and timestamps

Money is stored as integer cents everywhere. `Money.from_amount()` rejects more than two decimal places,
and `UTCDateTime` stores naive UTC in SQLite but always returns timezone-aware UTC to Python. API JSON
shows strings such as `"129.90"`.

### Migrations

None. `create_all()` builds each schema at startup; `rebuild_read_model()` drops and recreates only the
read schema. Alembic would belong to a phase where schema evolution is the lesson.

---

## 13. API Endpoints and Example Requests

The public surface is unchanged: 19 operations across 14 paths.

| Method | Path | Scope | Meaning |
|---|---|---|---|
| POST | `/api/v1/customers` | command | create customer and empty cart |
| GET | `/api/v1/customers/{id}` | query | read customer from read DB |
| PATCH | `/api/v1/customers/{id}` | command | partial update |
| POST | `/api/v1/products` | command | create product |
| GET | `/api/v1/products` | query | paginated list, `search`, `is_active` |
| GET | `/api/v1/products/{id}` | query | read product |
| PATCH | `/api/v1/products/{id}` | command | partial update |
| PATCH | `/api/v1/products/{id}/stock` | command | set absolute stock |
| GET | `/api/v1/customers/{id}/cart` | query | projected cart with totals |
| POST | `/api/v1/customers/{id}/cart/items` | command | add or merge a line |
| PATCH | `/api/v1/customers/{id}/cart/items/{product_id}` | command | set line quantity |
| DELETE | `/api/v1/customers/{id}/cart/items/{product_id}` | command | remove line |
| POST | `/api/v1/customers/{id}/orders` | command | checkout; 402 on decline |
| GET | `/api/v1/customers/{id}/orders` | query | projected order list, `status` filter |
| GET | `/api/v1/orders/{id}` | query | projected order |
| POST | `/api/v1/orders/{id}/cancel` | command | cancel, refund, restore stock |
| PATCH | `/api/v1/orders/{id}/status` | command | fulfilment transition |
| GET | `/api/v1/customers/{id}/notifications` | query | projected notification list |
| GET | `/health` | probe | checks both databases |

### Example flow (bash / curl)

```bash
# 1. Create a customer (the empty cart is projected too)
curl -s -X POST localhost:8000/api/v1/customers \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada Lovelace","email":"ada@example.com"}'

# 2. Create a product
curl -s -X POST localhost:8000/api/v1/products \
  -H 'Content-Type: application/json' \
  -d '{"name":"Mechanical Keyboard","price":"129.90","stock_quantity":10}'

# 3. Add two units
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items \
  -H 'Content-Type: application/json' \
  -d '{"product_id":1,"quantity":2}'

# 4. Read the cart from the READ database
curl -s localhost:8000/api/v1/customers/1/cart

# 5. Check out
curl -s -X POST localhost:8000/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Read the simulated e-mail from the READ database
curl -s localhost:8000/api/v1/customers/1/notifications

# 7. Demonstrate a decline (stock is released, cart is kept)
curl -s -i -X POST localhost:8000/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 8. Repair a stale read model
cd 07-cqrs && .venv/Scripts/python.exe -m app.rebuild
```

### Filter parameters

- `GET /products`: `limit` (1-100), `offset`, `search` (case-insensitive name substring), `is_active`;
- `GET /customers/{id}/orders`: `limit`, `offset`, `status`;
- `GET /customers/{id}/notifications`: `limit`, `offset`.

All list responses use the same envelope: `items`, `total`, `limit`, `offset`.

---

## 14. Example Responses

### `201 Created` - customer

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": null,
  "created_at": "2026-01-01T12:00:00Z",
  "updated_at": "2026-01-01T12:00:00Z"
}
```

### `200 OK` - projected cart with a line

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
  "created_at": "2026-01-01T12:00:00Z",
  "updated_at": "2026-01-01T12:00:30Z"
}
```

### `201 Created` - confirmed order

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
    "provider_reference": "SIM-FAKE-0001",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-01T12:01:00Z"
  },
  "created_at": "2026-01-01T12:01:00Z",
  "updated_at": "2026-01-01T12:01:00Z",
  "cancelled_at": null
}
```

### `402 Payment Required` - declined payment

```json
{
  "error": {
    "code": "payment_declined",
    "message": "Payment was declined",
    "details": { "order_id": 2, "reason": "card_declined" }
  }
}
```

### `503 Service Unavailable` - projection failed

```json
{
  "error": {
    "code": "projection_error",
    "message": "Write committed but the read model could not be updated",
    "details": { "reason": "projection_failed", "events": 2, "error": "read database unavailable" }
  }
}
```

### `200 OK` - health

```json
{
  "status": "ok",
  "database": "ok",
  "read_database": "ok",
  "environment": "development"
}
```

### `404 Not Found` - missing projected customer

```json
{
  "error": {
    "code": "not_found",
    "message": "Customer 999 was not found",
    "details": { "resource": "customer", "id": 999 }
  }
}
```

---

## 15. Error Handling

### One envelope across both sides

Every expected failure is an `AppError` subclass from `app/shared/errors.py`. `app/api/errors.py` maps it
to one JSON shape. The application never imports FastAPI.

| Error | HTTP | Meaning |
|---|---|---|
| `NotFoundError` | 404 | Resource absent **from the side answering** |
| `ConflictError` | 409 | Duplicate e-mail, empty cart, insufficient stock, concurrent update |
| `BusinessRuleViolation` | 409 | Invalid domain transition or cart state |
| `ValidationError` | 422 | Value object rejected a value |
| `RequestValidationError` | 422 | Pydantic rejected the payload |
| `IntegrityError` | 409 | Database constraint won a race |
| `ProjectionError` | 503 | Write committed, read model stale |
| decline | 402 | Checkout returned `CheckoutResult(declined=True)` |

### A 404 can be a consistency signal

`QueryHandlers` checks for customers in `read_customers`. If projections are disabled, a customer that
exists in the write database legitimately produces 404 on GET. That is not a bug in the read side: it
cannot answer about state it has not seen.

### Why a decline is a value

The declined checkout must commit a `PAYMENT_FAILED` order and payment. Raising an exception would roll
them back. The command returns `CheckoutResult(order=..., declined=True, reason=...)`, the router commits,
and only then maps the value to a 402 response.

### Why projection failure is not a rollback

By the time the projector runs, `session.commit()` has returned. Wrapping the projector call in a
`ProjectionError` is the only honest response. The details include the event count and the underlying
message so an operator can decide between retry and rebuild.

### PATCH semantics

The `UNSET` sentinel distinguishes "not sent" from "sent as null". API schemas inspect
`model_fields_set`; only fields the client actually sent reach the command. An empty PATCH is a 422.

### What the error tests pin

- duplicate e-mail -> 409 with `reason=email_already_exists`;
- missing items -> 404;
- insufficient stock -> 409 with available quantity;
- invalid status transition -> 409 with allowed statuses;
- projection failure -> 503 with `projection_error`;
- unknown routes -> the same `{"error": ...}` envelope as business failures.

---

## 16. Testing Strategy

### Two databases means two things to test

A test must prove both that commands changed the write model and that queries see the projected result.
A third layer proves the boundaries still exist.

```mermaid
flowchart TB
    L1["Domain units<br/>entities, value objects, status rules"]
    L2["Command tests<br/>events, rollback, write invariants"]
    L3["Query tests<br/>read shapes, pagination, 404s"]
    L4["API parity tests<br/>19 operations, error envelope"]
    L5["Projection and rebuild tests<br/>stale reads, fan-out, 503, recovery"]
    L6["Architecture guards<br/>imports, scopes, commits, metadata"]
    L1 --> L2 --> L3 --> L4 --> L5 --> L6
```

### The numbers

| Metric | Value |
|---|---|
| Test functions | 123 |
| Collected tests (parametrization included) | 130 |
| Test files (including helpers) | 25 |
| Test lines | 2,415 |
| Test lines (non-blank) | 1,846 |
| Production Python files | 51 |
| Production Python lines | 4,401 |
| Production lines (non-blank) | 3,619 |
| Public API operations | 19 |

### Layers

1. **Domain** (`tests/domain/`): money, e-mail, cart aggregation, product invariants, order state rules,
   payment state machine. No I/O.
2. **Commands** (`tests/write/`): every handler, emitted events, `take_events()` draining, rollback,
   decline committing a failed order, refund and stock restoration.
3. **Queries** (`tests/read/`): projected DTOs, JSON item parsing, list filters, totals before pagination.
4. **API** (`tests/api/`): the Phase 5 API tests reused unchanged. If a route disappears or a status code
   changes, these fail. The OpenAPI test pins exactly nineteen operations.
5. **Projections** (`tests/test_projections.py`): fan-out to carts, de-duplication, deletes for missing
   write rows, stale reads with `PROJECTIONS_ENABLED=false`, idempotent rebuild, dropped read schema
   recovery and `503 projection_error` with a failing projector. A separate CLI regression
   (`tests/test_rebuild_cli.py`) runs `python -m app.rebuild` against fresh temporary database files,
   proving that recovery works before the API has ever started.
6. **Architecture** (`tests/test_architecture.py`): AST and metadata checks described in section 11.

### Fixtures

`tests/conftest.py` builds two separate in-memory SQLite engines with `StaticPool`:

```python
@pytest.fixture()
def write_engine() -> Iterator[Engine]:
    engine = build_engine("sqlite://", poolclass=StaticPool)
    create_write_schema(engine)
    ...

@pytest.fixture()
def read_engine() -> Iterator[Engine]:
    engine = build_engine("sqlite://", poolclass=StaticPool)
    create_read_schema(engine)
    ...
```

Using two engines, rather than two schemas in one engine, makes an accidental cross-side query
impossible in tests.

### Running the suite

```powershell
cd 07-cqrs
.\.venv\Scripts\python.exe -m pytest -q
```

Expected:

```text
130 passed, 1 warning in ~9s
```

The warning is Starlette's `httpx2` deprecation notice from the installed test client. It is harmless
and appears in the other phases too.

### What is deliberately not tested

- real RabbitMQ, Redis, HTTP between services, Docker or concurrency beyond conditional SQL updates;
- a durable outbox (Phase 8);
- performance or load; the fan-out query is intentionally simple.

---

## 17. How to Run Locally

### Prerequisites

- Python 3.12 or newer (the lab was verified on 3.14);
- no broker, no Redis, no Docker.

### Install

```powershell
cd 07-cqrs
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Start

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

The first start creates `data/cqrs-write.db` and `data/cqrs-read.db`. Open `http://localhost:8000/docs`.

### Configuration

Copy `.env.example` to `.env` if you want to change defaults:

```dotenv
WRITE_DATABASE_URL=sqlite:///./data/cqrs-write.db
READ_DATABASE_URL=sqlite:///./data/cqrs-read.db
PROJECTIONS_ENABLED=true
ENVIRONMENT=development
LOG_LEVEL=INFO
```

### Your first five minutes

```bash
curl -s localhost:8000/health
curl -s -X POST localhost:8000/api/v1/customers -H 'Content-Type: application/json' -d '{"name":"Ada Lovelace","email":"ada@example.com"}'
curl -s -X POST localhost:8000/api/v1/products -H 'Content-Type: application/json' -d '{"name":"Mouse","price":"19.99","stock_quantity":5}'
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H 'Content-Type: application/json' -d '{"product_id":1,"quantity":1}'
curl -s localhost:8000/api/v1/customers/1/cart
```

### The stale-read experiment

1. Set `PROJECTIONS_ENABLED=false` in `.env`.
2. Restart the server and create another customer.
3. `GET /api/v1/customers/{id}` returns 404. Look at `data/cqrs-write.db` to see the row exists.
4. Restore `true`, restart, and run `python -m app.rebuild`.
5. The same GET now returns 200.

### The rebuild command

```powershell
.\.venv\Scripts\python.exe -m app.rebuild
```

Output names both databases and the number of write aggregates replayed. The tool initializes missing
schemas first, so it also works before the API has ever been started.

### Troubleshooting

| Symptom | Likely cause |
|---|---|
| `read_*` tables missing | Startup did not run, or you dropped them; restart or rebuild. |
| GET returns 404 right after POST | Projections disabled or failed; check `/health` and run rebuild. |
| `503 projection_error` | Projector failed after commit; the write is safe. Do not retry the mutation. |
| 409 on checkout | Stock was taken by another request; check the read product view. |
| Database files not created | Relative SQLite paths are resolved from the phase directory. |

---

## 18. Common Mistakes

### 1. Calling two tables "CQRS"

If commands write both databases and queries read whatever is handy, you have duplication, not CQRS.
The import guards and scope split exist to prevent that.

### 2. Letting a query write

A lazily created cart is the classic slip. Create the cart in `CreateCustomerCommand` so GET stays pure.

### 3. Treating the projector as optional cleanup

The read model is a product surface. If projection fails, users see stale data. That is why the API
returns 503 instead of quietly ignoring the failure.

### 4. Retrying the whole mutation after a 503

The write already committed. Retry the read, or run a rebuild. Repeating checkout could charge twice.

### 5. Copying a product price into a cart forever

Cart totals in this API use current prices. Product events must fan out to affected carts. Order lines,
in contrast, are snapshots and must never change.

### 6. Putting foreign keys on read tables

Read rows are cached answers. Foreign keys would couple the disposable store to the source of truth and
prevent independent evolution.

### 7. Using one `DeclarativeBase` for both sides

It invites cross-side relationships. This lab keeps `WriteBase` and `ReadBase` separate on purpose.

### 8. Forgetting that rebuild must be idempotent

Dropping and replaying must produce the same read model every time. A rebuild that appends instead of
replaces is a bug.

### 9. Assuming events are durable

The event list here lives in memory for one command scope. Phase 8 replaces it with an outbox. Until
then, a crash after commit leaves a stale read store.

### 10. Confusing CQRS with event sourcing

CQRS separates reads from writes. Event sourcing changes how writes are stored. This phase uses normal
state-stored entities.

### 11. Overusing projections

A two-field lookup table does not need a separate model. Apply CQRS where read complexity justifies it.

### 12. Testing only the write side

The most dangerous bug is a command that succeeds while the read side silently keeps the old value.
The projection tests exist for exactly that.

### 13. Ignoring the consistency window in the UI

Clients may need a spinner, a read-your-writes hint or a version token. Pretending the read is instantly
fresh is a product bug, not just a technical one.

### 14. Calling the in-process projector a message bus

There is no broker, no retry, no ordering guarantee across processes. Be precise in documentation and
in incident reviews.

---

## 19. Advantages

### Read shapes match screens

`GET /cart` is one row and one JSON parse. `GET /orders` needs no product join. The read model is
designed from the answer backwards.

### The invariant owner is unambiguous

Only the write model enforces stock, status and uniqueness. There is no temptation to "fix" a read row
to work around a display bug.

### Consistency is explicit

The commit-then-project order is visible in one method. Tests show exactly when a read can be stale and
what happens when projection fails.

### The read store is disposable

`python -m app.rebuild` recreates it. That is a powerful operational property: derived data can be
discarded, reshaped and replayed.

### Independent evolution

A new dashboard can add a `read_daily_sales` table and a new projection without changing one write
handler.

### A natural bridge to later phases

An outbox, a saga, idempotency keys and a Redis cache all have obvious insertion points once commands,
events and queries are already separated.

---

## 20. Disadvantages

### Two models to maintain

Every new field may need a write column, a read column, a projection assignment and DTO updates. The
phase has 51 production files for the same nineteen operations.

### Eventual consistency

After commit, before projection, a GET can return the old value. Some users find that unacceptable;
some products need explicit read-your-writes handling.

### The dual-write gap is real

The event list is not durable. A crash between commit and projection needs a rebuild, which is a manual
operation here.

### More failure modes

Projection errors, stale rows, fan-out mistakes and rebuild ordering all become things that can go wrong.

### More testing surface

Commands, queries and the bridge each need tests, on top of the unchanged API suite.

### No automatic read scaling in this lab

The seam exists, but one process and two local SQLite files do not demonstrate real independent scaling.
That would be a deployment exercise, not a code exercise.

### Overkill for simple CRUD

If reads are simple joins on a small dataset, CQRS is complexity without benefit.

---

## 21. When Should We Use This Architecture?

### Read-heavy workloads

When reads vastly outnumber writes, a read model optimized for those reads pays for the extra machinery.

### Complex query and dashboard requirements

Multiple filters, precomputed totals and cross-aggregate views are painful to derive from a normalized
write model on every request.

### A explicit consistency boundary is valuable

If the product can tolerate "the answer may be a moment old" and can show that clearly, CQRS fits.

### Independent read evolution

Several consumers need different shapes of the same data; each can get its own projection.

### Migration toward event sourcing or an outbox

CQRS introduces the vocabulary of commands, events and projections before the durability machinery of
Phase 8.

### A concrete checklist

- Can every read row be rebuilt from the write store?
- Do you have an operator who can run a rebuild?
- Have you decided what the API returns while the read model is stale?
- Are product-side effects (like cart totals) included in projection fan-out?
- Do your tests assert both sides, not just the command result?

---

## 22. When Should We NOT Use This Architecture?

### The system is small and the reads are simple

A single model with indexes is easier to understand, test and operate.

### Strong read-after-write consistency is required

If a user must see their write on the very next GET with no exceptions, a synchronous single-store model
is simpler. This lab narrows the window but cannot remove it.

### The team is not ready to operate derived data

Stale views, rebuilds and projection failures need monitoring and runbooks.

### The write model changes constantly

Every write change may require projection changes. In an early-stage domain that tax is high.

### You want event sourcing but call it CQRS

They solve different problems. Decide which one you need.

### You are adding it for the résumé

The extra model surface is real cost. It must buy something measurable.

### The honest summary

> CQRS is not a better CRUD. It is a different bet: pay for a second model and a projection pipeline so
> that reads can be shaped and scaled independently, then manage the consistency debt deliberately.

---

## 23. Comparison with Previous Implementations

### The same system, seven times

| # | Phase | Deployables | Databases | Tests | Main lesson |
|---:|---|---:|---:|---:|---|
| 1 | Layered | 1 | 1 | 87 | Technical layers |
| 2 | Clean | 1 | 1 | 118 | Dependency inversion |
| 3 | Hexagonal | 1 | 1 | 161 | Ports and adapters |
| 4 | Modular monolith | 1 | 1 | 138 | Enforced module contracts |
| 5 | Event-driven | 1 + worker | 1 | 159 | Asynchronous notification |
| 6 | Microservices | 6 | 5 | 111 | Independent deployables |
| 7 | CQRS | 1 | 2 | 130 | Separate read and write models |

Test counts are not rankings. They reflect how coverage is distributed, not quality.

### Measured size, Phase 6 versus Phase 7

| Metric | Phase 6 Microservices | Phase 7 CQRS |
|---|---:|---:|
| Application files | 86 | 51 |
| Application lines (total) | 6,691 | 4,401 |
| Application lines (non-blank) | 5,375 | 3,619 |
| Test files | 18 | 25 |
| Test lines (total) | 2,638 | 2,415 |
| Test lines (non-blank) | 2,079 | 1,846 |
| Tests (collected) | 111 | 130 |
| Databases | 5 | 2 |
| Deployables | 6 | 1 |

Phase 7 has fewer application files than Phase 6 because there is one deployable, but more test files
because consistency and boundaries need dedicated coverage.

### Layered vs Clean vs Hexagonal (recap)

Layered architecture groups code by technical role and lets upper layers depend on lower ones. Clean
architecture inverts dependencies so business rules do not import frameworks. Hexagonal architecture
expresses the same inversion as ports and adapters, making alternate drivers and adapters explicit.
Phase 7 keeps those lessons in the write side: `app/write/domain.py` is framework-free, and the payment
gateway is a port.

### Modular Monolith vs Microservices (recap)

A modular monolith enforces capability boundaries inside one process and one transaction. Microservices
turn those boundaries into network and data boundaries, gaining independent deployability at the cost of
distributed transactions. Phase 7 does not change this axis; it changes how each side models data.

### Synchronous vs asynchronous

| Aspect | Phases 1-6 synchronous write | Phase 7 sync projection | Phase 5 async notification |
|---|---|---|---|
| When does the caller see the result? | Immediately | Write immediately, read after projection | Immediately, e-mail later |
| Failure after commit | Rare in one store | Read stale, 503, rebuild | Event may be lost without outbox |
| Test determinism | High | High (projector inline) | Medium |
| Operational machinery | Little | One rebuild command | Broker and worker |

Phase 7 is synchronous *in code* but introduces eventual consistency *in semantics* because the read
store is updated after the write commit.

### Queue vs event bus (recap)

A queue delivers a work item to one consumer; an event bus broadcasts a fact to any number of
consumers. Projection events in this phase are closer to a bus vocabulary (facts about aggregates), but
they are delivered by a direct in-process call. Phase 8 can turn them into durable published events
without changing command handlers.

### CQRS vs CRUD

| Question | CRUD | CQRS (this phase) |
|---|---|---|
| Models | One | Write model + read model |
| Storage | One schema | Two schemas, two databases |
| Read path | Joins and computes on demand | Pre-shaped rows, no joins |
| Consistency | Single transaction | Commit, then project |
| Failure mode | Invalid state is rejected | Read may lag the write |
| Recovery | Rollback | Retry projection or rebuild |
| Best for | Straightforward CRUD | Complex reads, read-heavy traffic |

CQRS does not require event sourcing, a broker or microservices. This phase proves it with one process
and state-stored entities.

### CQRS vs Event Sourcing

CQRS separates **how you read** from **how you write**. Event sourcing changes **what you store**: the
write model becomes an append-only event stream and state is derived by folding events.

| Aspect | CQRS (Phase 7) | Event Sourcing |
|---|---|---|
| Source of truth | Current state in `write_*` tables | Append-only event log |
| Rebuild | Re-copy current state into read views | Replay the full event history |
| Historical questions | Answered by snapshots where stored | Answered natively |
| Complexity | Moderate | High (schema/version evolution) |
| Combination | Can be used alone | Often paired with CQRS |

They are independent: CQRS without event sourcing is this phase; event sourcing without CQRS is possible
too. Phase 8 explains the combination.

### Saga vs database transaction (recap)

A database transaction gives atomicity inside one store: rollback undoes everything. A saga coordinates
multiple steps with compensations because there is no shared rollback. Phase 7 keeps checkout in one
write transaction, so no saga is needed. Phase 8 introduces one because external effects and an outbox
cannot join that transaction.

### Outbox vs direct publishing (recap)

Direct publishing (or here, direct projection after commit) can fail after the write is durable. An
outbox writes the event in the same transaction as the state change and a worker publishes it later,
turning "did the event survive?" into a queryable fact. Phase 7 deliberately shows the gap; Phase 8
closes it.

### What actually improved over Phase 6

- one deployable and two databases instead of six deployables and five databases;
- reads are shaped for clients rather than assembled from normalized tables;
- a rebuildable read model with an explicit recovery command;
- consistency trade-offs made visible and testable.

### What got harder than Phase 6

- the write and read sides are different models, so changes may need two edits;
- staleness is now a normal state, not an exceptional one;
- a new class of failure (`ProjectionError`) must be explained to clients and operators.

### Honest conclusion

Phase 7 does not make the system "better" in the abstract. It makes a specific trade: accept a
consistency window in exchange for read models that are cheap to query and safe to reshape.

---

## 24. Advanced Learning Exercises

1. **Make projection asynchronous with a queue.** Replace `Projector.apply()` with a worker consuming
   events. Measure how the test suite changes when you must wait for the read model.
2. **Add a durable outbox.** Store events in a `write_outbox` table in the same transaction, then project
   from it. Prove that a crash after commit no longer loses the event.
3. **Add a projection checkpoint.** Store the last processed event ID in the read database; make
   projection resumable instead of starting from scratch.
4. **Add read-your-writes for one endpoint.** After checkout, let the client pass an expected version or
   order ID and block until the read view catches up.
5. **Add a new read view.** Create `read_daily_sales` with totals per day and a projection for it. Do not
   change any command handler.
6. **Break fan-out on purpose.** Remove the product-to-cart fan-out and watch the cart-total test fail.
   Restore it and explain the bug in one paragraph.
7. **Introduce a version column.** Add `version` to write aggregates and read rows; ignore projection
   events older than the current read version.
8. **Make rebuild online.** Build a new read schema beside the old one, populate it, then atomically swap
   names instead of dropping the live tables.
9. **Add caching in front of queries.** Put Redis (Phase 8) before `QueryHandlers`; define which events
   invalidate which keys.
10. **Compare CQRS with a materialized view.** Implement the same cart read using one SQL view in the
    write database and list the trade-offs.
11. **Test concurrent projection.** Fire two commands quickly and assert the final read model matches the
    final write model.
12. **Add a poison event.** Make one projection raise every time and design a dead-letter path.
13. **Measure the consistency window.** Instrument commit and projection timestamps and print the
    distribution over 1,000 commands.
14. **Split the read store.** Move `read_notifications` to a second engine and show which code changes.
15. **Argue against CQRS.** Write a short design note recommending Phase 4 for this system and name the
    evidence that would change your mind.
16. **Combine with event sourcing.** Store write aggregates as event streams and rebuild by folding
    events into both the write snapshot and the read views.
17. **Draw the failure table.** Before reading the tests, list every way the two stores can disagree;
    then check which ones this phase already covers.
18. **Add an API version.** Introduce `/api/v2/cart` with a richer read DTO while keeping `/api/v1` intact.

---

## Summary

Phase 7 changes the answer to a deceptively simple question: *what is the model for?*

```text
One model for commands and queries  ->  a write model for truth, a read model for screens
One database                        ->  two databases with different shapes
Joins on every GET                  ->  precomputed read rows
Rollback as the only recovery       ->  projection retry and rebuild
Implicit consistency                ->  an explicit, testable consistency window
```

It delivers:

```text
read shapes designed from the answer backwards
one unambiguous home for business invariants
an idempotent recovery command for derived data
a natural insertion point for the outbox and saga of Phase 8
the same nineteen public operations as every earlier phase
```

It also makes the bill visible:

```text
two models to maintain
a window where the read is behind the write
a 503 that means "write succeeded, read did not"
a rebuild command that operators must know about
```

> CQRS is not an upgrade to CRUD. It is a decision to pay for a second model so that reads can be
> shaped, evolved and scaled independently. Phase 7 shows the payment; Phase 8 starts paying down the
> durability debt with an outbox, idempotency, a saga and caching.

---

## Start Here

⬅️ [Phase 6 - Microservices](../06-microservices/README.md)  •  [Lab Home](../README.md)  •  [Türkçe](README.tr.md)

**Next:** [Phase 8 - Advanced Patterns](../08-advanced-patterns/README.md).
