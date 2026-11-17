# Phase 5 — Event-Driven Architecture

An educational **E-Commerce / Order Management API** built with **FastAPI, SQLAlchemy, Pydantic,
SQLite and RabbitMQ**.

This is the fifth implementation in the Software Architecture Learning Lab. Phase 4 proved that one
process can have four real business modules with enforceable contracts and one atomic request
transaction. Phase 5 keeps the same four modules and the same HTTP contract, then removes one part of
the workflow from that transaction:

> A successful checkout still writes the order and reserves stock atomically. The confirmation e-mail
> is no longer written by the checkout request. The ordering module publishes an `OrderPlaced`
> integration event after the database commit, and a consumer writes the notification in its own
> transaction.

That single change introduces the central trade-off of this phase:

```text
Before: one transaction          After: two transactions, one event
-----------------------          ----------------------------------
order + stock + notification     order + stock  --commit-->  event  -->  notification
all commit or all roll back      atomic today                eventually consistent
```

The default backend is an **in-memory event bus**, so tests and a laptop run with no infrastructure.
Setting `BROKER_BACKEND=rabbitmq` switches to a real broker through `pika` and `python -m app.worker`.

The API surface is intentionally identical to Phases 1–4: **19 operations on 14 paths**. A client
written for Phase 1 still works. The architecture behind the API is what changes.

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

These rules are deliberately identical to Phases 1–4. Keeping them identical is what makes the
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
| Integration-event vocabulary | `OrderPlaced` and `OrderCancelled` are shared facts, not module-internal objects. |
| `EventCollector` | A request records events while it works; the composition root publishes them after commit. |
| Publisher and subscriber ports | The application depends on an abstraction, not on `pika` or a test bus. |
| In-memory event bus | Deterministic default for tests and local runs with zero infrastructure. |
| RabbitMQ adapter | A real broker path with a durable topic exchange, durable queue and manual acknowledgements. |
| Notification consumer | The notifications module is now driven by events in its own transaction. |
| Standalone worker | `python -m app.worker` consumes events when `BROKER_BACKEND=rabbitmq`. |
| Post-commit publishing | The order transaction commits before any event is published. |
| Eventual consistency | The notification may appear after the checkout response; the API says so. |
| Messaging boundary tests | Modules may share event DTOs but never a broker adapter; only one file imports `pika`. |

### Scope boundaries

Deliberately absent:

- authentication and authorization,
- Docker / Compose / Kubernetes,
- a transactional outbox table (Phase 8),
- an idempotency store (Phase 8),
- retries, dead-letter queues and poison-message handling,
- publisher confirms, consumer groups and broker clustering,
- Kafka, Redis Streams or cloud messaging,
- a real payment or e-mail provider,
- distributed transactions or sagas (Phase 8),
- Alembic migrations (`create_all()` builds the schema),
- Redis, caching and read models.

These belong to later phases. This phase isolates one lesson: **a business transaction and a
notification delivery are two different consistency boundaries, and an event is the seam between
them.**

---

## 2. What Problem Does This Architecture / Pattern Solve?

Phase 4 had a genuine advantage: one request, one session, one commit. Checkout wrote the order,
reserved stock, recorded the payment and inserted the notification atomically. If anything failed,
everything rolled back. That is a strong guarantee and it is exactly what a monolith should exploit.

It is also a guarantee that stops being true the moment the notification becomes a separate concern.

### Problem 1: synchronous side effects lengthen the critical path

In Phase 4, the customer's checkout request waits for the notification row to be inserted. Today that
is one local `INSERT`. In a realistic system it would be an SMTP call, a push provider or a webhook.
Doing that inside the request means:

- the HTTP response is as slow as the slowest side effect;
- a third-party outage becomes a checkout outage;
- a retry can send the same e-mail twice;
- the database transaction stays open while the process talks to the network.

A database transaction should not contain network I/O if it can be avoided.

### Problem 2: the dual-write problem

The naive fix is tempting:

```python
self.orders.save(order)
self.session.commit()

requests.post("https://mail.example.com/send", json=payload)
```

There are now two writes that must both succeed: the database and the mail provider. If the process
dies between them, the order exists and the e-mail is lost. If the mail call is retried blindly, a
customer may receive the same e-mail twice. There is no shared transaction across the two systems.

This is the **dual-write problem**, and direct event publishing has the same shape:

```text
commit(order)  ->  process dies  ->  publish(event) never happens
```

Phase 5 deliberately accepts one half of this problem to make it visible. The order is durable before
the event is published; if publishing fails, the notification is lost. Phase 8's outbox closes the
gap by writing the event into the same database transaction as the business data.

### Problem 3: the consumer cannot evolve independently

If ordering imports `Notifications` and calls `send_order_created()` directly, the two modules are
compiled together. A new consumer — analytics, fraud detection, a warehouse projection — means editing
ordering. The producer knows every consumer, and every consumer's failure is the producer's failure.

An event reverses that dependency. Ordering states a fact: "this order was placed." It does not know
who listens. Notifications subscribes because it cares. A future consumer subscribes without touching
the ordering module.

### Problem 4: module boundaries are not process boundaries

Phase 4 made the modules real inside one process. But the calls between them are still synchronous
method calls on one SQLAlchemy session. Extraction to services would be a rewrite of every cross-module
call, not just a move.

An integration event is the shape that survives extraction. `OrderPlaced` already contains everything
the notification needs, serialized as JSON. Moving the consumer to another process changes the
transport, not the payload or the producer's code.

### Problem 5: asynchronous behavior needs a seam to be testable

If the service calls a broker directly, tests need a broker. If the service calls an SMTP server,
tests need a mail server. The code becomes untestable at exactly the point where failure handling
matters most.

Phase 5 introduces two small ports — `EventPublisher` and `EventSubscriber` — and an `EventCollector`
inside the request. The default adapter is deterministic and in-memory. The tests can therefore assert
both the success path and the failure path without installing RabbitMQ.

### The anti-pattern this phase exists to prevent

```python
# DO NOT DO THIS: publish while the database transaction is still open.
# A rollback leaves the broker holding an event for an order that never existed,
# and a broker outage turns a valid checkout into a failed one.
self.session.add(order)
self.channel.basic_publish(
    exchange="orders",
    routing_key="order.placed",
    body=json.dumps(payload),
)
self.session.commit()
```

The publish must happen **after** the commit, never before it:

```python
self.session.add(order)
self.session.commit()
self.channel.basic_publish(
    exchange="orders",
    routing_key="order.placed",
    body=json.dumps(payload),
)
```

Publishing after the commit is not a complete solution — it is the smallest honest one. It prevents
phantom events; it does not prevent lost events. That is why the outbox exists later.

### What the event-driven phase changes

| Concern | Phase 4 | Phase 5 |
|---|---|---|
| Notification trigger | Direct contract call | `OrderPlaced` integration event |
| Notification transaction | Same as the order | Its own transaction |
| Business atomicity | Order, stock, payment, notification | Order, stock, payment only |
| Notification timing | Before the response | After the commit, possibly later |
| Ordering's dependency | `Notifications` contract | Shared event vocabulary |
| Consumer knowledge | Compile-time method call | Runtime subscription |
| Failure mode | Everything rolls back | Order survives; notification may be lost |
| Broker requirement | None | Optional (memory by default, RabbitMQ for real) |
| New test surface | Contract behavior | Event envelope, routing, commit order, failure |
| Extraction readiness | Contracts aligned | Contracts plus message payloads aligned |

The point is not that Phase 4 was wrong. Phase 4's atomicity was the correct default. Phase 5 shows
what it costs to give part of it up, and why a system does that on purpose.

---

## 3. What Is the Architecture?

Phase 5 is still **one API process with four business modules**. It adds a messaging layer and an
optional worker process. The modules do not become services; only the notification delivery becomes
asynchronous.

### The shape

| Part | Contains | May depend on |
|---|---|---|
| **HTTP edge** (`app/api`) | Routers, Pydantic schemas, error mapping, `get_scope` | Module contracts, shared kernel, composition types |
| **Module contract** | Protocol, frozen snapshots, public enums | Shared kernel and the standard library |
| **Module service** | Contract implementation, orchestration, event collection | Its own domain/repository, other modules' contracts, `app.messaging.events` |
| **Module domain** | Entities, value objects, rules | Shared kernel and its own contract vocabulary |
| **Module repository** | SQLAlchemy queries, mapping, `flush()` | Its own domain and models |
| **Module models** | Table definitions for that module only | Shared `Base` and timestamp helpers |
| **Event vocabulary** (`app/messaging/events.py`) | `OrderPlaced`, `OrderCancelled`, `EventCollector`, JSON conversion | Standard library only |
| **Broker ports** (`app/messaging/broker.py`) | `EventPublisher`, `EventSubscriber`, `EventPublishError` | Event vocabulary and the standard library |
| **Memory adapter** (`app/messaging/memory.py`) | Synchronous publish/subscribe bus | Broker ports |
| **RabbitMQ adapter** (`app/messaging/rabbitmq.py`) | `pika` publisher and blocking consumer | Broker ports, configuration, `pika` |
| **Notification consumer** (`app/adapters/notification_events.py`) | Event-to-module bridge with its own session | Event vocabulary, notifications module |
| **Worker** (`app/worker.py`) | Standalone RabbitMQ consume loop | Consumer adapter, composition root, RabbitMQ adapter |
| **Shared kernel** (`app/shared`) | `Money`, `Email`, errors, clock, `PageResult`, `UNSET`, `Base` | Standard library and SQLAlchemy primitives only |
| **Composition root** (`app/composition.py`) | `Application`, `AppScope`, module wiring, post-commit publishing | Every module; the only place that knows all concrete services |

### The event flow in one sentence

The ordering service records `OrderPlaced` in an `EventCollector`; `get_scope` commits the order and
stock; `AppScope.commit` then drains the collector and hands each event to the configured publisher;
the in-memory bus calls the notification consumer immediately, while RabbitMQ delivers it to
`app.worker`; the consumer opens a **fresh session**, writes the notification, commits, and only then
acknowledges the message.

### The rules

1. **Commit the business data first.** No event is published before the transaction commits.
2. **A service records facts; it never talks to a broker.** Ordering only appends to `EventCollector`.
3. **Events are frozen, serializable facts.** They are named in the past tense and contain everything
   a consumer needs.
4. **The consumer owns its transaction.** It opens its own session and commits after writing.
5. **Modules may import only `app.messaging.events`.** They may not import a broker adapter.
6. **Only the RabbitMQ adapter imports `pika`.**
7. **The business write remains atomic.** Order, stock and payment still share one request transaction.
8. **The memory backend is for tests and local runs; RabbitMQ is the real transport.**
9. **The API surface does not change.** Delivery semantics change; the HTTP contract does not.
10. **Publishing after the commit is deliberate.** It prevents phantom events. It does not prevent
    lost events; that gap is named, tested and left for Phase 8.

### What each part knows

**Ordering module**

- Owns carts, orders and payments.
- Reads customers and catalog through their contracts.
- Appends `OrderPlaced` on a successful checkout and `OrderCancelled` on cancellation.
- Does not import the notifications contract, `pika`, or any broker adapter.
- Still never commits.

**Notifications module**

- Still a small module with a contract, domain, repository and service.
- Its service composes and persists a simulated e-mail.
- It is now called by an adapter, not by ordering.
- It still never commits.

**Event vocabulary**

- Defines the wire shape and the supported event types.
- Owns `to_message` / `from_message`, so the transport never invents a format.
- Owns `EventCollector`, the request-scoped staging area.

**Broker ports**

- Define what the composition root and the worker need: publish, subscribe, close.
- Define `EventPublishError`, the failure that means "the database committed but the event did not."

**Memory adapter**

- Default for tests and local use.
- Delivers synchronously inside `publish`.
- Keeps a `published` list for assertions.
- Subscribes handlers by event type.

**RabbitMQ adapter**

- Declares a durable topic exchange.
- Publishes persistent JSON messages with a stable `message_id`.
- Binds a durable queue to the routing keys in the worker.
- Acknowledges after the handler commits; nacks without requeue on failure.

**Notification consumer**

- Maps `OrderPlaced` to `ORDER_CREATED` and `OrderCancelled` to `ORDER_CANCELLED`.
- Opens a fresh session from `Application.new_session`.
- Writes through `NotificationService` and commits.
- Is wired to the memory bus by the composition root and to RabbitMQ by the worker.

**Composition root**

- Wires modules, the clock, the gateway and the publisher.
- Provides `new_session()` for consumers and out-of-request work.
- Implements post-commit publishing in `AppScope.commit`.
- Subscribes the notification consumer when the backend is the memory bus.

**HTTP edge**

- Unchanged in shape.
- Still maps one contract call per operation, or two for an existence check.
- Does not know whether the notification exists yet.

### Deliberate simplifications

| Simplification | Why | What a production system would do |
|---|---|---|
| In-memory bus as the default | Zero infrastructure, deterministic tests | A real broker in every environment |
| Direct publish after commit | Makes the dual-write gap visible | Transactional outbox plus a relay |
| No idempotency store | Keeps the event path small | Deduplicate by `event_id` in the consumer |
| No retries or dead-letter queue | Failure semantics stay explicit | Retry policy, DLQ, alerting, replay tooling |
| No publisher confirms | Blocking publish is enough for the lab | `confirm_delivery` and a retry loop |
| No event versioning | One producer and one consumer | Versioned envelope and tolerant readers |
| One durable queue per consumer | The lab has one consumer | One queue per consumer group |
| JSON with manual parsing | The wire format stays inspectable | Schema registry or Avro/Protobuf |
| One SQLite database | The lab must run with no server | PostgreSQL plus per-service databases |
| `create_all()` instead of migrations | Schema evolution is not this phase's lesson | Alembic with per-module versions |

These are labeled simplifications, not best practices.

### WHY / WHAT / HOW / WHEN

| Question | This phase's answer |
|---|---|
| **WHY** | To remove a non-critical side effect from the checkout transaction and replace a compile-time dependency with an event that can cross a process boundary. |
| **WHAT** | Four modules, one shared event vocabulary, a publisher port with memory and RabbitMQ adapters, a notification consumer with its own transaction, and an optional worker. |
| **HOW** | Record events in a request-scoped collector, commit the database, publish after commit, consume with a fresh session, acknowledge after the consumer commits. |
| **WHEN** | When a workflow has a side effect that may be delayed, retried or owned by another team, or when a future extraction to services is plausible. |

---
## 4. Architecture Diagram

### One API process, an optional broker, an optional worker

```mermaid
flowchart TB
    subgraph API["API process - app/main.py"]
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

        subgraph Messaging["Messaging - app/messaging"]
            E["events.py<br/>OrderPlaced, OrderCancelled, EventCollector"]
            P["broker.py<br/>EventPublisher, EventSubscriber"]
            M["memory.py<br/>InMemoryEventBus"]
            Q["rabbitmq.py<br/>RabbitMQEventBus (pika)"]
        end

        CR["Composition root - app/composition.py<br/>AppScope.commit: DB commit then publish"]
        SK["Shared kernel - app/shared<br/>Money, Email, errors, clock, Base"]
        DB[("SQLite<br/>one database, prefixed tables")]

        R --> S
        R --> D
        D --> C
        D --> K
        D --> O
        D --> N
        O --> C
        O --> K
        O --> E
        CR --> D
        CR --> P
        P --> M
        P -. "BROKER_BACKEND=rabbitmq" .-> Q
        C --> DB
        K --> DB
        O --> DB
        N --> DB
        C --- SK
        K --- SK
        O --- SK
        N --- SK
    end

    subgraph Worker["Optional worker - python -m app.worker"]
        W["consume loop<br/>prefetch 1, manual ack"]
        NC["NotificationEventConsumer<br/>own session, own commit"]
        W --> NC
    end

    subgraph Broker["RabbitMQ - optional"]
        EX{{"topic exchange<br/>ecommerce.events"}}
        QU[["durable queue<br/>ecommerce.notifications"]]
        EX --> QU
    end

    Q -- "publish routing_key=event_type" --> EX
    QU -- "deliver" --> W
    M -. "in-process subscribe" .-> NC
```

With the default memory backend, the consumer lives inside the API process and the broker and worker
are not used. With `BROKER_BACKEND=rabbitmq`, the API publishes to RabbitMQ and the worker consumes.
The **producer code is identical** in both cases: ordering appends an event to the collector, and
`AppScope.commit` calls `EventPublisher.publish`.

### Publishing happens after the commit

```mermaid
sequenceDiagram
    autonumber
    participant Client
    participant Router as Orders router
    participant Scope as AppScope
    participant Ordering as OrderingService
    participant DB as SQLAlchemy session
    participant Collector as EventCollector
    participant Bus as EventPublisher
    participant Consumer as NotificationEventConsumer

    Client->>Router: POST /customers/1/orders
    Router->>Scope: get_scope creates session
    Router->>Ordering: checkout(...)
    Ordering->>DB: INSERT order, payment; reserve stock
    Ordering->>Collector: add(OrderPlaced)
    Note over Collector: event is only staged, never published
    Ordering-->>Router: CheckoutResult(declined=False)
    Router-->>Client: response is built (201)
    Scope->>DB: COMMIT order + stock + payment
    Scope->>Collector: drain()
    Scope->>Bus: publish(OrderPlaced)
    alt memory backend
        Bus->>Consumer: handler(event)
        Consumer->>DB: fresh session + COMMIT notification
    else RabbitMQ backend
        Bus->>Bus: persistent message to exchange
        Note over Bus: worker consumes later and commits notification
    end
```

The order is durable before the event exists. A rollback never publishes, because `commit()` is not
reached. The reverse — commit succeeds and publish fails — is possible and deliberate.

### Module and event dependency graph

```mermaid
flowchart TB
    API["HTTP edge<br/>app/api"]
    CUS["customers<br/>accounts"]
    CAT["catalog<br/>products and stock"]
    ORD["ordering<br/>carts, orders, payments"]
    NOT["notifications<br/>messages"]
    EV["app.messaging.events<br/>shared event vocabulary"]
    PUB["app.messaging.broker<br/>publisher port"]
    MEM["app.messaging.memory<br/>InMemoryEventBus"]
    RMQ["app.messaging.rabbitmq<br/>RabbitMQEventBus"]
    CONS["app.adapters.notification_events<br/>consumer adapter"]
    SK["shared kernel"]

    API --> CUS
    API --> CAT
    API --> ORD
    API --> NOT

    ORD --> CUS
    ORD --> CAT
    ORD --> EV

    CONS --> EV
    CONS --> NOT
    PUB --> EV
    MEM --> PUB
    RMQ --> PUB
    MEM -. "subscribes" .-> CONS

    CUS --- SK
    CAT --- SK
    ORD --- SK
    NOT --- SK
    EV --- SK
```

Arrows mean "depends on". Ordering no longer has an edge to notifications. Both sides depend on the
shared event vocabulary instead, which is the dependency inversion that lets the consumer move to
another process later. The architecture test enforces that modules import only `app.messaging.events`
from the messaging package.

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

There is **no new table in Phase 5**. The event collector lives in memory, and the notification is
still stored in `notifications_entries`. An outbox table would be a new persistence concern; it
belongs to Phase 8. That absence is itself a lesson: the direct-publish design has no durable record
of an event that failed to reach the broker.

---

## 5. Folder Structure

```text
05-event-driven/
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
│   ├── messaging/                          # NEW in Phase 5
│   │   ├── events.py                       # OrderPlaced, OrderCancelled, EventCollector, JSON
│   │   ├── broker.py                       # EventPublisher, EventSubscriber, EventPublishError
│   │   ├── memory.py                       # InMemoryEventBus (default)
│   │   └── rabbitmq.py                     # RabbitMQEventBus using pika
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
│   │   │   └── service.py                  # checkout, cancellation, event collection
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
│   │   ├── health.py                       # DatabaseHealthProbe
│   │   └── notification_events.py          # NEW: event consumer, own session + commit
│   │
│   ├── api/                                # HTTP edge, unchanged in shape
│   │   ├── routers/                        # customers, products, carts, orders, notifications, health
│   │   ├── schemas/                        # Pydantic request and response models
│   │   ├── dependencies.py                 # get_application, get_scope
│   │   └── errors.py                       # one HTTP error envelope
│   │
│   ├── composition.py                      # Application, AppScope, post-commit publishing
│   ├── config.py                           # settings incl. broker backend and URL
│   ├── main.py                             # FastAPI factory
│   ├── schema.py                           # registers every module's tables
│   └── worker.py                           # NEW: standalone RabbitMQ consumer
│
├── tests/
│   ├── domain/                             # pure entity and value-object tests
│   ├── modules/                            # contract-level service tests on a request scope
│   ├── api/                                # HTTP contract, error envelope, OpenAPI parity
│   ├── test_architecture.py                # boundary, ownership, transaction and messaging guards
│   ├── test_messaging.py                   # NEW: events, bus, post-commit publishing, failure
│   ├── conftest.py                         # engine, application, scope, client, event_bus fixtures
│   └── fakes.py                            # FakeClock, FakePaymentGateway, FailingEventPublisher
│
├── .env.example
├── requirements.txt
├── pytest.ini
├── README.md
└── README.tr.md
```

The tree grew by exactly seven application files: four new messaging modules plus `__init__.py`,
`app/worker.py` and `app/adapters/notification_events.py`. No module folder changed shape. That is the
point of the phase: a cross-cutting delivery mechanism was added at the edge of the module graph, not
inside every module.

---

## 6. Technologies Used

| Technology | Version target | Role in this phase |
|---|---|---|
| Python | 3.12+ | Language and runtime |
| FastAPI | 0.115+ | HTTP edge, dependency injection, OpenAPI |
| SQLAlchemy | 2.0+ | ORM, session, conditional stock updates |
| Pydantic | 2.8+ | Request/response validation and settings |
| SQLite | Standard library | One database, prefixed tables |
| Pytest | 8.3+ | Test suite |
| httpx / Starlette TestClient | Current | HTTP-level tests |
| `pika` | 1.3+ | RabbitMQ publisher and blocking consumer |
| RabbitMQ | 3.x+ (optional) | Real broker for `BROKER_BACKEND=rabbitmq` |

### Technologies deliberately not present

| Technology | Why it is absent | Where it belongs |
|---|---|---|
| Docker / Compose | The lab runs directly on the host | Deployment, not architecture |
| Kafka | Too heavy for one producer and one consumer | High-throughput event streaming |
| Redis Streams | Another broker to install and explain | Lightweight streaming or caching |
| Celery | A task queue with its own abstractions | Background job processing |
| Outbox table | Direct publish is the lesson | Phase 8 |
| Idempotency store | At-least-once is accepted for now | Phase 8 |
| Dead-letter queue | Failure handling is deliberately minimal | Production hardening |
| Alembic | `create_all()` is enough for new tables | Schema evolution |
| Redis cache | Reads are not the bottleneck yet | Phase 8 |
| Kubernetes | One API process and one worker are enough | Operations |

The lab installs `pika` because it is the smallest real RabbitMQ client. It does **not** install
RabbitMQ for you, does not use Docker, and does not require a broker to run the tests or the default
local mode.

---

## 7. Why Did We Choose These Technologies?

### Why `pika` rather than an async client?

The rest of the lab is synchronous: FastAPI endpoints are `def`, SQLAlchemy is used with a sync
`Session`, and the test client is blocking. `pika.BlockingConnection` matches that model and makes the
acknowledgement sequence easy to read:

```python
channel.basic_consume(queue=queue_name, on_message_callback=on_message, auto_ack=False)
channel.start_consuming()
```

An async client (`aio-pika`) would be the right choice in an async application, but it would add a
second concurrency model to a codebase that deliberately has one.

### Why a topic exchange?

A topic exchange routes by routing key. Using the event type as the routing key gives a readable
mapping:

```text
routing key        event
-----------        -----
order.placed       OrderPlaced
order.cancelled    OrderCancelled
```

A fanout exchange would deliver every event to every queue. A direct exchange would work today but
would need a new binding for every event type anyway. A topic exchange leaves room for patterns such
as `order.*` without changing the producer.

### Why one durable queue per consumer?

A queue is a **consumer group**: every message goes to one member of the group. A second consumer that
needs the same events gets its own queue bound to the same exchange. That is how RabbitMQ expresses
pub/sub with competing consumers. The lab has one consumer, so it has one queue.

### Why both memory and RabbitMQ adapters?

The memory adapter is not a toy replacement for the architecture; it is the test seam. It makes the
post-commit behavior deterministic:

```python
def test_checkout_publishes_order_placed_after_commit(client, event_bus) -> None:
    ...
    assert len(event_bus.published) == 1
```

The RabbitMQ adapter proves the same design works across a process boundary. Keeping both behind the
same `EventPublisher` port means the application code does not branch on the backend.

### Why JSON instead of Avro or Protobuf?

The payload is small, the producer and consumer are in the same repository, and a human should be able
to read a message in the RabbitMQ management UI. JSON keeps the wire format inspectable:

```json
{"event_id":"...","event_type":"order.placed","occurred_at":"...","data":{...}}
```

A production system with many producers and long-lived events would benefit from a schema registry and
a compact binary format. That is a tooling decision, not an architecture decision.

### Alternatives considered

| Alternative | What it gives | Why not here |
|---|---|---|
| FastAPI `BackgroundTasks` | No broker, runs after the response | No durability, no retry, dies with the process |
| A database polling job | Uses the existing database | Polling latency; needs a jobs table; not an event bus |
| `asyncio.Queue` | Simple in-process queue | Not durable and not cross-process |
| Kafka | Durable log, replay, partitions | Operational weight for one consumer |
| Redis Streams | Lightweight durable stream | Another dependency; Redis is reserved for caching later |
| SQS / SNS | Managed queue and fan-out | Cloud vendor coupling; no local install |
| NATS | Very fast pub/sub | Another broker to explain; fewer learning materials |
| Celery | Retries and task routing out of the box | Hides the broker semantics this phase teaches |

The lab chooses the smallest real broker that makes the semantics visible.

---
## 8. Important Concepts

### Integration event versus domain event versus command

These three words are often used interchangeably, and that causes design mistakes.

| Kind | Meaning | Example | Who consumes it |
|---|---|---|---|
| **Command** | A request to do something | `PlaceOrder` | Exactly one handler |
| **Domain event** | A fact inside one bounded context | `OrderConfirmed` in the ordering domain | Other parts of the same context |
| **Integration event** | A fact published for other contexts | `OrderPlaced` on the wire | Any subscriber |

Phase 5 introduces only **integration events**. The ordering domain does not raise domain events, and
there are no command messages. `OrderPlaced` is a fact about the past: the order exists, the payment
succeeded, stock was reserved, and the transaction committed.

That distinction matters because an integration event is a **public contract**. Changing it is as
serious as changing an HTTP response shape. A domain event can be refactored freely inside its
context; an integration event needs compatibility planning.

### Events are named in the past tense

`OrderPlaced`, not `PlaceOrder`; `OrderCancelled`, not `CancelOrder`. A command can fail. A fact has
already happened. Naming it in the past tense prevents a consumer from treating an event as a request
that it may reject.

The wire name is lower-case and dot-separated:

```text
order.placed
order.cancelled
```

That name is also the RabbitMQ routing key, so the event type is visible in broker tooling.

### The event envelope

Every message has the same outer shape:

```json
{
  "event_id": "8f14e45fceea167a5a36dedd4bea2543",
  "event_type": "order.placed",
  "occurred_at": "2026-01-01T12:00:00+00:00",
  "data": {
    "order_id": 1,
    "customer_id": 1,
    "customer_name": "Ada Lovelace",
    "recipient": "ada@example.com",
    "amount_cents": 25980,
    "items": [
      {
        "product_id": 1,
        "product_name": "Mechanical Keyboard",
        "quantity": 2,
        "unit_price_cents": 12990,
        "line_total_cents": 25980
      }
    ]
  }
}
```

The envelope answers operational questions; `data` answers business questions:

| Field | Purpose |
|---|---|
| `event_id` | Stable identifier for logs, deduplication and tracing |
| `event_type` | Routing key and parser selector |
| `occurred_at` | When the fact happened, not when it was consumed |
| `data` | Self-contained business payload |

The lab uses `event_id` as the RabbitMQ `message_id` as well, so the broker's message identity and the
application's event identity agree.

### The event payload is self-contained

`OrderPlaced` carries the customer name, the recipient address, the amount and every order line. The
consumer does **not** call the customers or ordering module to enrich the message.

```python
@dataclass(frozen=True, slots=True)
class OrderLinePayload:
    product_id: int
    product_name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int
```

This is the same choice Phase 4 made for `OrderEmail`: pass everything the consumer needs by value.
It has a cost — the event duplicates data that already exists in the database — and a benefit — the
consumer can run in another process, possibly after the producer's data model has changed.

### Event granularity: not too thin, not too fat

A **thin** event says only "order 1 was placed" and forces the consumer to call back into ordering.
That recreates the synchronous coupling the event was meant to remove.

A **fat** event serializes the whole aggregate, including internal fields the consumer should not know.
That leaks the producer's model and makes every change a compatibility problem.

`OrderPlaced` sits in the middle: it carries the facts the notification needs, plus the lines that a
future warehouse or analytics consumer might need. It does not carry payment provider references,
database timestamps or internal state-machine details.

### Post-commit publishing

The most important line in the phase is the order of these two statements:

```python
def commit(self) -> None:
    self.session.commit()
    pending = self.events.drain()
    for event in pending:
        self.publisher.publish(event)
```

- **Commit first** means a rollback can never produce an event for an order that does not exist.
- **Publish after** means the HTTP response may be produced before the broker call completes.

The second point is not an accident. FastAPI runs a `yield` dependency's teardown after the endpoint
returns and the response is generated. With the default `TestClient(raise_server_exceptions=False)`,
a publish failure therefore shows up as a `201` at the client while the server logs an exception. The
order and stock are durable; the notification is lost. This is the direct-publish failure mode, and
the tests assert it explicitly.

### Why not publish inside the transaction?

Three reasons:

1. **Phantom events.** If the broker accepts the message and the database then rolls back, consumers
   react to an order that never existed.
2. **Long transactions.** Network I/O inside a database transaction holds locks and connections for as
   long as the broker takes.
3. **Coupling failures.** A broker outage becomes a checkout outage even though the business write
   could have succeeded.

Publishing after the commit trades phantom events for lost events. The outbox later trades the lost
events for a relay that can retry, at the cost of a table and a background process.

### `EventCollector` is a staging area, not an outbox

```python
@dataclass(slots=True)
class EventCollector:
    _events: list[IntegrationEvent] = field(default_factory=list)

    def add(self, event: IntegrationEvent) -> None:
        self._events.append(event)

    def drain(self) -> list[IntegrationEvent]:
        events = self._events
        self._events = []
        return events
```

It lives in memory, inside one request scope. If the process dies before the commit, it disappears with
the request. If the commit succeeds and the publish fails, it has already been drained and the events
are gone.

An outbox is different in one decisive way: the event is written to a database table **inside the same
transaction as the business data**. It survives a crash and can be retried by a relay. Phase 5 does not
have that table, and the absence is deliberate.

### Eventual consistency

The system now has two consistency boundaries:

```text
checkout request                  consumer transaction
----------------                  --------------------
order + stock + payment           notification row
committed together                committed separately
```

Immediately after checkout, the order is visible but the notification may not be. That is **eventual
consistency**: a reader that waits long enough sees both, but there is no instant at which both are
guaranteed.

The API does not hide this. `GET /customers/{id}/notifications` returns whatever rows exist at the
moment of the read. With the memory backend, the consumer runs during `publish`, so in practice the
row exists before the request fully finishes. With RabbitMQ, the row appears when the worker consumes
the message. Both are correct; the memory backend just compresses the window.

### Synchronous versus asynchronous here

This phase is a hybrid, and the hybrid is the point:

| Step | Mode | Why |
|---|---|---|
| Validate the request | Synchronous | The client needs immediate feedback |
| Read customer and catalog | Synchronous | Checkout cannot proceed without them |
| Reserve stock | Synchronous | The order must not oversell |
| Charge the card | Synchronous (simulated) | The customer needs an approve/decline answer |
| Write order and payment | Synchronous | The business transaction |
| Publish `OrderPlaced` | After the commit | The notification is not part of the answer |
| Write the notification | Asynchronous | It can happen later and in its own transaction |

Making everything asynchronous would be wrong. A checkout that returns `202 Accepted` before knowing
whether the card was charged is a different product, not a better architecture.

### At-most-once, at-least-once, exactly-once

The lab's two backends have different delivery semantics:

| Backend | Semantics | What can happen |
|---|---|---|
| Memory | At-most-once in practice | Synchronous handler call; if it throws, the event is gone |
| RabbitMQ | At-least-once | Manual ack after commit; a crash before ack redelivers |
| Ideal | Effectively once | At-least-once delivery plus idempotent consumers |

RabbitMQ does not provide exactly-once delivery. It provides acknowledgement, redelivery and
deduplication primitives. The consumer must make its write idempotent, usually by storing
`event_id` in a unique column. Phase 5 does **not** do that, so a redelivered `OrderPlaced` can create
a second notification row. Phase 8 adds the idempotency store.

### Queue versus event bus

The words are often conflated. In this lab:

- **Event bus** is the logical abstraction: a publisher sends facts, zero or more subscribers receive
  them. `EventPublisher` and `EventSubscriber` are its ports.
- **Message queue** is a transport mechanism: messages wait in a durable buffer until a consumer takes
  them. RabbitMQ is the queue and exchange implementation.
- **Topic exchange** is the routing layer: it copies a message into every queue whose binding matches
  the routing key.

A queue is point-to-point work distribution: one message, one worker in the group. An event bus is
pub/sub: one fact, many interested consumers. RabbitMQ supports both shapes; the lab uses a topic
exchange with one durable queue, which is the smallest useful event-bus topology.

### The publisher and subscriber ports

```python
@runtime_checkable
class EventPublisher(Protocol):
    def publish(self, event: IntegrationEvent) -> None: ...
    def close(self) -> None: ...


@runtime_checkable
class EventSubscriber(Protocol):
    def subscribe(
        self,
        event_type: type[IntegrationEvent],
        handler: MessageHandler,
    ) -> None: ...
```

The ports keep the composition root honest. It can accept any publisher, including the failing fake in
the tests:

```python
class FailingEventPublisher:
    def publish(self, event: IntegrationEvent) -> None:
        self.attempts.append(event)
        raise RuntimeError("broker unavailable")
```

No `pika` import is needed to test the failure path.

### The memory bus is deterministic

```python
def publish(self, event: IntegrationEvent) -> None:
    if self.closed:
        raise EventPublishError("The in-memory event bus is closed")

    self.published.append(event)
    for handler in list(self._handlers.get(type(event), ())):
        handler(event)
```

It routes by exact event type, records what was published, and calls handlers synchronously. There is
no serialization and no thread. That is why tests can assert `len(event_bus.published) == 1` without
sleeping or polling.

The bus also keeps its subscriptions after `reset()`, so a test can clear the published list without
rewiring the consumer.

### The RabbitMQ adapter

Publishing:

```python
channel.basic_publish(
    exchange=self.settings.broker_exchange,
    routing_key=event.event_type,
    body=json.dumps(to_message(event)).encode("utf-8"),
    properties=pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2,          # persistent
        message_id=event.event_id,
        type=event.event_type,
        timestamp=int(event.occurred_at.timestamp()),
    ),
)
```

Consuming:

```python
channel.basic_qos(prefetch_count=1)
channel.basic_consume(queue=queue_name, on_message_callback=on_message, auto_ack=False)
channel.start_consuming()
```

The consumer callback acknowledges only after the handler returns:

```python
try:
    event = from_message(json.loads(body.decode("utf-8")))
    handler(event)
except Exception:
    _channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
else:
    _channel.basic_ack(delivery_tag=method.delivery_tag)
```

That ordering is the whole reliability story: if the consumer commits and then the process dies before
the ack, RabbitMQ redelivers and the notification may be duplicated. If the handler fails, the message
is nacked without requeue and **lost** in this lab, because there is no dead-letter queue.

### Declaring topology: who creates what?

The publisher declares only the exchange:

```python
channel.exchange_declare(
    exchange=settings.broker_exchange,
    exchange_type="topic",
    durable=True,
)
```

The worker declares the queue and the bindings:

```python
channel.queue_declare(queue=queue_name, durable=True)
for event_type in selected:
    channel.queue_bind(
        queue=queue_name,
        exchange=settings.broker_exchange,
        routing_key=_routing_key(event_type),
    )
```

This is an important operational caveat: a message published before any queue is bound to the exchange
is dropped. In production, topology is provisioned before producers start, or the producer declares the
consumer's queue as well. The lab keeps the producer thin and documents the requirement: **start the
worker before checkout traffic, or accept that early events have no queue.**

### The consumer owns the transaction

The notifications module still has the same rule as Phase 4: its service never commits. The consumer
adapter owns the boundary that is specific to message handling:

```python
with self.session_factory() as session:
    service = NotificationService(NotificationRepository(session), self.clock)
    getattr(service, sender)(email)
    session.commit()
```

This is not a contradiction. "Services never commit" means a module does not decide when a request
transaction ends. A consumer is not a request; it is a separate delivery boundary, and someone must
commit it. The adapter is the right someone.

### The architecture tests now guard messaging too

| Rule | Test |
|---|---|
| Modules import only the event vocabulary from messaging | `test_modules_may_only_import_the_event_vocabulary` |
| Modules never import a broker adapter or outer layer | `test_modules_do_not_import_broker_adapters_or_outer_layers` |
| Only the RabbitMQ adapter imports `pika` | `test_only_the_rabbitmq_adapter_imports_pika` |
| Event DTOs and ports are framework-free | `test_event_vocabulary_and_broker_ports_are_framework_free` |
| Ordering has no notifications dependency | `test_ordering_does_not_depend_on_notifications` |
| Module services still never commit | `test_module_services_never_commit` |

These tests make the new boundary as real as the old ones. A shortcut import of `app.messaging.memory`
inside a module fails the build.

### WHY / WHAT / HOW / WHEN in this phase

| Question | Answer |
|---|---|
| **WHY** | To remove a side effect from the business transaction and invert the dependency between producer and consumer. |
| **WHAT** | Integration events, an in-memory collector, a publisher port, memory and RabbitMQ adapters, and a consumer with its own transaction. |
| **HOW** | Commit the database, publish after the commit, consume with a fresh session, acknowledge after the consumer commits. |
| **WHEN** | When a side effect may be delayed, retried or owned by another team, and when a future process split is plausible. |

---
## 9. How Does a Request Travel Through the Application?

### The request pipeline

```mermaid
flowchart LR
    REQ["HTTP request"] --> VAL["FastAPI validation<br/>Pydantic schemas"]
    VAL --> DEP["get_scope<br/>session, services, collector, publisher"]
    DEP --> ROUTER["router<br/>contract only"]
    ROUTER --> SERVICE["module service"]
    SERVICE --> DOMAIN["module domain<br/>rules"]
    SERVICE --> REPO["module repository<br/>SQL and flush"]
    SERVICE --> EVT["EventCollector<br/>stage facts"]
    REPO --> DB[("SQLite")]
    DEP --> COMMIT["commit on success"]
    COMMIT --> PUB["publish collected events"]
    PUB --> BUS["memory bus or RabbitMQ"]
    DEP --> ROLLBACK["rollback on exception<br/>no events published"]
```

The scope is created before the router runs, exactly as in Phase 4. The new attributes are the
collector and the publisher. A router never sees either; it still calls one module contract.

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant Client
    participant Router as Orders router
    participant Scope as AppScope / get_scope
    participant Ordering as OrderingService
    participant Customers as Customers contract
    participant Catalog as Catalog contract
    participant DB as SQLAlchemy session
    participant Events as EventCollector
    participant Bus as EventPublisher
    participant Mail as NotificationEventConsumer

    Client->>Router: POST /customers/1/orders
    Router->>Scope: get_scope creates session + collector
    Router->>Ordering: checkout(customer_id, card)
    Ordering->>Customers: get(customer_id)
    Customers->>DB: SELECT customers_accounts
    Ordering->>DB: INSERT ordering_orders (PENDING)
    loop each cart line
        Ordering->>Catalog: reserve_stock(product_id, quantity)
        Catalog->>DB: UPDATE catalog_products WHERE stock >= quantity
    end
    Ordering->>Ordering: gateway.charge(...)
    alt payment approved
        Ordering->>DB: payment SUCCESS + order CONFIRMED + clear cart
        Ordering->>Events: add(OrderPlaced)
        Ordering-->>Router: CheckoutResult(declined=False)
        Router-->>Client: 201 CONFIRMED
        Scope->>DB: COMMIT order + stock + payment
        Scope->>Events: drain()
        Scope->>Bus: publish(OrderPlaced)
        Bus->>Mail: handler(event)
        Mail->>DB: fresh session + INSERT notification + COMMIT
    else payment declined
        Ordering->>DB: payment FAILED + order PAYMENT_FAILED
        Ordering->>Catalog: release_stock(...)
        Ordering-->>Router: CheckoutResult(declined=True)
        Scope->>DB: COMMIT failed order (no event staged)
        Router-->>Client: 402 payment_declined
    end
```

Read it from the outside in:

1. FastAPI validates the body and creates the `AppScope`. The scope contains one session, four module
   services, one `EventCollector` and the configured publisher.
2. The router calls `scope.ordering.checkout(...)`. It does not know that notifications exist.
3. `OrderingService` reads the customer through the customers contract, builds frozen order lines from
   catalog snapshots, inserts the order, and reserves stock line by line.
4. The gateway is called. This is simulated, but the code is written where a real call would be.
5. On approval, the payment and order are updated, the cart is cleared, and an `OrderPlaced` event is
   added to the collector. **The service does not publish it.**
6. `get_scope` commits once. If an exception escaped, the session rolls back and the collector is
   abandoned, so no event is published.
7. After the commit, `AppScope.commit` drains the collector and calls `publish` for each event.
8. With the memory backend, `publish` calls the consumer synchronously. The consumer opens a **fresh**
   session, writes the notification, commits, and returns. With RabbitMQ, the message goes to the
   exchange and the worker handles it later.

The notification is not part of steps 1–6. That separation is the phase.

### A read request: `GET /api/v1/customers/1/cart`

1. `get_scope` creates a session, services, an empty collector and the publisher.
2. `scope.ordering.get_cart(1)` reads the customer through the customers contract.
3. If no cart exists, ordering creates one lazily. Customer creation stays a customers-only concern.
4. The cart row stores only product IDs and quantities. The service enriches each line through
   `catalog.find_product()`.
5. If a product has disappeared, the line still renders with `(unavailable product)` and a zero price.
6. The request commits nothing meaningful, publishes nothing, and maps `CartSnapshot` to JSON.

Reads never stage events. An empty collector makes `commit()` a no-op followed by an empty drain.

### Listing notifications

1. The edge first calls `scope.customers.get(customer_id)` so an unknown customer still returns `404`.
2. It then calls `scope.notifications.list_for_customer(...)`.
3. The response reflects the rows committed at that moment. It may lag a checkout that is still being
   consumed.
4. The notifications module never reads the customers or orders tables.

The HTTP contract is unchanged. The **timing** is not: in earlier phases the notification was guaranteed
to exist when checkout returned. Here it is guaranteed only eventually.

### What an asynchronous request looks like from the client

| Backend | When the notification is visible |
|---|---|
| `memory` | During the checkout request's teardown, before the client starts its next read |
| `rabbitmq` | After the worker consumes the message; could be milliseconds or seconds |

A client that immediately calls `GET /notifications` after a `201` may see an empty list with RabbitMQ.
That is not a bug in the API; it is the consistency model. A UI would show "confirmation on its way" or
poll, and the documentation says so.

### The anti-pattern this phase prevents

```python
# DO NOT DO THIS: publish before the commit.
# Consumers can observe an order that the database ultimately rolled back.
order = self.orders.add(order)
self.publisher.publish(OrderPlaced(...))
self.session.commit()
```

```python
# DO NOT DO THIS: call the consumer directly from the service.
# The producer now knows its consumer, and the "event" is just a method call.
self.notification_consumer(OrderPlaced(...))
```

The first creates phantom events. The second recreates the Phase 4 coupling with extra steps. The
correct shape is a staged fact plus a publisher that runs after the commit.

---

## 10. Step-by-Step Workflow

### Application startup

1. `create_app()` reads `Settings` through `get_settings()`.
2. If no `Application` is supplied, it calls `build_application(settings)`.
3. `build_application()` creates the engine, the session factory, the clock, the gateway and the health
   probe.
4. It selects a publisher through `_create_publisher(settings)`. `BROKER_BACKEND=memory` returns an
   `InMemoryEventBus`; `rabbitmq` imports the RabbitMQ adapter lazily and returns a `RabbitMQEventBus`.
5. If the publisher is an `InMemoryEventBus`, the composition root creates one
   `NotificationEventConsumer` and subscribes it to `OrderPlaced` and `OrderCancelled`.
6. `create_app()` stores the `Application` on `app.state.application` and registers the error handlers.
7. Routers are mounted under `/api/v1`; `/health` stays outside the version prefix.
8. FastAPI's lifespan calls `initialize()` unless a test disabled it. `initialize()` creates the
   schema.
9. No broker connection is opened at startup. The RabbitMQ adapter connects lazily on the first
   `publish` or `consume`.

Lazy connection is why importing the app works on a machine without RabbitMQ.

### Happy-path checkout over HTTP

1. FastAPI validates `OrderCreate`; an invalid card number or missing holder never reaches business
   code.
2. `get_scope()` creates one session, wires all four module services on it, creates an empty
   `EventCollector`, and stores the publisher.
3. The orders router calls `scope.ordering.checkout(customer_id, card_number=..., card_holder=...)`.
4. `OrderingService` reads the customer through the customers contract. An unknown customer raises
   `NotFoundError`.
5. It loads the cart through its own repository. A missing or empty cart raises a `ConflictError` with
   `reason = empty_cart`.
6. `_checkout_lines()` reads every product through `catalog.find_product()`, rejects inactive or
   under-stocked products, and builds `OrderLineInput` values with frozen names and prices.
7. `Order.create()` computes the total with `Money` and inserts the order in `PENDING`.
8. Each line is reserved with `catalog.reserve_stock(product_id, quantity)`. The catalog repository runs
   a conditional `UPDATE`; a lost race raises `insufficient_stock`, and the request transaction rolls
   back.
9. A `PENDING` payment is created, attached to the order, and the gateway charges the total.
10. On approval: payment becomes `SUCCESS`, order becomes `CONFIRMED`, the cart is cleared, and an
    `OrderPlaced` event is appended to the collector with the order lines and the recipient.
11. The router maps the returned `OrderSnapshot` to `OrderRead` and returns `201`.
12. `get_scope()` commits the order, stock, payment and cart change **once**.
13. `AppScope.commit()` drains the collector and publishes `OrderPlaced`.
14. With the memory backend, the consumer immediately opens a fresh session, inserts
    `notifications_entries`, and commits. With RabbitMQ, the worker does that later.

Steps 12–14 are the only place where the phase differs from Phase 4. Everything before them is the
same business workflow.

### Declined payment

1. Stock has already been reserved, so it must be released.
2. The gateway returns `PaymentResult(success=False, failure_reason="card_declined")`.
3. The service marks the payment `FAILED` and the order `PAYMENT_FAILED`.
4. It calls `catalog.release_stock()` for every line.
5. It saves the order and payment and returns `CheckoutResult(declined=True, reason=...)`.
6. **No event is staged.** A declined payment is not an `OrderPlaced`.
7. `get_scope()` sees no exception, so it commits. The failed order is history worth keeping.
8. The publisher has nothing to publish, so no notification is produced.
9. The router turns the returned value into `402 payment_declined` with `order_id` and `reason`.
10. The cart is intentionally kept so the customer can retry.

The test `test_declined_checkout_publishes_nothing` asserts both halves: `402` and an empty
`event_bus.published`.

### Insufficient stock at checkout

1. The cart became invalid because another checkout reserved the remaining stock.
2. `catalog.reserve_stock()` returns `False` after one or more earlier lines already succeeded.
3. The service raises `ConflictError` with `reason = insufficient_stock`.
4. `get_scope()` catches the exception and rolls back the session. The earlier reservations, the order
   row and the pending payment are undone in the database.
5. The collector still holds whatever the service staged — nothing, in this path — but it is never
   drained, because `commit()` is not reached.
6. The router's error handler returns `409`.

This is the same atomicity guarantee as Phase 4, and it applies to the **business write**, not to the
notification.

### Cancellation

1. The order is loaded with its lines and payment.
2. `order.cancel(now)` validates the state machine and sets `CANCELLED` plus `cancelled_at`.
3. The customer is read through the customers contract so the event has a recipient and name.
4. `orders.try_transition(expected=CONFIRMED, target=CANCELLED)` performs a compare-and-set. A
   concurrent cancellation loses and receives `409 concurrent_update`.
5. Stock is returned for every line through the catalog contract.
6. A successful payment is refunded through the gateway and marked `REFUNDED`; `refunded` is recorded
   in the event.
7. An `OrderCancelled` event is appended to the collector.
8. `get_scope()` commits the state change, stock and refund together.
9. After the commit, the event is published. The consumer writes an `ORDER_CANCELLED` notification in
   its own transaction.
10. If checkout and cancellation happen in the **same scope** — as in a module test — the collector
    holds two events and publishes both after one commit. In HTTP they are two requests, two commits
    and two publishes.

### The consumer at work

1. The memory bus calls the consumer inside `publish`. The worker calls the same object from the
   RabbitMQ callback.
2. The consumer inspects the event type. `OrderPlaced` becomes `ORDER_CREATED`; `OrderCancelled`
   becomes `ORDER_CANCELLED`.
3. It builds the self-contained `OrderEmail` from the event payload.
4. It opens a **fresh** session with `session_factory()`.
5. It constructs a `NotificationService` on that session and calls the matching `send_*` method.
6. It commits the session.
7. In the RabbitMQ path, the callback acknowledges the message only after step 6 returns.

The fresh session matters. Reusing the request session would mean the consumer either sees an
uncommitted order or writes into a transaction that is about to close. The consumer must be able to run
in a process that never served the checkout.

### Fulfilment status

1. The current order is loaded; an unknown id returns `404`.
2. `order.transition_to(target)` validates `CONFIRMED → SHIPPED → DELIVERED`.
3. The expected status is captured **before** the transition and used in a compare-and-set `UPDATE`.
4. An invalid transition raises `BusinessRuleViolation` and maps to `409 invalid_transition`.
5. `PATCH /orders/{id}/status` never cancels, because cancellation has inventory and financial side
   effects.
6. No event is published today. A production system might add `OrderShipped` and `OrderDelivered`; the
   exercise section asks you to do exactly that.

### Starting the worker (RabbitMQ mode)

1. Set `BROKER_BACKEND=rabbitmq` and a reachable `BROKER_URL`.
2. Start RabbitMQ separately. The lab does not install it and does not use Docker.
3. Run `python -m app.worker` in a second terminal.
4. The worker builds the same `Application`, initialises the schema, creates a
   `NotificationEventConsumer` and a `RabbitMQEventBus`.
5. It declares the durable queue and binds `order.placed` and `order.cancelled` to the topic exchange.
6. It sets `prefetch_count=1` and blocks in `start_consuming`.
7. Each message is parsed, handled, committed and acknowledged. A handler exception nacks without
   requeue.

If the worker is not running, the API still publishes to the exchange. Because no queue is bound,
those messages are discarded. That is the operational consequence of the thin publisher topology.

### The two timelines side by side

```text
Memory backend
--------------
POST /orders
  business transaction commits
  publish -> consumer -> notification COMMIT
  request teardown returns
GET /notifications -> row exists

RabbitMQ backend
----------------
POST /orders
  business transaction commits
  publish -> exchange -> queue
  request returns 201
GET /notifications -> row may be missing (worker has not consumed yet)
worker
  consume -> notification COMMIT -> ack
GET /notifications -> row exists
```

### Failure scenarios the tests cover

| Scenario | Order data | Notification | Test |
|---|---|---|---|
| Payment declined | `PAYMENT_FAILED` committed | none | `test_declined_checkout_publishes_nothing` |
| Insufficient stock | rolled back | none | existing checkout rollback tests |
| Publish fails after commit | `CONFIRMED`, stock reserved | lost | `test_commit_raises_after_a_publish_failure_but_keeps_the_order` |
| Publish fails at HTTP edge | `CONFIRMED`, stock reserved | lost, client may still see `201` | `test_publish_failure_is_silent_at_http_level_but_loses_the_notification` |
| Transaction rolls back | none | none, event never published | `test_events_are_not_published_when_the_transaction_rolls_back` |
| Consumer writes | committed | own transaction | `test_consumer_writes_in_its_own_transaction` |
| Duplicate delivery | committed | **duplicate possible** | not handled in Phase 5 |

The last row is the honest gap. At-least-once delivery plus a non-idempotent consumer equals
duplicates. Naming it is part of the design.

---
## 11. Explanation of Important Code Files

### `app/messaging/events.py`

This file is the shared language of the phase. It contains frozen DTOs, the event-type registry, JSON
conversion and the request-scoped collector:

```python
@dataclass(frozen=True, slots=True)
class OrderPlaced:
    event_id: str
    occurred_at: datetime
    order_id: int
    customer_id: int
    customer_name: str
    recipient: str
    amount_cents: int
    items: tuple[OrderLinePayload, ...] = ()

    @property
    def event_type(self) -> str:
        return "order.placed"
```

Two design choices are visible here:

1. **Frozen and slots.** An event is immutable after creation. A consumer cannot mutate the fact.
2. **Everything is copied in.** The consumer does not need a database lookup to understand the event.

`to_message` produces the envelope shown earlier; `from_message` rebuilds the dataclass. The parsing is
explicit instead of schema-driven, which keeps the wire assumptions visible:

```python
if event_type == "order.placed":
    return OrderPlaced(
        event_id=event_id,
        occurred_at=occurred_at,
        order_id=data["order_id"],
        ...
    )
```

`EVENT_TYPES` maps routing keys to classes so the RabbitMQ adapter can resolve a routing key for a
type without a chain of `if` statements.

### `app/messaging/broker.py`

The ports and the one domain-specific exception:

```python
class EventPublishError(RuntimeError):
    """The transaction committed but the event could not be published."""


@runtime_checkable
class EventPublisher(Protocol):
    def publish(self, event: IntegrationEvent) -> None: ...
    def close(self) -> None: ...
```

`EventPublishError` is deliberately not a generic `RuntimeError`. The composition root catches adapter
errors and wraps them, so callers can distinguish "the database failed" from "the database succeeded
but the event did not." That distinction is the dual-write problem in type form.

### `app/messaging/memory.py`

The default adapter and the test seam:

```python
class InMemoryEventBus:
    def __init__(self) -> None:
        self.published: list[IntegrationEvent] = []
        self._handlers: dict[type[IntegrationEvent], list[MessageHandler]] = {}
        self.closed = False

    def publish(self, event: IntegrationEvent) -> None:
        if self.closed:
            raise EventPublishError("The in-memory event bus is closed")

        self.published.append(event)
        for handler in list(self._handlers.get(type(event), ())):
            handler(event)
```

It is synchronous on purpose. Deterministic tests are worth more here than realistic latency, and the
RabbitMQ adapter covers the asynchronous path.

### `app/messaging/rabbitmq.py`

The only file that imports `pika`. It owns:

- lazy connection creation,
- exchange declaration,
- JSON encoding with persistent properties,
- queue and binding declaration in `consume`,
- manual ack/nack,
- best-effort connection cleanup.

The publish method converts any `AMQPError` into `EventPublishError` and resets the connection, so the
next request can retry a fresh connection:

```python
except pika.exceptions.AMQPError as exc:
    self._reset()
    raise EventPublishError(
        f"Could not publish {event.event_type} for order {event.order_id}: {exc}"
    ) from exc
```

### `app/adapters/notification_events.py`

The bridge between the event world and the notifications module:

```python
def __call__(self, event: IntegrationEvent) -> None:
    if isinstance(event, OrderPlaced):
        email = OrderEmail(
            kind=NotificationType.ORDER_CREATED,
            customer_id=event.customer_id,
            customer_name=event.customer_name,
            recipient=event.recipient,
            order_id=event.order_id,
            amount_cents=event.amount_cents,
        )
        sender = "send_order_created"
    elif isinstance(event, OrderCancelled):
        ...
        sender = "send_order_cancelled"

    with self.session_factory() as session:
        service = NotificationService(NotificationRepository(session), self.clock)
        getattr(service, sender)(email)
        session.commit()
```

It lives in `app/adapters`, not inside the notifications module, because opening and committing a
session is an **adapter** responsibility. The module keeps its "services never commit" rule.

### `app/composition.py`

The composition root grew two things: a publisher in `Application` and a collector plus post-commit
logic in `AppScope`.

```python
@dataclass(slots=True)
class AppScope:
    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering
    events: EventCollector
    publisher: EventPublisher

    def commit(self) -> None:
        self.session.commit()
        for event in self.events.drain():
            try:
                self.publisher.publish(event)
            except EventPublishError:
                raise
            except Exception as exc:
                raise EventPublishError(
                    f"Failed to publish {event.event_type} for order {event.order_id}"
                ) from exc
```

`Application.new_session()` is what lets the consumer open its own transaction:

```python
def new_session(self) -> Session:
    return self._session_factory()
```

`build_application` subscribes the consumer only when the publisher is the memory bus, because the
RabbitMQ path uses the worker:

```python
if isinstance(bus, InMemoryEventBus):
    consumer = NotificationEventConsumer(factory, clock)
    bus.subscribe(OrderPlaced, consumer)
    bus.subscribe(OrderCancelled, consumer)
```

### `app/modules/ordering/service.py`

Ordering lost its `Notifications` dependency and gained an `EventCollector`. The successful branch now
ends with:

```python
cart.clear(now)
self.carts.save(cart)
self.events.add(
    OrderPlaced(
        event_id=uuid4().hex,
        occurred_at=now,
        order_id=order.id,
        customer_id=customer.id,
        customer_name=customer.name,
        recipient=customer.email,
        amount_cents=order.total.cents,
        items=tuple(
            OrderLinePayload(
                product_id=item.product_id,
                product_name=item.product_name,
                quantity=item.quantity,
                unit_price_cents=item.unit_price.cents,
                line_total_cents=item.line_total.cents,
            )
            for item in order.items
        ),
    )
)
```

Cancellation ends with an `OrderCancelled` event that records whether a refund happened:

```python
self.events.add(
    OrderCancelled(
        event_id=uuid4().hex,
        occurred_at=now,
        order_id=order_id,
        customer_id=customer.id,
        customer_name=customer.name,
        recipient=customer.email,
        amount_cents=order.total.cents,
        refunded=refunded,
    )
)
```

Notice what is **not** here: no `publish`, no broker, no `commit`. The service states facts; the scope
delivers them.

### `app/worker.py`

The worker is a thin composition of existing pieces:

```python
application = build_application(settings)
application.initialize()
consumer = NotificationEventConsumer(application.new_session, application.clock)
bus = RabbitMQEventBus(settings)

try:
    bus.consume(
        consumer,
        queue=settings.broker_notification_queue,
        event_types=(OrderPlaced, OrderCancelled),
    )
```

It refuses to start unless `BROKER_BACKEND=rabbitmq`, because the memory bus cannot be consumed from
another process. It does not serve HTTP, does not import FastAPI routers, and does not duplicate any
business logic.

### `app/config.py`

The new settings are small and explicit:

```python
broker_backend: str = "memory"
broker_url: str = "amqp://guest:guest@localhost:5672/%2F"
broker_exchange: str = "ecommerce.events"
broker_notification_queue: str = "ecommerce.notifications"
broker_timeout_seconds: int = 5
```

The default is `memory` so `pip install -r requirements.txt && pytest` works on any machine. The
RabbitMQ backend is opt-in.

### `tests/test_messaging.py`

The ten tests in this file are the phase's specification:

| Test | What it proves |
|---|---|
| `test_order_placed_round_trips_through_json` | The wire format is lossless |
| `test_order_cancelled_round_trips_through_json` | The cancellation format is lossless |
| `test_in_memory_bus_dispatches_only_to_matching_handlers` | Routing is by event type |
| `test_checkout_publishes_order_placed_after_commit` | Exactly one event, after the order exists |
| `test_declined_checkout_publishes_nothing` | A decline is not a placement |
| `test_cancel_publishes_order_cancelled` | Cancellation emits the second event |
| `test_events_are_not_published_when_the_transaction_rolls_back` | No phantom events |
| `test_consumer_writes_in_its_own_transaction` | The consumer can see the committed order |
| `test_commit_raises_after_a_publish_failure_but_keeps_the_order` | The dual-write gap is real |
| `test_publish_failure_is_silent_at_http_level_but_loses_the_notification` | The HTTP symptom of that gap |

### `tests/test_architecture.py`

The suite now has 33 tests because the module/event boundary is parametrized. The new rules are as
important as the old ones:

```python
def test_modules_may_only_import_the_event_vocabulary(module: str) -> None:
    for path in _python_files(MODULES_ROOT / module):
        for imported in _imports(path):
            if imported.startswith("app.messaging"):
                assert imported == "app.messaging.events"
```

```python
def test_only_the_rabbitmq_adapter_imports_pika() -> None:
    ...
```

A module that imports `app.messaging.rabbitmq` fails. A second file that imports `pika` fails. A
service that calls `commit()` fails. The boundary is enforced, not documented.

### Where to look first

1. `app/messaging/events.py` — what a fact looks like and how it is staged.
2. `app/composition.py` — where the commit/publish order is decided.
3. `app/modules/ordering/service.py` — what the producer does and does not do.
4. `app/adapters/notification_events.py` — the consumer's own transaction.
5. `app/messaging/rabbitmq.py` — the real transport.
6. `tests/test_messaging.py` — the failure modes as executable claims.

---

## 12. Database Design

### ER diagram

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
        text description
        int price_cents
        int stock_quantity
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    ORDERING_CARTS {
        int id PK
        int customer_id
        datetime created_at
        datetime updated_at
    }

    ORDERING_CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id
        int quantity
        datetime created_at
        datetime updated_at
    }

    ORDERING_ORDERS {
        int id PK
        int customer_id
        string status
        int total_cents
        datetime created_at
        datetime updated_at
        datetime cancelled_at
    }

    ORDERING_ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id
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
        string status
        string provider
        string provider_reference
        string failure_reason
        int amount_cents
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
        text body
        string status
        datetime created_at
        datetime updated_at
    }

    ORDERING_CARTS ||--o{ ORDERING_CART_ITEMS : contains
    ORDERING_ORDERS ||--o{ ORDERING_ORDER_ITEMS : contains
    ORDERING_ORDERS ||--o{ ORDERING_PAYMENTS : has
```

### Tables and owners

| Module | Tables |
|---|---|
| `customers` | `customers_accounts` |
| `catalog` | `catalog_products` |
| `ordering` | `ordering_carts`, `ordering_cart_items`, `ordering_orders`, `ordering_order_items`, `ordering_payments` |
| `notifications` | `notifications_entries` |

The schema is **unchanged from Phase 4**. Phase 5 adds no table. That is worth stating clearly,
because the first question about event-driven architecture is often "where is the event stored?"

Answer: in this phase, nowhere durable. The collector is memory, and the broker holds the message only
until a consumer acknowledges it. If the publish fails after the commit, the event is lost. Phase 8
adds an outbox table and possibly a processed-events table; they are deliberately absent here.

### Why there is no event table yet

An outbox is not a logging feature. It is a transactional guarantee:

```sql
BEGIN;
INSERT INTO ordering_orders (...);
INSERT INTO orders_outbox (event_id, event_type, payload);
COMMIT;
```

Both rows commit or neither does. A relay can then read unsent rows, publish them, and mark them sent.
That design adds a table, a relay worker, a retry policy and a cleanup job. It is the correct production
answer, and it is large enough to deserve its own phase.

### Why notifications still have their own table

The notification is not replaced by the event. The event is the **message**, the table is the
**record**. An operator can inspect what the simulated system sent, and the API can list it. Keeping the
record also makes the eventual-consistency window observable: before the consumer commits, the table is
empty; after, it has a row.

If the notification were only a broker message, there would be no way to query history, and a consumer
that already acknowledged the message would have no durable memory of it.

### Status values

Order status:

```text
PENDING -> CONFIRMED -> SHIPPED -> DELIVERED
   |            |
   v            v
PAYMENT_FAILED CANCELLED
```

Payment status:

```text
PENDING -> SUCCESS -> REFUNDED
   |
   v
 FAILED
```

Notification type:

```text
ORDER_CREATED
ORDER_CANCELLED
```

The event type is a separate vocabulary (`order.placed`, `order.cancelled`) and deliberately not stored
in the notification row. The notification row stores the **business classification**, not the
transport name.

### Why prices are integer cents

SQLite has no exact decimal storage class, and binary floating point cannot represent `0.10` exactly.
Every amount is stored as integer minor units and converted to `Decimal` at the API edge. The event
payload follows the same rule: `amount_cents`, `unit_price_cents`, `line_total_cents`. No JSON float
ever carries money.

### Cross-module references remain plain integers

`notifications_entries.customer_id` and `order_id` are plain integers, not foreign keys. The
notifications module does not own the customers or ordering tables, and the consumer may run in a
different process or against a different database. A foreign key would be a coupling the extraction
would have to remove.

Within ordering, the foreign keys are real and stay inside the module:

- `ordering_cart_items.cart_id → ordering_carts.id`
- `ordering_order_items.order_id → ordering_orders.id`
- `ordering_payments.order_id → ordering_orders.id`

### No migrations in this phase

`create_all()` builds the schema at startup. There is no schema change in Phase 5, so there is nothing
to migrate. The outbox phase will make the migration story more interesting; this phase keeps the
database deliberately boring so the delivery change is the only variable.

---

## 13. API Endpoints and Example Requests

The HTTP contract is **exactly the same as Phases 1–4**: 14 paths and 19 operations. Keeping it
identical is what makes the architectural comparison meaningful. A client written for Phase 1 works
here unchanged.

| Method | Path | Module used | Event published |
|---|---|---|---|
| `POST` | `/api/v1/customers` | customers | — |
| `GET` | `/api/v1/customers/{customer_id}` | customers | — |
| `PATCH` | `/api/v1/customers/{customer_id}` | customers | — |
| `POST` | `/api/v1/products` | catalog | — |
| `GET` | `/api/v1/products` | catalog | — |
| `GET` | `/api/v1/products/{product_id}` | catalog | — |
| `PATCH` | `/api/v1/products/{product_id}` | catalog | — |
| `PATCH` | `/api/v1/products/{product_id}/stock` | catalog | — |
| `GET` | `/api/v1/customers/{customer_id}/cart` | ordering (+ customers) | — |
| `POST` | `/api/v1/customers/{customer_id}/cart/items` | ordering (+ customers, catalog) | — |
| `PATCH` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | ordering (+ customers, catalog) | — |
| `DELETE` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | ordering (+ customers) | — |
| `POST` | `/api/v1/customers/{customer_id}/orders` | ordering + all others | `order.placed` on success |
| `GET` | `/api/v1/customers/{customer_id}/orders` | ordering (+ customers) | — |
| `GET` | `/api/v1/orders/{order_id}` | ordering | — |
| `POST` | `/api/v1/orders/{order_id}/cancel` | ordering + catalog | `order.cancelled` |
| `PATCH` | `/api/v1/orders/{order_id}/status` | ordering | — (a future `order.shipped` belongs here) |
| `GET` | `/api/v1/customers/{customer_id}/notifications` | notifications (+ customers check) | — |
| `GET` | `/health` | shared + database | — |

The third column is unchanged. The fourth column is the new architectural surface: two operations
produce integration events, and no endpoint exposes the broker.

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
#    Without RabbitMQ the response is 201 and the notification is already recorded.
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Refill the cart and use a declined card -> HTTP 402, no event
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1}'
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 7. Cancel -> stock restored, payment refunded, order.cancelled published
curl -s -X POST $BASE/api/v1/orders/1/cancel

# 8. Fulfilment status
curl -s -X PATCH $BASE/api/v1/orders/1/status \
  -H "Content-Type: application/json" \
  -d '{"status":"SHIPPED"}'

# 9. History and notifications
curl -s "$BASE/api/v1/customers/1/orders?limit=10&offset=0"
curl -s "$BASE/api/v1/customers/1/notifications"
```

With `BROKER_BACKEND=rabbitmq`, add the worker and be prepared for a short delay between steps 5 and 9:

```bash
python -m uvicorn app.main:app --reload
python -m app.worker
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
Phase 1 created it during customer creation; Phase 4 moved that detail to the module that owns carts,
and Phase 5 keeps it there. A messaging phase should not change unrelated ownership rules.

### No endpoint returns an event

The event is an internal integration mechanism, not an API resource. There is no
`GET /events` and no webhook. Exposing the event stream would be a different product decision, with its
own authentication, retention and ordering guarantees.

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

The response is unchanged from Phase 4. It does not say whether the notification has been written,
because the order API's responsibility ends at the business transaction.

### The event published by that order

```json
{
  "event_id": "8f14e45fceea167a5a36dedd4bea2543",
  "event_type": "order.placed",
  "occurred_at": "2026-01-01T10:05:00+00:00",
  "data": {
    "order_id": 1,
    "customer_id": 1,
    "customer_name": "Ada Lovelace",
    "recipient": "ada@example.com",
    "amount_cents": 25980,
    "items": [
      {
        "product_id": 1,
        "product_name": "Mechanical Keyboard",
        "quantity": 2,
        "unit_price_cents": 12990,
        "line_total_cents": 25980
      }
    ]
  }
}
```

### The event published by cancellation

```json
{
  "event_id": "2c624232cdd221771294dfbb310aca00",
  "event_type": "order.cancelled",
  "occurred_at": "2026-01-01T10:10:00+00:00",
  "data": {
    "order_id": 1,
    "customer_id": 1,
    "customer_name": "Ada Lovelace",
    "recipient": "ada@example.com",
    "amount_cents": 25980,
    "refunded": true
  }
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

The failed order is readable through `GET /api/v1/orders/2` with status `PAYMENT_FAILED`, its payment
has `"status": "FAILED"` and `"failure_reason": "card_declined"`, stock is restored, and the cart still
has its items. No `order.placed` event was staged, so no notification appears.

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

The transaction rolled back, so no event was published.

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
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the event-driven lab.",
      "status": "SENT",
      "created_at": "2026-01-01T10:10:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

With RabbitMQ, this list can be empty immediately after checkout and then fill in. That is expected.

### `200 OK` — health

```json
{
  "status": "ok",
  "database": "ok",
  "environment": "development"
}
```

### `500 Internal Server Error` — publish failure

The lab does not define a custom HTTP body for `EventPublishError`. In practice, with the FastAPI
dependency teardown, the client may still receive the `201` that was produced before publishing. The
failure is visible in the server log and in the missing notification. That is intentionally ugly: a
direct-publish failure has no clean HTTP answer, because the business transaction already succeeded.

---
## 15. Error Handling

### One envelope for everything

Every expected business error and every validation error becomes the same JSON shape:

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

The messaging layer does not change that envelope. It adds one failure that is not an HTTP contract
error: `EventPublishError`.

### Mapping table

| Raised by | Error | HTTP | `code` |
|---|---|---|---|
| Customers/catalog/ordering | `NotFoundError` | `404` | `not_found` |
| Customers/catalog/ordering | `ConflictError` | `409` | `conflict` |
| Ordering state machine | `BusinessRuleViolation` | `409` | `invalid_transition` |
| Domain/value objects | `ValidationError` | `422` | `validation_error` or subtype |
| FastAPI/Pydantic | `RequestValidationError` | `422` | `validation_error` |
| SQLAlchemy | `IntegrityError` | `409` | `conflict` / `constraint_reason` |
| Starlette | `HTTPException` | its status | `not_found`, `method_not_allowed`, `http_error` |
| Checkout | declined payment | `402` | `payment_declined` |
| Composition root | `EventPublishError` | not mapped | server log; response may already be sent |

### The decline is still a value

`OrderingService.checkout` returns `CheckoutResult(declined=True, reason=...)`. It does not raise. The
failed order and payment must commit, and `get_scope` would roll them back if an exception escaped.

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

No event is added in this branch. The HTTP router maps the returned value to `402`.

### Validation failures

FastAPI rejects an invalid body before the router runs. A bad card shape, a negative quantity or a
missing holder never reaches a service and never stages an event. The error handler returns `422` with
a list of field errors:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {
      "errors": [
        {"loc": ["body", "payment", "card_number"], "msg": "String should match pattern ...", "type": "string_pattern_mismatch"}
      ]
    }
  }
}
```

### Atomicity on error: before the commit

Every error raised after a partial write is followed by `scope.rollback()`. For checkout that means:

- the order row is removed,
- reservations are undone,
- no payment row survives,
- the cart is unchanged,
- the collector is discarded and **no event is published**.

The tests assert the last point directly:

```python
def test_events_are_not_published_when_the_transaction_rolls_back(scope, event_bus) -> None:
    ...
    assert len(scope.events.pending) == 1
    assert event_bus.published == []

    scope.rollback()

    assert event_bus.published == []
```

### Atomicity on error: after the commit

There is no transaction left to roll back after `self.session.commit()`. If publishing fails:

- the order, stock reservation and payment are durable;
- the notification does not exist;
- the client may have already received a success response;
- the event is lost unless an operator replays it.

This is the **dual-write failure mode**, and it is not a bug in the implementation. It is the
consequence of direct publishing. Phase 8's outbox removes it by making the event part of the business
transaction.

### What the publish failure looks like in code

`AppScope.commit` catches adapter-specific exceptions and normalizes them:

```python
for event in self.events.drain():
    try:
        self.publisher.publish(event)
    except EventPublishError:
        raise
    except Exception as exc:
        raise EventPublishError(
            f"Failed to publish {event.event_type} for order {event.order_id}"
        ) from exc
```

A test uses a publisher that always raises:

```python
with pytest.raises(EventPublishError):
    scope.commit()

# The order is still there after a fresh scope is opened.
```

### Consumer failures

With the **memory bus**, the consumer runs inside `publish`. If it raises, the exception propagates
through `publish` and `AppScope.commit` wraps it in `EventPublishError`. The order remains committed and
the notification is missing. The request teardown logs the failure.

With **RabbitMQ**, the consumer runs in the worker. If the handler raises, the adapter nacks the
message:

```python
except Exception:
    logger.exception("Consumer failed for delivery_tag=%s; nacking without requeue", ...)
    _channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
```

Nacking without requeue means the message is **dropped**. There is no dead-letter queue, no retry and
no alert beyond the log. That is a deliberate simplification; a production consumer would retry with
backoff, route poison messages to a DLQ and emit a metric.

### Duplicate delivery is not handled

RabbitMQ may redeliver a message if the worker crashes after the handler commits but before the ack.
Because `notifications_entries` has no unique constraint on `event_id`, the redelivery inserts a second
row. The tests do not cover this, because the lab has no idempotency mechanism to cover. Phase 8 adds
a processed-events store and a unique key.

### Constraint races

Services pre-check duplicates, but two concurrent requests can still reach the unique e-mail constraint.
The `IntegrityError` handler logs the SQL and returns a generic `409`; it never leaks table or column
names.

### Deliberately not handled

- no retry policy for gateway failures,
- no retry or DLQ for broker failures,
- no idempotency key for checkout, cancellation or event consumption,
- no publisher confirms,
- no outbox relay,
- no reconciliation job for orders without notifications,
- no alerting on `EventPublishError`.

Each absence is labeled in the code or the exercises. The phase is honest about what it does not solve.

---

## 16. Testing Strategy

### Test layout

```text
tests/
├── domain/              34  pure entity and value-object tests
├── modules/             43  contract-level service tests on a request scope
├── api/                 39  HTTP contract, error envelope, OpenAPI parity
├── test_architecture.py 33  boundary, ownership, transaction and messaging guards
└── test_messaging.py    10  events, routing, post-commit publishing, failure modes
                        ---
                        159
```

| Suite | Count | What it proves | Dependencies |
|---|---:|---|---|
| `tests/domain` | 34 | Money, e-mail, cart rules, order state machine, stock invariants | none |
| `tests/modules` | 43 | Each module's contract behavior, cross-module checkout, decline, cancel | in-memory SQLite + fakes |
| `tests/api` | 39 | HTTP status codes, error envelope, pagination, OpenAPI parity | FastAPI + in-memory SQLite |
| `tests/test_architecture.py` | 33 | Imports, module graph, table ownership, foreign keys, commit and messaging guards | source files + metadata |
| `tests/test_messaging.py` | 10 | Event round trips, routing, post-commit publishing, rollback, dual-write failure | in-memory SQLite + memory bus |
| **Total** | **159** | | |

The count grew from 138 to 159. The new 21 tests are not all in `test_messaging.py`: the architecture
suite is parametrized over four modules and now checks the new messaging boundary as well.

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

`StaticPool` keeps one connection alive so every session sees the same database. `create_schema()` is
the same function production uses, so the tests exercise the real registration path.

### The scope fixture is the unit of integration

Module and messaging tests request an `AppScope` from the application, exactly like a request:

```python
@pytest.fixture()
def scope(application: Application) -> Iterator[AppScope]:
    request_scope = application.scope()
    try:
        yield request_scope
    finally:
        request_scope.close()
```

The scope now contains an `EventCollector` and the publisher. A test can call
`scope.ordering.checkout(...)`, inspect `scope.events.pending`, then call `scope.commit()` and assert
that the bus published. That is the cleanest way to see the two transaction boundaries.

### The event bus fixture

```python
@pytest.fixture()
def event_bus(application: Application) -> InMemoryEventBus:
    assert isinstance(application.publisher, InMemoryEventBus)
    return application.publisher
```

The default test application uses the memory bus, so the consumer is subscribed and delivering
synchronously. `event_bus.published` is the assertion surface.

### Fakes

`tests/fakes.py` provides three deterministic adapters:

- `FakeClock` returns a fixed timestamp and can advance one second at a time.
- `FakePaymentGateway` reproduces the `0002` decline rule and records charges and refunds.
- `FailingEventPublisher` records publish attempts and always raises, which makes the dual-write test
  possible without a broken broker.

Everything else is real: real SQL, real repositories, real module services, real event DTOs.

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

`tests/api/test_openapi_contract.py` locks the surface at 19 operations and 14 paths and asserts that
the checkout response documents `402`. The other API files cover:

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

With the memory backend, the notification is visible by the time the request returns. With RabbitMQ it
may not be; the test suite intentionally uses memory so the assertion is deterministic.

### The messaging suite

The ten tests are split into three groups:

**Vocabulary and adapter**

- both event types round-trip through JSON,
- the bus dispatches only to matching handlers.

**Publishing after the order transaction**

- checkout publishes exactly one `OrderPlaced` with the right order, customer, amount and lines,
- a decline publishes nothing,
- cancellation publishes `OrderCancelled` after `OrderPlaced`,
- a rollback publishes nothing,
- the consumer writes in its own transaction and a fresh scope can read the row.

**The deliberate failure**

- a failing publisher makes `commit` raise while the order and stock stay committed,
- at the HTTP edge, the client may still see `201` and the notification is lost.

The last two tests are the most valuable. They turn the dual-write problem from a paragraph in a
README into executable evidence.

### The architecture suite is not optional

A modular monolith without automated boundary checks is a folder convention. The 33 tests are the
enforcement mechanism. The new messaging rules:

| Rule | Test |
|---|---|
| Modules import only `app.messaging.events` | `test_modules_may_only_import_the_event_vocabulary` |
| Modules never import a broker adapter or outer layer | `test_modules_do_not_import_broker_adapters_or_outer_layers` |
| Only the RabbitMQ adapter imports `pika` | `test_only_the_rabbitmq_adapter_imports_pika` |
| Event DTOs and broker ports are framework-free | `test_event_vocabulary_and_broker_ports_are_framework_free` |
| Ordering does not depend on notifications | `test_ordering_does_not_depend_on_notifications` |
| Module services still never commit | `test_module_services_never_commit` |

The pre-existing rules remain:

| Rule | Test |
|---|---|
| Cross-module imports go through `contract` | `test_module_cross_imports_only_the_contract` |
| Contracts are self-contained | `test_contracts_do_not_depend_on_other_module_contracts` |
| The module graph is acyclic | `test_module_dependency_graph_is_acyclic` |
| The API imports contracts only | `test_api_edge_imports_only_module_contracts` |
| The shared kernel does not know modules | `test_shared_kernel_does_not_know_about_modules_or_outer_layers` |
| Domain, contracts, rules and ports are framework-free | `test_domain_contract_rules_and_ports_are_framework_free` |
| Every table is prefixed by owner | `test_every_table_is_prefixed_with_its_owner` |
| No cross-module foreign keys | `test_no_foreign_key_crosses_a_module_boundary` |

### Running the tests

```bash
pytest
# or
python -m pytest -q
```

Expected result:

```text
159 passed
```

### What the suite proves

- Every Phase 4 business behavior still works.
- Checkout publishes exactly one `OrderPlaced` after the order is committed.
- A decline and an insufficient-stock rollback publish nothing.
- Cancellation publishes `OrderCancelled` with the refund flag.
- A consumer runs in its own transaction and can be read from a fresh scope.
- A publish failure leaves the order and stock durable and loses the notification.
- Modules cannot import a broker adapter, and only one file imports `pika`.
- The API surface is still 19 operations on 14 paths.

### What the suite does not prove

- That RabbitMQ is reachable or correctly configured. The RabbitMQ adapter is exercised by reading and
  by a compile/import check, not by an integration test against a live broker.
- That a redelivered event is deduplicated. It is not.
- That a lost event is recoverable. It is not, without an outbox.
- That the worker survives malformed messages. It nacks and drops them.

Those gaps are the next phases' work, not hidden failures.

### A note about the deprecation warning

Starlette's `TestClient` emits a warning about `httpx` versus `httpx2`. It is harmless and unrelated to
the architecture. Pinning a newer `httpx` or switching the test client removes it.

---

## 17. How to Run Locally

### Requirements

- Python 3.12 or newer
- `pip`
- No Docker, no external database
- RabbitMQ only if you want the real broker path; the default memory backend needs nothing

### Windows (PowerShell)

```powershell
cd 05-event-driven
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# tests
python -m pytest -q

# API with the default in-memory bus
python -m uvicorn app.main:app --reload
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
cd 05-event-driven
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

The first start creates `ecommerce.db` with the same eight tables as Phase 4. There is one API process,
one Uvicorn worker and one database file.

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

BROKER_BACKEND=memory
BROKER_URL=amqp://guest:guest@localhost:5672/%2F
BROKER_EXCHANGE=ecommerce.events
BROKER_NOTIFICATION_QUEUE=ecommerce.notifications
BROKER_TIMEOUT_SECONDS=5
```

| Setting | Default | Meaning |
|---|---|---|
| `BROKER_BACKEND` | `memory` | `memory` or `rabbitmq` |
| `BROKER_URL` | `amqp://guest:guest@localhost:5672/%2F` | AMQP URL used by `pika` |
| `BROKER_EXCHANGE` | `ecommerce.events` | Durable topic exchange name |
| `BROKER_NOTIFICATION_QUEUE` | `ecommerce.notifications` | Durable queue consumed by the worker |
| `BROKER_TIMEOUT_SECONDS` | `5` | Blocked-connection timeout |

`Settings` loads from environment variables or `.env`, and `get_settings()` caches one instance per
process.

### Where the event path shows up at runtime

Nothing in the startup command mentions events; that is the point. The modularity and the messaging are
inside the process:

```text
uvicorn app.main:app
└── create_app()
    └── build_application()
        ├── four module services
        ├── one EventCollector per request
        ├── InMemoryEventBus (default) or RabbitMQEventBus
        └── one SQLAlchemy session per request
```

To see the boundary, open the Swagger UI and note that the API surface is identical to the earlier
phases. Then read `app/modules/ordering/service.py` and confirm there is no broker import.

### Memory mode: the five-minute tour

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

# 3. the notification already exists
curl -s localhost:8000/api/v1/customers/1/notifications

# 4. decline path publishes no event
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1}'
curl -s -X POST localhost:8000/api/v1/customers/1/orders -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'
curl -s localhost:8000/api/v1/customers/1/notifications

# 5. cancellation publishes a second event
curl -s -X POST localhost:8000/api/v1/orders/1/cancel
curl -s localhost:8000/api/v1/customers/1/notifications
```

### RabbitMQ mode

The lab does not install RabbitMQ. On a machine where it is available:

```bash
# terminal 1 - broker is assumed to be running already
# terminal 2 - API
export BROKER_BACKEND=rabbitmq
python -m uvicorn app.main:app --reload

# terminal 3 - worker
export BROKER_BACKEND=rabbitmq
python -m app.worker
```

PowerShell:

```powershell
$env:BROKER_BACKEND = "rabbitmq"
python -m uvicorn app.main:app --reload
```

In a second terminal:

```powershell
$env:BROKER_BACKEND = "rabbitmq"
python -m app.worker
```

Then run the same curl flow. The checkout returns `201` before the worker writes the notification. Poll
the notifications endpoint to see it appear.

**Start the worker before checkout traffic.** The producer declares the exchange but not the queue; the
worker declares and binds the queue. If no queue is bound when a message is published, RabbitMQ drops
it.

### Reporting counts

On this machine the suite reports **159 passed, 1 warning**. The warning is the Starlette/httpx
deprecation note described above.

---
## 18. Common Mistakes

### 1. Publishing inside the transaction

```python
# wrong: the broker can accept a fact the database later rolls back
self.session.add(order)
self.publisher.publish(OrderPlaced(...))
self.session.commit()
```

Publish after the commit. Phantom events are worse than lost events, because consumers cannot tell that
the fact was never true.

### 2. Forgetting that publish-after-commit is not a complete solution

```python
# honest but incomplete: commit succeeds, publish fails, the event is gone
self.session.commit()
self.publisher.publish(event)
```

This is the phase's deliberate position, not a production answer. An outbox is how the gap closes.
Pretending the gap does not exist is the mistake.

### 3. Letting a module import a broker adapter

```python
# wrong: ordering now depends on the transport
from app.messaging.rabbitmq import RabbitMQEventBus
# wrong: the module knows how events are delivered
from app.messaging.memory import InMemoryEventBus
```

Modules may import `app.messaging.events` and nothing else from the messaging package. The architecture
test enforces it.

### 4. Letting a module commit

```python
# wrong: the order commits before stock or payment, and the request can no longer roll back
self.session.commit()
```

Module services and repositories still call `flush()`, never `commit()`. The composition root owns the
request boundary; the consumer adapter owns the delivery boundary.

### 5. Reusing the request session in a consumer

```python
# wrong: the consumer shares a transaction that is already closed or about to close
def __call__(self, event):
    NotificationService(self.request_session, ...)
```

Open a fresh session from `Application.new_session`. A consumer may run in a worker that never saw the
request.

### 6. Making the event a command

```python
# wrong: the event tells the consumer what to do
class SendOrderConfirmation:
    ...
```

An event states a fact: `OrderPlaced`. The consumer decides that a confirmation e-mail is the right
reaction. A command in event clothing creates a hidden coupling.

### 7. Naming events in the present or imperative

```python
# wrong
class PlaceOrder: ...
class SendEmail: ...
```

Use the past tense: `OrderPlaced`, `OrderCancelled`. A fact has already happened and cannot be rejected.

### 8. Making event DTOs mutable

```python
# wrong: a consumer can rewrite the fact, and equality becomes unreliable
@dataclass
class OrderPlaced:
    order_id: int
```

Use `@dataclass(frozen=True, slots=True)`. Events are values.

### 9. Sending a thin event and calling back into the producer

```python
# wrong: the consumer now needs ordering's database, so the event bought nothing
event = OrderPlaced(event_id=..., order_id=42)
# consumer:
order = ordering_client.get_order(42)
```

Carry the facts the consumer needs. `OrderPlaced` includes the customer name, recipient, amount and
lines for exactly this reason.

### 10. Sending the whole aggregate

```python
# wrong: internal status, ORM fields and provider references leak into a public contract
payload = order.__dict__
```

An integration event is a public contract, not a serialized database row. Select the fields another
context may legitimately see.

### 11. Forgetting the event id

An event without a stable id cannot be traced, deduplicated or reconciled. `event_id` is part of the
envelope and becomes the RabbitMQ `message_id`.

### 12. Assuming exactly-once delivery

RabbitMQ is at-least-once. A crash between the consumer commit and the ack causes a redelivery. Without
an idempotency key, the notification is duplicated. Say "effectively once" only when the consumer is
idempotent.

### 13. Assuming immediate consistency

```python
# wrong: with RabbitMQ the worker may not have consumed the event yet
checkout(...)
notifications = get_notifications(customer_id)
assert notifications.total == count_before + 1
```

That assertion is valid in memory mode and invalid in RabbitMQ mode. Tests that need determinism use the
memory bus; production clients must tolerate a delay.

### 14. Swallowing publish errors

```python
# wrong: the order succeeded, the notification is lost, and nobody knows
try:
    self.publisher.publish(event)
except Exception:
    pass
```

Let `EventPublishError` surface to the log or the caller. A silent loss is worse than a noisy failure.

### 15. Acknowledging before the consumer commits

```python
# wrong: a crash after ack loses the message forever
channel.basic_ack(delivery_tag=method.delivery_tag)
handler(event)
```

Acknowledge only after the handler returns and its transaction commits.

### 16. Nacking with requeue on a poison message

```python
# wrong: an always-failing message loops forever
channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
```

The lab nacks without requeue, which loses the message but avoids an infinite loop. A production system
uses a retry count and a dead-letter queue.

### 17. Treating the in-memory bus as production infrastructure

The memory bus lives in one process. It cannot deliver to a worker, survive a restart, or fan out to a
second service. It exists for deterministic tests and a zero-infrastructure local run.

### 18. Testing only the memory path

The memory path proves the architecture, not the transport. At minimum, read the RabbitMQ adapter and
verify that a broker-unavailable error becomes `EventPublishError`. The lab's suite only exercises the
memory path because RabbitMQ is not installed.

### 19. Declaring the queue only in the consumer and expecting earlier messages

The publisher declares the exchange; the worker declares the queue and bindings. A message published
before the binding exists is dropped. Start the worker first, or provision topology before producers.

### 20. Publishing to the wrong routing key

```python
# wrong: the consumer is bound to order.placed, so this message never arrives
routing_key="OrderPlaced"
```

Use `event.event_type`, which is `order.placed`. Keep the producer and the binding in one vocabulary.

### 21. Sharing one queue between different consumer groups

A queue is a consumer group. If two services need the same event, give each its own queue bound to the
exchange. Sharing one queue makes them compete and split the messages.

### 22. Changing the event schema without a plan

Adding a required field breaks old consumers; renaming a field breaks parsers. The envelope has no
version field in this phase. A production change needs a version, a tolerant reader or a coordinated
deploy.

### 23. Making the event payload carry Pydantic or ORM objects

```python
# wrong: the wire format leaks the producer's framework
payload = OrderRead.model_dump()
```

Events are plain dataclasses with JSON-compatible fields. The transport should not know about Pydantic
or SQLAlchemy.

### 24. Putting business logic in the consumer adapter

The consumer maps an event to a module call. It does not calculate totals, decide cancellation rules or
write SQL. Those belong to the module service. If the adapter grows an `if` about business state, the
logic is in the wrong place.

### 25. Expecting cancellation to publish when the transition loses

A concurrent cancellation receives `409 concurrent_update` and stages no event. Only the request that
actually moved the order from `CONFIRMED` to `CANCELLED` publishes `OrderCancelled`. Publishing on every
attempt would create duplicate facts.

### 26. Forgetting the customer check on the notifications read

The notifications module deliberately knows nothing about customers. The HTTP edge checks
`scope.customers.get(customer_id)` first so an unknown customer still returns `404`. Remove that check
and the endpoint returns an empty `200` for a customer that does not exist, breaking the API contract.

### 27. Weakening a guard test to make a shortcut compile

If importing a broker adapter inside a module is convenient, the correct response is to move the call to
the composition root, not to delete the architecture test. The test is the architecture.

---

## 19. Advantages

1. **The checkout transaction is smaller.** It no longer contains notification work. The business
   critical path writes only what the order itself needs.
2. **The dependency is inverted.** Ordering publishes a fact; notifications subscribes. Ordering no
   longer imports the notifications contract.
3. **The consumer can fail independently.** A notification failure does not roll back an order that was
   paid for.
4. **The producer can add consumers without editing its code.** A new subscriber binds a queue to the
   exchange.
5. **The payload is extraction-ready.** `OrderPlaced` is already JSON with everything the consumer needs;
   moving the consumer to a worker changes the transport, not the producer.
6. **The business write stays atomic.** Order, stock and payment still share one transaction, so
   overselling and partial orders remain impossible.
7. **The design is testable without a broker.** Ports plus a deterministic memory bus make the success
   and failure paths ordinary unit/integration tests.
8. **The failure mode is visible.** The dual-write gap is not hidden behind a retry library; the tests
   show exactly what survives and what is lost.
9. **The API does not change.** Clients keep the same 19 operations; only delivery timing changes.
10. **The messaging boundary is enforced.** Modules cannot import a broker adapter, and only one file
    imports `pika`.

---

## 20. Disadvantages

1. **Eventual consistency is harder to reason about.** A client can observe an order without its
   notification. Every read path must tolerate the window.
2. **A lost event is silent.** Direct publishing after the commit cannot guarantee delivery. Without an
   outbox, an operator has no durable record to replay.
3. **Duplicates are possible.** At-least-once delivery plus a non-idempotent consumer equals duplicate
   notifications.
4. **More moving parts.** There is an event vocabulary, two adapters, a consumer, a worker and five new
   settings.
5. **More failure modes.** Broker down, queue unbound, worker down, handler throws, process dies after
   commit, process dies before ack.
6. **Operational knowledge is required.** Exchanges, queues, bindings, durability, acknowledgements and
   prefetch are now part of the system.
7. **Debugging is less linear.** A request no longer contains the whole story; the rest is in a broker
   and a worker log.
8. **Testing the real transport is expensive.** The suite uses the memory bus; the RabbitMQ adapter is
   not covered by an integration test here.
9. **The event schema becomes a contract.** Changing it needs coordination, versioning and tolerant
   readers.
10. **More code for the same HTTP behavior.** Phase 5 is larger than Phase 4 and exposes the same API.
    The extra code buys decoupling, not features.

### The honest trade-off

Phase 4 chose strong consistency and a shorter architecture. Phase 5 chooses a smaller transaction and a
looser coupling. Neither is free. The right question is not "which is better?" but "which side effect
must be immediate, and which can be eventually consistent?"

A confirmation e-mail can wait. A stock reservation cannot. Phase 5 draws that line explicitly.

---

## 21. When Should We Use This Architecture?

Use an event-driven design when:

- a side effect may be delayed without changing the user's decision (e-mail, analytics, search index,
  recommendation refresh),
- more than one consumer will eventually care about the same fact,
- the producer and the consumer are owned by different teams or will be deployed separately,
- a third-party integration is slow or unreliable and must not block the business transaction,
- you need a durable buffer for bursts, or the ability to replay facts,
- you are already prepared to operate a broker and monitor its queues,
- eventual consistency is acceptable for the affected read paths,
- you can make consumers idempotent and you have a plan for poison messages.

The strongest signal is **multiple consumers with independent failure domains**. A single consumer that
must always succeed immediately is usually a synchronous call in disguise.

---

## 22. When Should We NOT Use This Architecture?

Do not introduce events when:

- the side effect must be part of the same atomic decision (payment capture, stock reservation),
- there is exactly one consumer and it must run immediately,
- the team cannot operate a broker,
- the business cannot tolerate any delay or duplicate,
- a simple function call and one transaction already meet the requirements,
- the only reason is "microservices are modern",
- you have no idempotency and no plan to add it, but the operation is not naturally idempotent,
- debugging and traceability are already weak; a broker will make them worse,
- the payload would duplicate large parts of the database and no one owns its schema.

A modular monolith with one transaction is often the better answer. Phase 4 is not a mistake to be
corrected; it is the baseline Phase 5 deliberately departs from.

---

## 23. Comparison with Previous Implementations

### Where Phase 5 sits

| Dimension | Phase 1 Layered | Phase 2 Clean | Phase 3 Hexagonal | Phase 4 Modular Monolith | Phase 5 Event-Driven |
|---|---|---|---|---|---|
| Organizing principle | Technical layers | Concentric dependency rule | Core plus adapters | Business capabilities | Capabilities plus asynchronous integration |
| Public surface | Service classes | Use-case classes | 18 driving ports | One `contract.py` per module | Contracts plus integration events |
| Cross-feature access | Any service may use any repository | Any use case may use any repository | Any use case may use any port | Only another module's contract | Contract for reads; events for side effects |
| Data ownership | One schema | One schema | One schema | Prefixed tables per module | Same tables; consumer writes its own |
| Cross-module references | Foreign keys | Foreign keys | Foreign keys | Plain integer IDs | Plain IDs; self-contained event payloads |
| Transaction boundary | Service commits | Unit of work commits | Unit of work commits | Request scope commits once | Business write commits; consumer commits separately |
| Notification delivery | Synchronous in request | Synchronous in request | Synchronous in request | Synchronous in request | Asynchronous event |
| Consistency | Strong | Strong | Strong | Strong | Eventual for notifications |
| Deployables | 1 | 1 | 1 | 1 | 1 API + optional worker |
| Transports | HTTP | HTTP | HTTP + CLI | HTTP | HTTP + broker |
| Test count | 87 | 118 | 161 | 138 | 159 |
| Main new lesson | Separation of concerns | Dependency inversion | Ports and substitutability | Feature ownership and enforceable seams | Asynchronous integration and eventual consistency |
| Best fit | Simple CRUD with rules | Domain-heavy single product | Multiple transports or providers | Growing product with several capabilities | A side effect with independent consumers or a future split |

All five expose the same 19 operations on 14 paths. That is what makes the rows comparable: the API is
a constant, so the differences are architectural, not functional.

### Measured size, Phase 4 versus Phase 5

| Metric | Phase 4 Modular Monolith | Phase 5 Event-Driven |
|---|---:|---:|
| Application files | 62 | 69 |
| Application lines (total) | 3,891 | 4,672 |
| Application lines (non-blank) | 3,159 | 3,785 |
| Test files | 24 | 25 |
| Test lines (total) | 2,173 | 2,635 |
| Test lines (non-blank) | 1,635 | 2,014 |
| Tests | 138 | 159 |

Phase 5 is about **20% larger in non-blank application lines** and **23% larger in non-blank test
lines**, for exactly the same HTTP behavior. The growth is seven new application files, one new test
file and 21 new tests. That is the honest cost of an asynchronous seam.

The line counts are not a quality score. They show that decoupling is not free: an event vocabulary,
two adapters, a consumer and a worker must all be written and tested.

### What actually improved

1. **The checkout transaction no longer contains notification work.** The order path is shorter and
   the response no longer waits for a side effect.
2. **Ordering does not depend on notifications.** The dependency now points at a shared vocabulary, and
   the consumer points at the same vocabulary.
3. **The consumer owns its transaction.** A notification failure can be retried or investigated without
   rolling back a paid order.
4. **The event payload is extraction-ready.** It is serializable, self-contained and transport-neutral.
5. **The failure mode is explicit.** The tests show a committed order with a lost notification, which is
   the exact problem an outbox solves.
6. **The broker is behind a port.** Tests and local runs need no infrastructure.

### What got harder

1. **The system is eventually consistent.** A client can see an order before its confirmation.
2. **Lost events have no recovery.** There is no outbox and no replay tool.
3. **Duplicates have no defense.** There is no idempotency store.
4. **There are more failure modes.** Broker, queue binding, worker, handler, ack, redelivery.
5. **There is more operational surface.** Five settings and a second process.
6. **The event schema is a public contract.** It needs the same care as the HTTP API.
7. **The real transport is not integration-tested.** The memory bus proves the design, not RabbitMQ.

### Synchronous versus asynchronous, concretely

```text
Synchronous (Phase 4)
---------------------
checkout()
  write order
  reserve stock
  charge card
  write notification
  commit
return 201

Asynchronous (Phase 5)
----------------------
checkout()
  write order
  reserve stock
  charge card
  stage OrderPlaced
  commit
publish OrderPlaced
return 201
                         consumer()
                           write notification
                           commit
```

The first has one failure domain and one consistency guarantee. The second has two of each, connected by
a message. The second is not "more advanced"; it is appropriate when the notification may be delayed.

### Queue versus event bus, concretely

| Question | Queue | Event bus |
|---|---|---|
| Delivery target | One worker in a group | Every subscribed consumer group |
| Typical use | Work distribution | Facts and notifications |
| Failure isolation | A failed job is retried by another worker | Each consumer fails independently |
| Lab implementation | RabbitMQ queue + manual ack | `EventPublisher` / `EventSubscriber` ports |
| Lab topology | One durable queue | Topic exchange + one queue per consumer |

The lab uses a queue to implement an event bus with one consumer. A second consumer would add a second
queue bound to the same exchange.

### Direct publish versus outbox

| Aspect | Phase 5 direct publish | Phase 8 outbox |
|---|---|---|
| Event durability | Broker only | Database row plus broker |
| Crash after commit | Event lost | Relay retries on restart |
| Business transaction | Commit, then publish | Business rows plus event row, one commit |
| Extra table | none | yes |
| Extra process | none | relay worker |
| Duplicate risk | at-least-once | at-least-once, plus dedup |
| Complexity | lower | higher |
| Correctness | best effort | at-least-once with recovery |

The outbox does not make delivery exactly-once. It makes the event **durable and retryable**. That is
the property Phase 5 lacks.

### The extraction seams

```mermaid
flowchart LR
    subgraph Today["Phase 5: one API process + optional worker"]
        OM["ordering module"]
        CM["customers module"]
        KM["catalog module"]
        NM["notifications module"]
        EV["event vocabulary<br/>OrderPlaced, OrderCancelled"]
        BUS["memory bus or RabbitMQ"]
        DB[("one SQLite schema<br/>prefixed tables")]

        OM -->|"Customers contract"| CM
        OM -->|"Catalog contract"| KM
        OM -->|"append event"| EV
        EV --> BUS
        BUS -->|"consume"| NM
        OM --> DB
        CM --> DB
        KM --> DB
        NM --> DB
    end

    subgraph Later["Phase 6: services"]
        OS["ordering service"]
        CS["customers service"]
        KS["catalog service"]
        NS["notifications service"]
        MQ[["broker"]]
        ODB[("ordering DB")]
        CDB[("customers DB")]
        KDB[("catalog DB")]
        NDB[("notifications DB")]

        OS -->|"HTTP"| CS
        OS -->|"HTTP"| KS
        OS -->|"event"| MQ
        MQ -->|"event"| NS
        OS --> ODB
        CS --> CDB
        KS --> KDB
        NS --> NDB
    end

    Today -. "the event already crosses a process boundary" .-> Later
```

The event seam is why Phase 6 can split the modules without redesigning the notification flow. The event
already has a serialized payload, a routing key and a consumer that owns its transaction. What changes is
the transport endpoint, not the shape of the fact.

What does **not** survive is the shared checkout transaction for stock. Ordering and catalog still need
a synchronous call (or a saga) because a customer cannot be told "order placed" before stock is
reserved. Phase 8's saga work addresses the distributed version of that problem.

### Honest conclusion

Phase 4 asked "who owns this decision and this data?" Phase 5 asks a different question: "does this
effect have to happen before the user gets an answer?"

The answer for a confirmation e-mail is no. The answer for stock reservation and payment approval is
yes. A good event-driven design is not "make everything asynchronous"; it is drawing the consistency
boundary at the right place and being explicit about the consequences on both sides.

The most useful outcome of comparing Phase 4 and Phase 5 is seeing that an event is not free
decoupling. It is a trade: a smaller transaction and an inverted dependency, paid for with eventual
consistency, duplicate risk and a lost-event gap that only an outbox closes.

---
## 24. Advanced Learning Exercises

1. **Watch the window.** Run with `BROKER_BACKEND=rabbitmq` and a running worker. Check out, then poll
   the notifications endpoint every 100 ms. Measure how long the eventual-consistency window lasts when
   the worker is already running, and again after stopping the worker for ten seconds. What does the
   client see in each case?

2. **Kill the worker between commit and ack.** Add a temporary `time.sleep` after the consumer commits
   but before the RabbitMQ ack, then stop the worker process during that sleep. Restart it and inspect
   the notification table. How many rows exist? Explain why this is at-least-once, not exactly-once.

3. **Make the consumer idempotent.** Add an `event_id` column with a unique constraint to
   `notifications_entries`, or add a small `processed_events` table. Re-run the redelivery experiment.
   Which layer owns the deduplication decision: the consumer adapter, the notifications module or the
   database?

4. **Build a minimal outbox.** Add an `ordering_outbox` table with `event_id`, `event_type`, `payload`
   and `published_at`. Write the event in the same transaction as the order. Add a relay that reads
   unpublished rows and publishes them. Kill the process between commit and publish and prove that the
   notification eventually arrives.

5. **Break the commit order.** Move `self.publisher.publish(event)` above `self.session.commit()` in
   `AppScope.commit`, then make the transaction fail after publishing. Which existing test catches the
   phantom event? If no test catches it, write one.

6. **Delete the event vocabulary guard.** Change a module to import `app.messaging.memory` and run the
   architecture suite. Record the exact failure message. Then route the behavior through the composition
   root instead.

7. **Swap the transport.** Implement a second `EventPublisher` using `asyncio.Queue` or a file-backed
   queue. Keep the same event DTOs and the same `AppScope.commit`. What changes in the application, and
   what does not? Which properties of RabbitMQ are hardest to reproduce?

8. **Add a second consumer.** Create a small `audit` adapter that appends every event to a text file.
   With RabbitMQ, give it its own queue bound to the same exchange. Prove that both consumers receive
   every event. Why must they not share one queue?

9. **Add `OrderShipped`.** Publish an event when the status transitions to `SHIPPED`. Update the
   notification consumer or add a shipping consumer. What fields does the event need? Should it include
   the tracking number, and who owns that number?

10. **Make the event thinner and then fatter.** Remove `items` from `OrderPlaced` and see what a
    warehouse consumer would have to do. Then add the full payment provider reference and argue why it
    does not belong in this event. Find the middle ground and justify it.

11. **Version the event.** Add `"version": 1` to the envelope and make `from_message` accept version 1
    only. Then add a required field in a hypothetical version 2 and design a tolerant reader. What
    happens to an old consumer during a rolling deploy?

12. **Publish a poison message.** Send a message with an unknown `event_type` or malformed JSON to the
    notification queue. Observe the nack-without-requeue behavior. Add a dead-letter queue and a retry
    counter. When should a message be retried, and when should it be parked?

13. **Measure the latency.** Compare the checkout response time in memory mode and RabbitMQ mode with
    the worker running and stopped. Which part of the request changed? Is the difference the broker, the
    consumer or the transaction boundary?

14. **Reconcile lost events.** Write a small script that finds confirmed orders without a notification.
    Run it after forcing a publish failure. What information would you need to replay the event
    correctly: the order row alone, or an outbox row? Explain the difference.

15. **Design Phase 6.** Sketch the move from modules to services. Which calls stay synchronous (customer
    lookup, stock reservation, payment) and which become events (notification, audit, analytics)? What
    new failure modes appear when stock reservation crosses a network? Bring the sketch to the next phase
    and compare it with the implementation.

---

## Start Here

← [Phase 4 — Modular Monolith](../04-modular-monolith/README.md) · [Lab Home](../README.md) · [Türkçe](README.tr.md)

**Next:** [Phase 6 — Microservices](../06-microservices/README.md) · [Türkçe](../06-microservices/README.tr.md)
