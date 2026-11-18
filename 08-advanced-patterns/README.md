# Phase 8 - Advanced Patterns

> The same e-commerce order system, implemented an eighth time. This time the Phase 5 event-driven
> monolith is hardened with four patterns: a transactional outbox, a durable checkout saga, HTTP request
> idempotency and cache-aside Redis caching. The public HTTP API is still exactly the same nineteen
> operations across fourteen paths; OpenAPI now also documents an optional `Idempotency-Key` header on
> mutating operations.

```text
Architecture:   event-driven modular monolith hardened with four infrastructure patterns
Database:       sqlite:///./data/advanced.db   (one file, module-prefixed business tables)
Infrastructure: outbox_messages, processed_events, saga_instances, idempotency_records
Delivery:       at-least-once; consumers deduplicate by (event_id, consumer)
Defaults:       in-memory event bus and in-memory cache - no broker or Redis required
Optional:       BROKER_BACKEND=rabbitmq (pika), CACHE_BACKEND=redis (redis)
Tests:          189 passed, 1 harmless Starlette/httpx deprecation warning
Measured size:  90 application .py / 5,625 non-blank lines; 29 test .py / 2,825 non-blank lines
```

Previous phase: [Phase 7 - CQRS](../07-cqrs/README.md)  
Next phase: none - this is the final phase of the lab.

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

What changes in Phase 8 is **not** the feature list. It is the reliability of the mechanisms behind it.
This phase starts from the Phase 5 event-driven modular monolith and hardens four weak points:

| Pattern | The Phase 5 weakness it fixes | Where it lives |
|---|---|---|
| Transactional outbox | After commit, a broker failure lost the event | `app/outbox/`, `AppScope.commit()` |
| Durable checkout saga | Checkout progress existed only in a request stack; a crash lost the workflow | `app/saga/`, `SagaOrdering` |
| HTTP request idempotency | A retried POST could create a second customer or a second charge | `app/infrastructure.py`, `app/idempotency/` |
| Cache-aside GET caching | Every GET repeated the same database work | `app/infrastructure.py`, `app/cache/` |

The four patterns are **infrastructure**, not new business features. Modules keep the same contracts,
routers keep the same DTOs, and clients keep the same URLs. A client that worked against Phases 1-7
works against Phase 8 without a code change.

### The business capabilities, unchanged

- `POST /api/v1/customers` - create a customer and an empty cart;
- `PATCH /api/v1/customers/{id}` - change name, e-mail or phone with PATCH semantics;
- `POST/PATCH /api/v1/products...` - manage the catalog and stock;
- cart line add/update/remove;
- checkout with a simulated gateway (cards ending in `0002` are declined);
- order cancellation with refund and stock restoration;
- fulfilment status transitions `CONFIRMED -> SHIPPED -> DELIVERED`;
- notification reads for simulated e-mails.

### What is new in this phase

1. **One event row per fact, committed with the data.** `AppScope.commit()` calls
   `flush_events_to_outbox()` before `session.commit()`. The event is durable even if the broker is down.
2. **A relay that retries.** `OutboxRelay` publishes committed rows, records failures and never lets one
   poison row block the rest of the batch. `OUTBOX_RELAY_MODE=sync` drains after each HTTP commit;
   `worker` leaves rows for `python -m app.relay`.
3. **Consumer idempotency.** `NotificationEventConsumer` writes a `processed_events` marker in the same
   transaction as the notification, so at-least-once delivery does not produce duplicate e-mails.
4. **A durable saga.** Checkout is four separately committed steps with an explicit compensation path.
   `SAGA_PAUSE_AFTER=CHARGE_PAYMENT` simulates a crash; `python -m app.recover` resumes from the row.
5. **Keyed mutations.** `Idempotency-Key` makes a retried request replay the original response,
   including a 402 decline, without charging twice. Reusing a key for another request returns 409.
6. **Cache-aside GETs.** Only `GET /api/v1/...` responses are cached, with `X-Cache: HIT/MISS`,
   a 30-second default TTL and conservative prefix invalidation after successful mutations.
7. **A richer health probe.** `/health` now reports `database`, `cache`, `outbox_relay` and
   `environment`, not just a single `ok` flag.

### Scope boundaries

- one Python process, one HTTP edge, one SQLite file;
- module prefixes for business tables (`customers_`, `catalog_`, `notifications_`, `ordering_`);
- four unlinked infrastructure tables with no foreign keys;
- memory adapters are the default: no RabbitMQ and no Redis are required;
- pika and redis are optional dependencies used only inside their adapters;
- no Alembic - `create_all()` builds every schema at startup;
- the same nineteen operations, the same DTO shapes and the same error envelope as earlier phases.

---

## 2. What Problem Does This Architecture / Pattern Solve?

Phase 5 already separated modules and published events. It still had four gaps that only appear when
something fails. This phase closes each one with a specific, testable mechanism.

### Problem 1: publishing after commit is a dual write

In Phase 5, a service committed business data and then published the event from request teardown. If the
broker was unavailable, the order existed and the notification did not.

```python
# Phase 5 shape: two operations, no shared guarantee.
session.commit()          # the order is now durable
publisher.publish(event)  # this can fail - the fact is gone
```

There is no rollback for a commit that already happened. An outbox turns the event into data:

```python
# Phase 8 shape: one commit carries both.
self.flush_events_to_outbox()   # outbox_messages row added in this transaction
self.session.commit()           # data and fact become durable together
```

Delivery can still fail later, but now it is a retryable query over pending rows, not a lost fact.

### Problem 2: a multi-step workflow has no memory

Phase 5 checkout reserved stock, created an order and charged inside one request. A crash after the
charge but before the response left no durable record of where the workflow had stopped. Phase 6 had
compensations, but the decision lived in a stack frame.

```text
Crash after charge, before response:
  stock reserved?     yes, but who remembers which lines?
  order created?      yes, but under which id?
  payment charged?    yes, but with which provider reference?
  safe to retry?      no - a retry could charge again
```

A saga stores those answers in `saga_instances.payload_json`. Recovery reads the row, not the dead
request, and either confirms using the stored gateway reference or compensates without inventing a
payment.

### Problem 3: a retried mutation is a second mutation

Network clients retry. Without an idempotency key they cannot distinguish "the first POST did not reach
the server" from "the first POST succeeded but the response was lost". Retrying checkout can charge a
card twice; retrying customer creation can fail on a duplicate e-mail or create a second record.

```text
POST /customers {"email": "ada@example.com"}  -> 201 (response lost)
POST /customers {"email": "ada@example.com"}  -> 409 duplicate
# The client does not know whether the first attempt succeeded.
```

With `Idempotency-Key: create-ada`, the second request is recognised and the stored 201 response is
replayed. The fingerprint includes method, path and raw body, so the same key cannot silently swap one
mutation for another.

### Problem 4: repeated reads repeat the same work

Product and cart GETs are cheap in SQLite, but in a real system they are the requests that dominate
traffic. Serving them from a cache avoids the query and returns the exact same serialized bytes. The
price is invalidation: a product update must evict product and cart families, otherwise a shopper sees
yesterday's price.

### The anti-patterns this phase exists to prevent

> Publishing an event after a successful commit and calling it "event-driven reliability".  
> Keeping a distributed workflow in local variables and calling it "a saga".  
> Retrying a POST with no idempotency key and calling it "client resilience".  
> Caching GETs with no invalidation policy and calling it "performance".

### What they buy and cost, concretely

They answer four questions with durable state: "did this fact survive?" is a query over `outbox_messages`,
"where did checkout stop?" is a `saga_instances` row, "did this request run?" is an idempotency lookup, and
"can this read be cheaper?" is `X-Cache: HIT`. The price is four new tables and two optional dependencies;
at-least-once delivery requiring idempotent consumers; compensation code kept correct as steps change; key
management; and deliberately conservative, occasionally wasteful invalidation.

### WHY / WHAT / HOW / WHEN

| Question | Answer |
|---|---|
| **Why** | Because commit-then-publish, in-memory workflow state, unkeyed retries and uncached reads all fail in ordinary production conditions. |
| **What** | Four edge/infrastructure patterns layered on the Phase 5 monolith, without changing a single public operation. |
| **How** | Data and outbox rows commit together; a relay retries; a saga row drives recovery; middleware replays keyed mutations and caches safe GETs. |
| **When** | When failure modes must be observable and recoverable, even though the happy path looked fine already. |

---

## 3. What Is the Architecture?

```mermaid
flowchart LR
    Client[HTTP client] --> MW[AdvancedPatternsMiddleware]
    MW -->|cached GET HIT| Client
    MW -->|Idempotency-Key replay| Client
    MW -->|GET MISS / mutation| API[FastAPI routers]
    API --> Scope[AppScope<br/>one session, one transaction]
    Scope --> Mods[Module contracts<br/>customers catalog ordering notifications]
    Mods --> DB[(advanced.db<br/>business tables)]
    Scope -->|flush_events_to_outbox before commit| OB[(outbox_messages)]
    Scope -->|commit| DB
    Scope --> Relay[OutboxRelay]
    OB --> Relay
    Relay --> Bus[EventPublisher<br/>memory default / RabbitMQ optional]
    Bus --> Cons[NotificationEventConsumer]
    Cons --> PE[(processed_events)]
    Cons --> DB
    MW --> IDEM[(idempotency_records)]
    MW --> CACHE[(cache<br/>memory default / Redis optional)]
```

### The workflow in one sentence

A request either replays a cached GET or a keyed mutation, or it enters a scoped transaction whose
outbox rows commit with the business data; separate machinery publishes those rows, a durable saga
resumes interrupted checkouts, and successful mutations evict the related GET families.

### The rules

1. A module may import another module only through its `contract`.
2. Modules never import `app.outbox`, `app.saga`, `app.cache`, `app.idempotency` or `app.infrastructure`.
3. Only `app/api/errors.py` may import saga code, to translate `SagaPaused` into a 503.
4. Only `app/cache/redis_cache.py` may import `redis`; only `app/messaging/rabbitmq.py` may import `pika`.
5. Module services never call `commit()`; the request scope, a saga step or a consumer owns transactions.
6. `AppScope.commit()` must write outbox rows before `session.commit()` - an architecture test checks the
   order of those two calls in source text.
7. Bulk saga recovery is a process-level concern: only the CLI, composition root and orchestrator call
   `recover_all()`.
8. Infrastructure tables have explicit names and no foreign keys; business tables keep their module
   prefix.

### What each part knows

| Part | Knows | Does not know |
|---|---|---|
| Module services | Business rules, repositories, event vocabulary | HTTP, outbox, saga, cache, idempotency |
| `SagaOrdering` | That checkout is a workflow; the rest is delegated | Routers, HTTP status codes, recovery CLI |
| `CheckoutSaga` | Durable steps, compensations, gateway port | FastAPI, cache, idempotency keys |
| `AppScope` | Transaction, collector, outbox, relay mode | Business rules, HTTP responses |
| `OutboxRelay` | Committed rows and a publisher port | Business tables, consumers' deduplication |
| `NotificationEventConsumer` | Event DTOs, notification service, processed markers | Broker acknowledgements, HTTP |
| `AdvancedPatternsMiddleware` | Cache keys, fingerprints, response bytes | Domain objects, SQLAlchemy sessions |
| Routers | DTOs and scopes | Tables, repositories, sessions |

### Deliberate simplifications

Everything shares one SQLite file: the outbox and saga model *boundaries*, not physical databases (see
section 23). The default bus delivers synchronously in memory but still uses a separate consumer
transaction; RabbitMQ is the realistic asynchronous path. The relay drains a bounded batch on demand -
no scheduler, leader election or dead-letter exchange - and records a poison row as a failed attempt.
Cache TTL expiry is lazy, idempotency records have no expiry policy, and recovery is CLI-triggered rather
than supervised, so each lesson stays easy to observe.

### WHY / WHAT / HOW / WHEN

| Question | Answer |
|---|---|
| **Why** | Keep the Phase 5 modular boundary while making failures recoverable. |
| **What** | One process, one database, four infrastructure seams and memory defaults. |
| **How** | Composition wires ports; middleware wraps HTTP; outbox and saga rows carry durable state. |
| **When** | When the same system must survive broker outages, process crashes, retries and repeated reads. |

---

## 4. Architecture Diagram

### Checkout sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant MW as Middleware
    participant API as Router
    participant SC as AppScope
    participant SG as CheckoutSaga
    participant DB as advanced.db
    participant GW as Payment gateway
    participant REL as OutboxRelay
    participant CO as Notification consumer

    C->>MW: POST /customers/1/orders + optional Idempotency-Key
    MW->>MW: fingerprint = method + path + raw body
    alt key already stored with same fingerprint
        MW-->>C: stored 201 / 402 response (no new work)
    else new key or no key
        MW->>API: request
        API->>SC: scope.ordering.checkout(...)
        SC->>SG: execute(customer_id, card)
        SG->>DB: INSERT saga RUNNING + reserved line facts
        SG->>DB: COMMIT step 1 RESERVE_STOCK
        SG->>DB: INSERT order + pending payment, COMMIT step 2 CREATE_ORDER
        SG->>GW: charge(total, card)
        GW-->>SG: SUCCESS + reference or decline
        SG->>DB: COMMIT step 3 CHARGE_PAYMENT (no card stored)
        alt approved
            SG->>DB: confirm order, clear cart, add OrderPlaced, step 4, COMMIT
            SG-->>API: CheckoutResult(declined=False)
        else declined
            SG->>DB: compensate: release stock, mark PAYMENT_FAILED, COMPENSATED
            SG-->>API: CheckoutResult(declined=True)
        end
        API->>SC: scope.commit()
        SC->>DB: flush collector events to outbox BEFORE commit
        SC->>DB: COMMIT
        opt OUTBOX_RELAY_MODE=sync
            SC->>REL: publish_pending()
            REL->>DB: read pending rows, publish per row, mark PUBLISHED
            REL->>CO: OrderPlaced / OrderCancelled
            CO->>DB: notification + processed_events in one transaction
        end
        API-->>MW: 201 or 402
        MW->>MW: store response (<500) and invalidate GET families
        MW-->>C: response
    end
```

The same diagram explains a pause: with `SAGA_PAUSE_AFTER=CHARGE_PAYMENT`, step 3 commits, the row is
marked `PAUSED`, and `SagaPaused` aborts the request before confirmation. The API maps it to 503;
`python -m app.recover` continues from the stored gateway result.

### Saga state diagram

```mermaid
stateDiagram-v2
    [*] --> RUNNING: saga row created
    RUNNING --> RUNNING: RESERVE_STOCK committed
    RUNNING --> RUNNING: CREATE_ORDER committed
    RUNNING --> RUNNING: CHARGE_PAYMENT committed
    RUNNING --> PAUSED: SAGA_PAUSE_AFTER matches a committed step
    PAUSED --> COMPLETED: recover after successful charge
    PAUSED --> COMPENSATING: recover before successful charge
    RUNNING --> COMPLETED: CONFIRM_ORDER committed
    RUNNING --> COMPENSATING: decline, stock failure or gateway exception
    COMPENSATING --> COMPENSATED: stock released, payment/order settled
    COMPENSATING --> FAILED: compensation itself failed
    COMPENSATED --> [*]
    COMPLETED --> [*]
    FAILED --> [*]
```

### Outbox flow

```mermaid
flowchart LR
    A[Business change<br/>order / cancellation] --> B[EventCollector.add]
    B --> C["AppScope.commit(): flush_events_to_outbox()"]
    C --> D[(outbox_messages<br/>status=PENDING)]
    D --> E[session.commit<br/>data + event atomic]
    E --> F{relay mode}
    F -->|sync| G[OutboxRelay after HTTP commit]
    F -->|worker| H[python -m app.relay]
    G --> I[from_message(json.loads(payload_json))]
    H --> I
    I --> J[publisher.publish]
    J -->|ok| K[status=PUBLISHED, published_at]
    J -->|failure| L[attempts += 1, last_error,<br/>still PENDING]
    L --> I
```

---

## 5. Folder Structure

```text
08-advanced-patterns/
├── app/
│   ├── __init__.py
│   ├── main.py                    # create_app(), middleware, OpenAPI header, lifespan
│   ├── config.py                  # Settings: broker, cache, relay mode, saga pause
│   ├── composition.py             # build_application, AppScope, Application, SagaOrdering wiring
│   ├── infrastructure.py          # AdvancedPatternsMiddleware: cache + idempotency at the edge
│   ├── schema.py                  # register_models() and create/drop for the single Base
│   ├── relay.py                   # python -m app.relay
│   ├── recover.py                 # python -m app.recover
│   ├── worker.py                  # python -m app.worker (real broker only)
│   ├── shared/
│   │   ├── clock.py               # Clock port
│   │   ├── database.py            # Base, UTCDateTime, TimestampMixin, SQLite engine
│   │   ├── errors.py              # AppError family + IdempotencyConflictError
│   │   ├── health.py              # HealthProbe port
│   │   ├── money.py               # Money and Email value objects
│   │   ├── pagination.py          # PageResult
│   │   └── updates.py             # UNSET sentinel for PATCH
│   ├── adapters/
│   │   ├── clock.py               # SystemClock
│   │   ├── health.py              # SELECT 1 probe
│   │   ├── payments.py            # deterministic simulated gateway
│   │   └── notification_events.py # durable consumer + processed-event marker
│   ├── modules/
│   │   ├── customers/             # contract, domain, models, repository, service
│   │   ├── catalog/               # contract, domain, models, repository, service
│   │   ├── ordering/              # contract, domain, models, repository, service, rules, payments
│   │   └── notifications/         # contract, domain, models, repository, service
│   ├── messaging/
│   │   ├── events.py              # frozen event DTOs, to_message/from_message, EventCollector
│   │   ├── broker.py              # EventPublisher/EventSubscriber protocols
│   │   ├── models.py              # ProcessedEventModel + repository
│   │   ├── memory.py              # deterministic in-memory bus (default)
│   │   └── rabbitmq.py            # optional pika adapter
│   ├── outbox/
│   │   ├── models.py              # outbox_messages table
│   │   ├── repository.py          # add/pending/mark_published/mark_failed (no commits)
│   │   └── relay.py               # OutboxRelay: one commit per row
│   ├── saga/
│   │   ├── models.py              # saga_instances table, SagaStatus
│   │   ├── repository.py          # create/get/record_step/mark/find_recoverable
│   │   ├── orchestrator.py        # CheckoutSaga, compensation, recovery, SagaPaused
│   │   └── ordering.py            # SagaOrdering adapter over the Ordering contract
│   ├── idempotency/
│   │   ├── models.py              # idempotency_records table
│   │   └── store.py               # lookup/store, base64 response bodies
│   ├── cache/
│   │   ├── ports.py               # Cache protocol, NullCache
│   │   ├── memory.py              # InMemoryCache with TTL and prefix invalidation
│   │   ├── redis_cache.py         # optional RedisCache adapter
│   │   └── invalidation.py        # cache_key and invalidation_prefixes
│   └── api/
│       ├── dependencies.py        # get_scope: commit or rollback around a request
│       ├── errors.py              # one envelope; the only saga-aware API module
│       ├── routers/               # customers, products, carts, orders, notifications, health
│       └── schemas/               # Pydantic request/response models
├── tests/
│   ├── conftest.py                # in-memory SQLite, fake clock/gateway, TestClient
│   ├── fakes.py                   # FakeClock, FakePaymentGateway, FailingEventPublisher
│   ├── helpers.py                 # HTTP helpers shared with earlier phases
│   ├── test_outbox.py             # outbox publish/retry/poison, consumer dedup
│   ├── test_saga.py               # durable steps, decline, pause/recovery, compensation
│   ├── test_cache.py              # HIT/MISS, invalidation, disabled and TTL behaviour
│   ├── test_idempotency.py        # replay, conflict, declined replay, GET exclusion
│   ├── test_messaging.py          # copied Phase 5 event/consumer tests
│   ├── test_architecture.py       # module, framework and Phase 8 boundary guards
│   ├── api/                       # copied public-contract tests
│   ├── domain/                    # copied pure domain tests
│   └── modules/                   # copied module-service tests
├── .env.example
├── pytest.ini
└── requirements.txt
```

### Why the folders look like this

Each pattern gets a small directory with a model, repository/store and worker: delivery in `app/outbox/`,
workflow state in `app/saga/`, repeated reads in `app/cache/`. Caching and idempotency share
`app/infrastructure.py` because both are HTTP concerns in one middleware; `app/composition.py` alone knows
them all.

---

## 6. Technologies Used

| Technology | Role in this phase |
|---|---|
| Python 3.12+ | Language; dataclasses for entities, DTOs, events and configuration |
| FastAPI | HTTP edge, middleware, dependency injection, OpenAPI generation |
| Pydantic / pydantic-settings | Request validation, response serialization, environment configuration |
| SQLAlchemy 2.x | ORM, one engine with module-prefixed business tables and four infrastructure tables |
| SQLite | One local file, `data/advanced.db` (in-memory engines in tests) |
| Pytest + TestClient | Offline unit, API, middleware, saga, outbox and architecture tests |
| pika | Optional RabbitMQ publisher/consumer adapter |
| redis | Optional cache adapter, imported lazily |
| Alembic | **Not used** - `create_all()` builds the schema |

### Technologies deliberately optional

- **RabbitMQ.** The memory bus is deterministic and needs no setup. Set `BROKER_BACKEND=rabbitmq`
  and run `python -m app.worker` only when you actually want a broker.
- **Redis.** `CACHE_BACKEND=memory` is the default. `CACHE_BACKEND=redis` uses the same `Cache` port;
  connection failures degrade to cache misses.
- **A second database.** Unlike Phase 7, reads and writes are not split; caching is the only read optimization.

---

## 7. Why Did We Choose These Technologies?

- **One SQLite file with table prefixes?** Phase 8 is about durability, not physical distribution. One
  file keeps the lab offline and inspectable; prefixes (`customers_`, `catalog_`, `notifications_`,
  `ordering_`) preserve module ownership, and tests reject cross-module or infrastructure foreign keys.
- **Event as JSON text, not an ORM relationship?** An outbox row is a wire fact. `to_message(event)` writes
  `payload_json`; `from_message(json.loads(...))` rebuilds it. The relay needs no domain object, a real
  broker can read the same bytes, and unique `event_id` makes duplicates a constraint error.
- **Commit each outbox row separately?** One transaction for a whole batch would let one malformed row roll
  back every other delivery. `OutboxRelay` snapshots the batch, commits per row, records `attempts += 1`
  and `last_error`, and skips a poison row without blocking the rest.
- **A saga when one database could be atomic?** Deliberately, to expose distributed failure modes. A single
  ACID transaction is simpler and noted as a valid alternative; the saga shows separate local commits,
  recorded facts, compensations and recovery when participants share no transaction manager.
- **No card number in the payload?** It holds line snapshots, customer facts, the order id and gateway
  result; the raw card stays in the gateway call. Persisting it is a liability and makes "never recharge"
  harder to prove - a test asserts its absence from `payload_json`.
- **Fingerprint, not just a key?** Clients make mistakes. `sha256(method + "\n" + path + "\n" + raw_body)`
  scopes the record to one request, so a reused key with a different body returns `409
  idempotency_conflict`. Only responses below 500 are stored, so a real server error can be retried.
- **Base64 for response bodies?** One text column must hold arbitrary bytes exactly, including non-ASCII
  JSON, without guessing an encoding; `content_type` is stored alongside so replay keeps its media type.
- **Cache bytes, not objects?** The middleware stores exactly what the endpoint produced, so a hit with
  `X-Cache: HIT` needs no re-serialization and is byte-identical. The `get`/`set`/`delete_prefix` port lets
  memory and Redis implement the same contract.
- **Conservative invalidation?** A mutation path may lack a customer id, so `invalidation_prefixes()` evicts
  broad families like `GET|/api/v1/customers/`. An extra miss is cheap; a stale cart is not. Eviction runs
  only after a sub-500 response, so a rolled-back mutation discards nothing.

### Alternatives considered

| Alternative | Why not here |
|---|---|
| Publish directly after commit (Phase 5) | Broker failure after commit loses the event; that is the gap being fixed. |
| Rely on a database transaction for checkout | Would hide the compensation and recovery lessons. |
| Store workflow progress in Python memory | A process death destroys it; the saga row is the point. |
| Idempotency inside each service method | Duplicates the logic in every handler and cannot replay the exact HTTP response. |
| Write-through cache | Cache-aside keeps the database authoritative and matches read-heavy traffic. |
| Redis as the default | Requires infrastructure; memory mode keeps every test and default run offline. |
| Automatic cache expiry only | TTL alone leaves stale data for up to 30 seconds after a mutation. |

---

## 8. Important Concepts

### An integration event is a fact, not a command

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
```

The event says "this order was placed", not "please send an e-mail". It is serializable, copied to the
outbox before commit and replayed from JSON by the relay. Only `order.placed` and `order.cancelled`
exist in this lab.

### The collector is drained, not reused

`EventCollector` is request-scoped. `flush_events_to_outbox()` calls `drain()`, which clears the list so
a later commit cannot write a duplicate row. A saga step may already have written its event through the
same hook; draining makes that safe.

### Transactional outbox: one commit, two durable facts

```python
def commit(self) -> None:
    self.flush_events_to_outbox()   # INSERT outbox_messages in this transaction
    self.session.commit()           # business data and event rows agree
    if self.settings.outbox_relay_mode.lower() == "sync":
        self.relay.publish_pending(limit=self.settings.outbox_batch_size)
```

Publication happens *after* the commit. That is intentional: a publish failure is retryable precisely
because the row survived. The guarantee is at-least-once, never exactly-once.

### Consumer idempotency: marker and effect in one transaction

```python
if processed.exists(event.event_id, CONSUMER_NAME):
    return
service.send_order_created(email)
processed.add(event.event_id, CONSUMER_NAME, clock.now())
session.commit()
```

A crash cannot leave a marker without its notification, and a redelivered event cannot create a second
e-mail. The marker is per `(event_id, "notifications")`, so a future consumer can process the same event
independently.

### A saga is a durable state machine

```python
RESERVE_STOCK = "RESERVE_STOCK"
CREATE_ORDER = "CREATE_ORDER"
CHARGE_PAYMENT = "CHARGE_PAYMENT"
CONFIRM_ORDER = "CONFIRM_ORDER"
```

Each step commits separately via an `on_commit` hook that also writes collected events to the outbox in
the same transaction. `payload_json["steps"]` records what is done; `current_step`, `status`,
`failure_reason` and `completed_at` describe the lifecycle. A step checks its own recorded facts before
acting, which makes retry and recovery safe.

### Compensation is not rollback

`_compensate()` releases exactly the reserved lines, marks failed payments and orders, refunds only when a
successful gateway reference exists, and records its own step. It runs in one transaction, but the database
cannot undo a committed charge - it is ordinary business code.

### Pause and recovery

`SAGA_PAUSE_AFTER=CHARGE_PAYMENT` marks the saga `PAUSED` just after that step commits and raises
`SagaPaused`, which the API maps to 503 with the `saga_id`, step and recovery command. `python -m app.recover`
calls `application.recover_sagas()`, resuming only non-terminal rows: it confirms with the stored reference
if the charge succeeded, otherwise compensates. A second run changes nothing.

### Idempotency is a transport concern

The middleware fingerprints method + path + raw body into `idempotency_records`. A matching record replays
the stored status, body and content type - even a 402 decline; a conflicting fingerprint returns 409. 5xx
responses are never stored, and GETs bypass idempotency entirely.

### Cache-aside is best-effort

Keys are `GET|/path|query`. A hit short-circuits before any request scope; a miss calls the endpoint,
stores a 200 body with a 30-second TTL and returns `X-Cache: MISS`. Cache errors are logged and degrade to
misses or no-ops; a broken cache must not turn a healthy request into a 500.

### WHY / WHAT / HOW / WHEN in this phase

| Question | Answer |
|---|---|
| **Why** separate four patterns? | Each fixes a different failure; none substitutes for the others. |
| **What** is authoritative? | The business tables for state, outbox rows for pending facts, saga rows for workflow progress and idempotency rows for replayable responses. |
| **How** are guarantees expressed? | Same-transaction inserts, per-row retries, durable step facts, fingerprinted responses and prefix eviction. |
| **When** is "good enough" not good enough? | When a broker can be down, a process can die, a client can retry or a GET can be expensive. |

---

## 9. How Does a Request Travel Through the Application?

### The HTTP pipeline

```mermaid
flowchart TD
    A[Request] --> MW{AdvancedPatternsMiddleware}
    MW -->|cacheable GET, hit| Z[200 + X-Cache: HIT]
    MW -->|cacheable GET, miss| B[FastAPI routing + Pydantic validation]
    MW -->|mutation with replayable key| Y[stored response]
    MW -->|everything else| B
    B --> C{Method}
    C -->|GET| D["get_scope() -> AppScope"]
    C -->|POST PATCH DELETE| D
    D --> F[Module contract calls]
    F --> G[CheckoutSaga for checkout only]
    F --> H[Business tables in advanced.db]
    G --> H
    D --> I["scope.commit(): outbox rows then COMMIT"]
    I --> J{sync relay mode?}
    J -->|yes| K[OutboxRelay publishes pending rows]
    J -->|no| L[rows remain for python -m app.relay]
    B -->|invalid payload| M[422 unified error envelope]
    H -->|exception| N[scope.rollback() -> error handler]
```

### A cached GET: `GET /api/v1/products?limit=10`

1. `_is_cacheable_get()` checks `GET` and the `/api/v1/` prefix. Health and docs are excluded.
2. The key is `GET|/api/v1/products|limit=10`.
3. If `CACHE_ENABLED=true` and a live entry exists, the middleware returns its bytes with
   `X-Cache: HIT`. No `AppScope` is opened.
4. Otherwise `call_next()` runs the router; the response body is buffered.
5. A 200 body is stored with `CACHE_TTL_SECONDS` and returned with `X-Cache: MISS`.
6. Non-200 GETs pass through untouched.

### A keyed mutation: `POST /api/v1/customers`

1. The optional header is read. If present, the raw body is hashed with method and path.
2. `IdempotencyStore.lookup()` opens its own short session. A matching record replays immediately; a
   different fingerprint raises `IdempotencyConflictError`, mapped by the middleware to the shared 409
   envelope.
3. Without a replay, `call_next()` opens an `AppScope` through `get_scope()`.
4. The router calls a module contract; module services mutate through repositories without committing.
5. On success, `get_scope()` calls `scope.commit()`: outbox rows first, then the shared commit, then the
   optional sync relay drain.
6. The middleware stores any response below 500 and invalidates the affected GET prefixes. A 5xx is
   returned unchanged and is never stored.

### Checkout: `POST /api/v1/customers/1/orders`

1. `SagaOrdering.checkout()` delegates to `CheckoutSaga.execute()`. All other ordering operations go
   straight to `OrderingService`; the ordering module never imports saga code.
2. The saga validates the cart, snapshots line prices into `saga_instances.payload_json` and creates a
   `RUNNING` row. The raw card number is never stored.
3. `RESERVE_STOCK` uses conditional updates and records each reserved line before committing. A failure
   halfway through still knows exactly what to release.
4. `CREATE_ORDER` inserts an order and a pending payment, then commits to obtain durable ids.
5. `CHARGE_PAYMENT` calls the gateway between two commits and records success, reference or failure in
   the step data before committing.
6. `CONFIRM_ORDER` marks the payment successful, confirms the order, clears the cart, adds `OrderPlaced`
   and commits. The event is written to the outbox in that same transaction by the `on_commit` hook.
7. The router maps `CheckoutResult` to 201, or to the 402 envelope for a decline.
8. `get_scope()` still calls `scope.commit()`. Because the saga already drained its events through the
   same hook, this final commit adds no duplicate outbox row.

### Declined checkout

A card ending in `0002` records `charged=true, success=false`, commits that step, then compensates:
stock is released, the payment and order become `FAILED`/`PAYMENT_FAILED`, the cart is kept, the saga
becomes `COMPENSATED` with `failure_reason=card_declined`, no `OrderPlaced` is emitted and the router
returns 402.

### Cancellation and fulfilment

`cancel_order()` and `update_order_status()` are still plain ordering module operations. Cancellation
refunds through the gateway, restores stock, records an `OrderCancelled` event and commits it to the
outbox before the shared commit. The notification consumer deduplicates that event exactly as it does
`OrderPlaced`.

---

## 10. Step-by-Step Workflow

### Application startup

`create_app()` builds one engine, session factory, publisher, cache adapter, `IdempotencyStore`, relay and
set of module services; a lifespan hook calls `initialize()` to run `create_all()` on `advanced.db`, then
`_with_idempotency_header()` documents the optional header and `AdvancedPatternsMiddleware` is installed.
The default memory bus subscribes the notification consumer to `OrderPlaced` and `OrderCancelled`; tests
inject an in-memory engine, fake clock and fake gateway.

### Happy-path checkout, step by step

Create a customer (`customers_accounts` plus an empty cart), create a product (positive price, non-negative
stock), add two units (quantity checked), then check out. Checkout writes the saga row and four committed
steps, a successful payment, a confirmed order, an empty cart, an `OrderPlaced` outbox row and a consumer
notification. In `sync` mode the row is `PUBLISHED` before the response; in `worker` mode it waits for
`python -m app.relay`. A later order GET shows frozen prices and the notification GET shows the e-mail.

### Outbox delivery, step by step

`OutboxRepository.add()` flushes a `PENDING` row that the surrounding commit makes durable with the
business change. `OutboxRelay.publish_pending(limit)` reads the oldest pending rows; for each it parses
`payload_json`, publishes and marks `PUBLISHED` in its own commit. On any exception it rolls back,
increments `attempts`, stores `last_error` and continues. The consumer checks `processed_events` and
writes its marker with the notification in one transaction.

### Pause and recovery, step by step

```mermaid
sequenceDiagram
    participant C as Client
    participant API as API
    participant SG as CheckoutSaga
    participant DB as saga_instances
    participant CLI as python -m app.recover

    C->>API: POST checkout with SAGA_PAUSE_AFTER=CHARGE_PAYMENT
    API->>SG: execute(...)
    SG->>DB: commit CHARGE_PAYMENT with gateway reference
    SG->>DB: status=PAUSED, current_step=CHARGE_PAYMENT
    SG-->>API: raise SagaPaused(saga_id, step)
    API-->>C: 503 saga_paused + recover command
    CLI->>DB: find_recoverable()
    CLI->>SG: recover(saga_id)
    alt charge succeeded
        SG->>DB: confirm using stored reference, status=COMPLETED
    else no successful charge
        SG->>DB: compensate, status=COMPENSATED
    end
```

Recovery is idempotent: a second run finds no non-terminal row and changes nothing. A test asserts the
gateway was charged exactly once and that a repeated recovery does not even change `updated_at`.

### Edge experiments in one line each

```text
POST /customers + Idempotency-Key: create-ada  -> 201, one customer and one idempotency row
same key + same body                           -> 201, byte-identical replay, still one customer
same key + different body                      -> 409 idempotency_conflict
GET /products                                  -> 200 X-Cache: MISS, then X-Cache: HIT
PATCH /products/1/stock                        -> 200, product and cart prefixes evicted
GET /products                                  -> 200 X-Cache: MISS, fresh stock
CACHE_ENABLED=false                            -> no header and no storage
```

A declined checkout with a key replays its 402 without a second gateway call.

---

## 11. Explanation of Important Code Files

### `app/composition.py` - the transaction boundary

```python
def flush_events_to_outbox(self) -> None:
    for event in self.events.drain():
        self.outbox.add(event, self.clock.now())

def commit(self) -> None:
    self.flush_events_to_outbox()
    self.session.commit()
    if self.settings.outbox_relay_mode.lower() == "sync":
        self.relay.publish_pending(limit=self.settings.outbox_batch_size)
```

The order of those lines is the whole guarantee. `tests/test_architecture.py` verifies that
`self.outbox.add(` appears before `self.session.commit()` in this file. Closing an uncommitted scope
rolls the session back, so a raised error cannot leave half a step behind.

### `app/saga/ordering.py` - where checkout is promoted

```python
class SagaOrdering(Ordering):
    def __init__(self, delegate: Ordering, saga: CheckoutSaga) -> None:
        self._delegate = delegate
        self._saga = saga

    def checkout(self, customer_id, *, card_number, card_holder) -> CheckoutResult:
        return self._saga.execute(customer_id, card_number=card_number, card_holder=card_holder)
```

Everything else delegates to the plain `OrderingService`. `Application.scope()` performs this swap, so
the module stays unaware of the workflow. A test checks that `scope.ordering.delegate` shares the
request session with the other module services.

### `app/saga/orchestrator.py` - durable steps

```python
def _commit(self) -> None:
    if self.on_commit is not None:
        self.on_commit()          # events -> outbox in this step's transaction
    self.session.commit()

def _maybe_pause(self, saga, step) -> None:
    if self.pause_after != step:
        return
    self.sagas.mark(saga, SagaStatus.PAUSED)
    self._commit()
    raise SagaPaused(saga.saga_id, step)
```

`recover()` inspects the stored step facts instead of asking for a card again. If
`CHARGE_PAYMENT.success` is true it calls `_confirm_order()` with the stored reference; if the step is
absent or unsuccessful it compensates. That is the line that makes "never recharge" true.

### `app/outbox/relay.py` - retry without head-of-line blocking

```python
batch = [(m.id, m.payload_json) for m in self.repository.pending(limit)]
for message_id, payload in batch:
    try:
        event = from_message(json.loads(payload))
        self.publisher.publish(event)
        self.repository.mark_published(message_id, self.clock.now())
        self.repository.session.commit()
    except Exception as exc:
        self._record_failure(message_id, exc)
        continue
```

The batch is snapshotted because a rollback expires ORM instances. Each row gets an independent commit.

### `app/adapters/notification_events.py` - the idempotent consumer

```python
with self.session_factory() as session:
    processed = ProcessedEventRepository(session)
    if processed.exists(event.event_id, CONSUMER_NAME):
        return
    service = NotificationService(NotificationRepository(session), self.clock)
    getattr(service, sender)(email)
    processed.add(event.event_id, CONSUMER_NAME, self.clock.now())
    session.commit()
```

The adapter, not the module, owns the consumer transaction. This preserves the modular-monolith rule
that services never commit.

### `app/infrastructure.py` - the edge middleware

```python
def _request_hash(method: str, path: str, body: bytes) -> str:
    digest = hashlib.sha256()
    digest.update(method.upper().encode("utf-8")); digest.update(b"\n")
    digest.update(path.encode("utf-8")); digest.update(b"\n")
    digest.update(body)
    return digest.hexdigest()
```

`_dispatch_get()` handles cache hits and misses; `_dispatch_mutation()` handles replay, storage and
invalidation. `read_response_body()` buffers a streaming response and restores its iterator so the
original response stays usable. Middleware exceptions bypass FastAPI handlers, which is why a conflict
is formatted directly with the shared envelope.

### `app/cache/invalidation.py` and `app/idempotency/store.py`

`invalidation_prefixes()` returns conservative families: a product change evicts
`GET|/api/v1/products` and `GET|/api/v1/customers/` because carts embed product data; order mutations
evict `GET|/api/v1/orders/`; health and docs return an empty list. `IdempotencyStore` opens its own
sessions, base64-encodes bodies and relies on the primary key to settle two retries that race past
`lookup()`. The loser stays quiet only for an identical fingerprint.

### `app/main.py` - documenting the optional header

`_with_idempotency_header()` adds an optional `Idempotency-Key` parameter to every POST, PUT, PATCH and
DELETE operation in `/openapi.json`. It is documentation only; the middleware enforces behaviour. GET
and `/health` are untouched.

### `app/relay.py`, `app/recover.py`, `app/worker.py` - three CLIs

- `python -m app.relay` drains one batch and prints how many rows were published and how many remain.
- `python -m app.recover` resumes non-terminal sagas and prints the number changed.
- `python -m app.worker` is only for `BROKER_BACKEND=rabbitmq`; with memory mode it exits with a clear
  message because the consumer already runs inside the API process.

### `tests/test_architecture.py` - the boundary guards

The tests parse imports with `ast` and inspect SQLAlchemy metadata. They fail if:

- a module imports advanced infrastructure or a broker adapter;
- a module other than `app/cache/redis_cache.py` imports `redis`;
- a module other than `app/messaging/rabbitmq.py` imports `pika`;
- an API or adapter module other than `errors.py` imports saga code;
- `outbox.add()` does not appear before `session.commit()` in composition;
- an infrastructure table gains a foreign key or the wrong name;
- a `recover_all()` call appears outside the orchestrator, composition root or recovery CLI;
- a business table loses its module prefix or a cross-module foreign key appears.

### Where to look first

1. `app/composition.py` for transaction and relay ownership.
2. `app/saga/orchestrator.py` for steps, compensation and recovery.
3. `app/outbox/relay.py` and `app/adapters/notification_events.py` for at-least-once delivery.
4. `app/infrastructure.py` for caching and idempotency.
5. `tests/test_outbox.py`, `test_saga.py`, `test_cache.py` and `test_idempotency.py` for failure modes.

---

## 12. Database Design

### One database, one metadata object

```mermaid
erDiagram
    CUSTOMERS_ACCOUNTS ||--o| ORDERING_CARTS : "plain id"
    ORDERING_CARTS ||--o{ ORDERING_CART_ITEMS : contains
    ORDERING_ORDERS ||--o{ ORDERING_ORDER_ITEMS : contains
    ORDERING_ORDERS ||--o| ORDERING_PAYMENTS : has
    CATALOG_PRODUCTS ||--o{ ORDERING_CART_ITEMS : "plain id"
    CUSTOMERS_ACCOUNTS ||--o{ NOTIFICATIONS_ENTRIES : "plain id"
    OUTBOX_MESSAGES {
        string event_id UK
        string status
    }
    PROCESSED_EVENTS {
        string event_id
        string consumer
    }
    SAGA_INSTANCES {
        string saga_id UK
        string current_step
    }
    IDEMPOTENCY_RECORDS {
        string key PK
        string request_hash
    }
```

The relationships beside business tables are logical. Cross-module references such as
`ordering_carts.customer_id` are **plain integers**; only the four child tables inside a module have
real foreign keys. The infrastructure boxes have no lines to business tables at all.

### Business tables (`data/advanced.db`)

| Table | Purpose | Notable constraints |
|---|---|---|
| `customers_accounts` | customer source of truth | unique lowercase `email` |
| `catalog_products` | catalog and stock | `price_cents > 0`, `stock_quantity >= 0` |
| `ordering_carts` | one cart per customer | unique `customer_id` |
| `ordering_cart_items` | cart lines | unique `(cart_id, product_id)`, `quantity > 0` |
| `ordering_orders` | order headers and status | `total_cents >= 0`, indexed by customer/created |
| `ordering_order_items` | frozen name and price snapshots | positive price, quantity and line total |
| `ordering_payments` | one payment per order | `amount_cents > 0`, FK to order |
| `notifications_entries` | simulated e-mail records | plain customer/order ids, indexed by customer |

### Infrastructure tables (same file, deliberately unlinked)

| Table | Key facts | Why no foreign keys |
|---|---|---|
| `outbox_messages` | `event_id` unique, `event_type`, `payload_json`, `status`, `attempts`, `published_at`, `last_error` | A row is a replayable wire fact; it may outlive or precede consumers. |
| `processed_events` | unique `(event_id, consumer)` | The marker belongs to the consumer, not to a business aggregate. |
| `saga_instances` | `saga_id` unique, `status`, `current_step`, `customer_id`, `order_id`, `payload_json`, `failure_reason`, `completed_at` | Recovery must work even if business rows are edited or pruned. |
| `idempotency_records` | `key` primary key, `method`, `path`, `request_hash`, `status_code`, base64 `response_body`, `content_type`, `completed_at` | HTTP replay is an edge concern, independent of domain lifetime. |

The outbox row unique constraint prevents a duplicated fact. The processed-event unique constraint is the
database-level backstop for consumer deduplication. The idempotency primary key settles concurrent
retries. None of these tables points at a business row.

### What is inside a saga payload

```json
{
  "customer_name": "Ada Lovelace",
  "recipient": "ada@example.com",
  "lines": [
    {"product_id": 1, "product_name": "Mechanical Keyboard",
     "unit_price_cents": 12990, "quantity": 2}
  ],
  "amount_cents": 25980,
  "steps": {
    "RESERVE_STOCK": {"reserved": true, "reserved_lines": [{"product_id": 1, "quantity": 2}]},
    "CREATE_ORDER": {"order_created": true, "order_id": 7, "amount_cents": 25980},
    "CHARGE_PAYMENT": {"charged": true, "success": true, "reference": "SIM-FAKE-0001"}
  }
}
```

There is no `card_number`, no CVV and no in-memory-only fact. The gateway reference lets recovery finish
the confirmation without another charge.

### Money and timestamps

Money is stored as integer cents everywhere and serialized as decimal strings such as `"129.90"`.
`UTCDateTime` stores naive UTC in SQLite and returns timezone-aware UTC to Python. `created_at` and
`updated_at` come from `TimestampMixin`; the injected `Clock` makes tests deterministic.

### Migrations

None. `create_schema()` calls `register_models()` and `Base.metadata.create_all()`. The `data/` directory
is committed with `.gitkeep` and is not created by the app; create it if you change the database URL to
a different relative path. Schema evolution would need Alembic, which is intentionally out of scope.

---

## 13. API Endpoints and Example Requests

The public surface is unchanged: **19 operations across 14 paths**.

| Method | Path | Scope | Meaning |
|---|---|---|---|
| POST | `/api/v1/customers` | command | create customer and empty cart |
| GET | `/api/v1/customers/{id}` | query | read customer |
| PATCH | `/api/v1/customers/{id}` | command | partial update |
| POST | `/api/v1/products` | command | create product |
| GET | `/api/v1/products` | query | paginated list, `search`, `is_active` |
| GET | `/api/v1/products/{id}` | query | read product |
| PATCH | `/api/v1/products/{id}` | command | partial update |
| PATCH | `/api/v1/products/{id}/stock` | command | set absolute stock |
| GET | `/api/v1/customers/{id}/cart` | query | cart with totals |
| POST | `/api/v1/customers/{id}/cart/items` | command | add or merge a line |
| PATCH | `/api/v1/customers/{id}/cart/items/{product_id}` | command | set line quantity |
| DELETE | `/api/v1/customers/{id}/cart/items/{product_id}` | command | remove line |
| POST | `/api/v1/customers/{id}/orders` | command | checkout; 402 on decline |
| GET | `/api/v1/customers/{id}/orders` | query | order list, `status` filter |
| GET | `/api/v1/orders/{id}` | query | read order |
| POST | `/api/v1/orders/{id}/cancel` | command | cancel, refund, restore stock |
| PATCH | `/api/v1/orders/{id}/status` | command | fulfilment transition |
| GET | `/api/v1/customers/{id}/notifications` | query | notification list |
| GET | `/health` | probe | database, cache, relay mode, environment |

Every mutating operation accepts an optional `Idempotency-Key` header in OpenAPI. It is never required:
clients opt in when they need safe retries.

### Example flow (PowerShell / curl)

```powershell
# Create a customer with an idempotency key; repeating it replays the 201
curl -s -X POST localhost:8000/api/v1/customers `
  -H 'Content-Type: application/json' -H 'Idempotency-Key: create-ada' `
  -d '{"name":"Ada Lovelace","email":"ada@example.com"}'

# Create a product and add two units
curl -s -X POST localhost:8000/api/v1/products -H 'Content-Type: application/json' `
  -d '{"name":"Mechanical Keyboard","description":"A noisy keyboard","price":"129.90","stock_quantity":10}'
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H 'Content-Type: application/json' `
  -d '{"product_id":1,"quantity":2}'

# First GET misses, second GET hits; read the simulated e-mail
curl -s -i localhost:8000/api/v1/customers/1/cart
curl -s -i localhost:8000/api/v1/customers/1/cart
curl -s localhost:8000/api/v1/customers/1/notifications

# Check out with a key; the saga commits four steps
curl -s -X POST localhost:8000/api/v1/customers/1/orders `
  -H 'Content-Type: application/json' -H 'Idempotency-Key: checkout-ada-1' `
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# Declined card: stock released, cart kept, 402 stored for replay
curl -s -i -X POST localhost:8000/api/v1/customers/1/orders `
  -H 'Content-Type: application/json' -H 'Idempotency-Key: checkout-declined' `
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# Same key, different body: 409 idempotency_conflict
curl -s -i -X POST localhost:8000/api/v1/customers `
  -H 'Content-Type: application/json' -H 'Idempotency-Key: create-ada' `
  -d '{"name":"Grace Hopper","email":"grace@example.com"}'

curl -s localhost:8000/health
```

### Simulating a paused saga

```dotenv
# .env
SAGA_PAUSE_AFTER=CHARGE_PAYMENT
```

After restarting, a checkout returns 503 with a `saga_id`. Resume it from a second terminal:

```powershell
.\.venv\Scripts\python.exe -m app.recover
.\.venv\Scripts\python.exe -m app.relay
```

The first command completes or compensates the saga; the second publishes any outbox rows left pending.

### Filter parameters

- `GET /products`: `limit` (1-100), `offset`, `search`, `is_active`;
- `GET /customers/{id}/orders`: `limit`, `offset`, `status`;
- `GET /customers/{id}/notifications`: `limit`, `offset`.

All list responses use `items`, `total`, `limit` and `offset`.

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

The replayed response for the same key and body is byte-identical.

### `200 OK` - cart with `X-Cache` headers

```http
HTTP/1.1 200 OK
x-cache: MISS
content-type: application/json
```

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

The second identical GET has the same JSON body and `x-cache: HIT`.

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

The saga is `COMPENSATED`, the order is `PAYMENT_FAILED`, stock is back and the cart is intact. With an
`Idempotency-Key`, replaying this request returns the same 402 and does not call the gateway again.

### `409 Conflict` - idempotency key reused with a different request

```json
{
  "error": {
    "code": "idempotency_conflict",
    "message": "Idempotency key was reused with a different request",
    "details": { "key": "create-ada" }
  }
}
```

This envelope is produced by the middleware itself, because middleware exceptions bypass FastAPI's
exception handlers.

### `503 Service Unavailable` - paused saga

```json
{
  "error": {
    "code": "saga_paused",
    "message": "Checkout paused after a committed saga step",
    "details": {
      "saga_id": "b1f0c9e4a2d34d1b8b6e6f3c9a7d1234",
      "step": "CHARGE_PAYMENT",
      "recover": "python -m app.recover"
    }
  }
}
```

A 503 does not mean the work was lost. The step is durable; run the recovery command.

### `200 OK` - health

```json
{
  "status": "ok",
  "database": "ok",
  "cache": "memory",
  "outbox_relay": "sync",
  "environment": "development"
}
```

With real backends the values become `redis` and `worker` respectively.

---

## 15. Error Handling

### One envelope across every layer

Every expected business failure is an `AppError` subclass from `app/shared/errors.py` and is mapped in
`app/api/errors.py` to `{"error": {"code", "message", "details"}}`. Modules never import FastAPI.

| Error | HTTP | Meaning |
|---|---|---|
| `NotFoundError` | 404 | Resource absent |
| `ConflictError` | 409 | Duplicate e-mail, empty cart, insufficient stock, concurrent update |
| `BusinessRuleViolation` | 409 | Invalid domain transition or cart state |
| `ValidationError` | 422 | Value object rejected a value |
| `RequestValidationError` | 422 | Pydantic rejected the payload |
| `IntegrityError` | 409 | Database constraint won a race |
| `IdempotencyConflictError` | 409 | Same key, different method/path/body |
| `SagaPaused` | 503 | Committed step reached the configured pause point |
| decline | 402 | Checkout returned `CheckoutResult(declined=True)` |

### Design decisions behind the mapping

- **A decline is a value, not an exception.** Raising would roll back the committed failed order, payment
  and compensation. The saga returns `CheckoutResult(declined=True, reason=...)`, the router commits, then
  maps the value to 402.
- **A pause is 503, not 500.** A 500 invites a blind retry that could charge again; `saga_paused` says the
  workflow is intact but unfinished, with the `saga_id`, step and recovery command.
- **5xx is never stored for idempotency.** `if response.status_code >= 500: return response` leaves the key
  unused, so a retry can really run instead of replaying an error forever.
- **Middleware errors map themselves.** `IdempotencyConflictError` is raised outside FastAPI handlers, so
  `_conflict_response()` builds the same envelope directly; it deliberately does not inherit `AppError`.
- **PATCH uses the `UNSET` sentinel.** Schemas inspect `model_fields_set` so only sent fields reach the
  service; an empty PATCH is 422.

### What the error tests pin

- duplicate e-mail -> 409 with `reason=email_already_exists`;
- missing items -> 404;
- insufficient stock -> 409 with the available quantity;
- invalid status transition -> 409 with allowed statuses;
- payment decline -> 402 with the order id and `card_declined`;
- reused idempotency key -> 409 with the key in `details`;
- unknown routes and methods -> the same `{"error": ...}` shape.

---

## 16. Testing Strategy

### Four new failure modes need four new layers

```mermaid
flowchart TB
    L1["Domain and module units<br/>copied from earlier phases"]
    L2["API parity tests<br/>19 operations, error envelope, OpenAPI header"]
    L3["Outbox tests<br/>publish, retry, poison row, consumer dedup"]
    L4["Saga tests<br/>steps, decline, pause, recovery, compensation"]
    L5["Middleware tests<br/>cache HIT/MISS, invalidation, idempotent replay"]
    L6["Architecture guards<br/>imports, commits, metadata, table names"]
    L1 --> L2 --> L3 --> L4 --> L5 --> L6
```

### The numbers

| Metric | Value |
|---|---|
| Test functions / collected tests | 189 |
| Test files (including helpers) | 29 |
| Test lines (non-blank) | 2,825 |
| Application Python files | 90 |
| Application lines (non-blank) | 5,625 |
| Public API operations | 19 |
| Expected result | `189 passed, 1 warning` |

The one warning is Starlette's deprecation notice about using `httpx` with `TestClient` (it suggests
`httpx2`). It is harmless and appears in the other phases too.

### Test files

**New in Phase 8**

- `tests/test_outbox.py` - publish and mark, failed publish retried, poison row does not block the
  batch, redelivery creates one notification and one processed-event marker, event JSON round trip.
- `tests/test_cache.py` - first GET MISS then HIT, mutation invalidates product and cart GETs, disabled
  cache neither stores nor serves, `NullCache`, TTL expiry, invalidation prefixes.
- `tests/test_idempotency.py` - same key/body replay, same key/different body 409, declined checkout
  replayed without a second charge, GETs never create idempotency records.
- `tests/test_saga.py` - every step recorded, no card in the payload, decline compensation, pause after
  charge resumed without recharging, recovery idempotence, gateway exception restores stock, plus an
  HTTP-level test: `SAGA_PAUSE_AFTER=CHARGE_PAYMENT` returns 503 with `code=saga_paused`, the saga row is
  `PAUSED`, and `application.recover_sagas()` (the path used by `python -m app.recover`) confirms the order.
- `tests/test_architecture.py` - all Phase 5 module guards plus the Phase 8 infrastructure seams.

**Copied from earlier phases**

- `tests/api/` - the unchanged public-contract suite, including `test_openapi_contract.py` with
  nineteen operations and the documented 402 response;
- `tests/domain/` - pure money, e-mail, cart, product and order rules;
- `tests/modules/` - customers, catalog, notifications and ordering service behaviour;
- `tests/test_messaging.py` - event vocabulary, in-memory broker and notification consumer flow;
- `tests/conftest.py`, `tests/fakes.py`, `tests/helpers.py` - fixtures and shared HTTP helpers.

### Fixtures

`tests/conftest.py` builds a fresh in-memory SQLite engine with `StaticPool` for every test:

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

`application` wires `FakeClock` and `FakePaymentGateway`; `client` creates the app with
`init_database_on_startup=False` so tests never touch `data/advanced.db`, RabbitMQ or Redis. The cache
and idempotency tests use the real `Application` wiring: `create_app` registers the middleware, and the
tests inspect `application.cache` and the `idempotency_records` table directly.

### Running the suite

```powershell
cd 08-advanced-patterns
.\.venv\Scripts\python.exe -m pytest -q
```

Expected:

```text
189 passed, 1 warning in ~7s
```

### What is deliberately not tested

A real broker or Redis server (adapters are exercised through ports and fakes), inter-service HTTP or
network partitions, dead-letter exchanges, idempotency-record expiry, cache stampede protection, and load
or performance benchmarks beyond the conditional SQL updates the tests already cover.

---

## 17. How to Run Locally

### Prerequisites

- Python 3.12 or newer;
- no broker or Redis server needed - memory adapters are the defaults.

### Install

```powershell
cd 08-advanced-patterns
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`pika` and `redis` are listed in `requirements.txt` but are imported lazily, so simply having them
installed does not start any external service.

### Test

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Expected: `189 passed, 1 warning`.

### Start the API

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

The `data/` directory is kept in the repository with `.gitkeep`; on first start the app creates
`data/advanced.db` inside it. Open `http://localhost:8000/docs` to see the nineteen operations and the
optional `Idempotency-Key` parameter on mutations.

### Configuration

Copy `.env.example` to `.env` to override defaults:

```dotenv
DATABASE_URL=sqlite:///./data/advanced.db
BROKER_BACKEND=memory                 # rabbitmq needs a broker you provide
CACHE_BACKEND=memory                  # redis needs a server you provide
CACHE_ENABLED=true
CACHE_TTL_SECONDS=30
OUTBOX_RELAY_MODE=sync                # worker leaves rows for app.relay
OUTBOX_BATCH_SIZE=50
SAGA_PAUSE_AFTER=                     # e.g. CHARGE_PAYMENT to simulate a crash
```

Leave `SAGA_PAUSE_AFTER` empty for normal runs; set it to `CHARGE_PAYMENT` to simulate a crash after that step.

### Your first five minutes

```bash
curl -s localhost:8000/health
curl -s -X POST localhost:8000/api/v1/customers -H 'Content-Type: application/json' -H 'Idempotency-Key: create-ada' -d '{"name":"Ada Lovelace","email":"ada@example.com"}'
curl -s -X POST localhost:8000/api/v1/products -H 'Content-Type: application/json' -d '{"name":"Mouse","price":"19.99","stock_quantity":5}'
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H 'Content-Type: application/json' -d '{"product_id":1,"quantity":1}'
curl -s -i localhost:8000/api/v1/customers/1/cart
curl -s -X POST localhost:8000/api/v1/customers/1/orders -H 'Content-Type: application/json' -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'
curl -s localhost:8000/api/v1/customers/1/notifications
```

Inspect the tables with any SQLite browser, or from PowerShell if the `sqlite3` CLI is available:

```powershell
sqlite3 data\advanced.db "SELECT event_id,event_type,status,attempts FROM outbox_messages;"
sqlite3 data\advanced.db "SELECT saga_id,status,current_step FROM saga_instances;"
```

### The command-line tools

```powershell
# Publish pending outbox rows left by worker mode or a crash
.\.venv\Scripts\python.exe -m app.relay

# Resume or compensate non-terminal checkout sagas
.\.venv\Scripts\python.exe -m app.recover

# Only with BROKER_BACKEND=rabbitmq and a broker you provide
.\.venv\Scripts\python.exe -m app.worker
```

`python -m app.relay` prints the number published and the number still pending. `python -m app.recover`
prints how many sagas changed. Both initialize a missing schema first, so they work before the API has
ever started.

Section 24 lists concrete experiments for every switch described above.

### Troubleshooting

| Symptom | Likely cause |
|---|---|
| `data/advanced.db` not created | Relative SQLite paths resolve from the phase directory; start uvicorn there and keep the `data/` directory present. |
| Notifications never appear | Relay mode is `worker`; run `python -m app.relay`. |
| Duplicate notification in the table | Check that the consumer wrote its `processed_events` marker in the same transaction. |
| `503 saga_paused` | Expected crash simulation; run `python -m app.recover`. |
| `409 idempotency_conflict` | The key was already used for a different method, path or body. |
| No `X-Cache` header | Caching disabled, non-API path, non-GET, or a non-200 response. |
| `python -m app.worker` exits immediately | `BROKER_BACKEND` is not `rabbitmq`; the memory consumer lives in the API. |

---

## 18. Common Mistakes

1. **Committing before writing the outbox row.** `session.commit()` followed by `outbox.add()` recreates
   the dual-write bug. The repository never commits; `AppScope.commit()` owns the order, and a test checks it.
2. **Assuming the outbox gives exactly-once delivery.** It gives at-least-once. A relay can publish and crash
   before marking the row, so a consumer must deduplicate; the `processed_events` marker is not optional.
3. **Writing the notification and its processed marker in separate transactions.** A crash between them
   either duplicates the e-mail or loses the marker. Both writes belong in one consumer transaction.
4. **Storing the card number "for recovery convenience."** A security liability and unnecessary: the saga
   stores the gateway reference. A test asserts the card string is not in the payload.
5. **Recharging during saga recovery.** Recovery reads the committed `CHARGE_PAYMENT` step; with no successful
   charge it compensates. It never invents a payment.
6. **Treating `SagaPaused` as a failure to retry.** The step already committed, so retrying would reserve stock
   again. Return 503 with the recovery command and resume the existing saga.
7. **Forgetting to drain the event collector.** A saga step and the final scope commit share the hook. Without
   `drain()`, a later commit writes a duplicate row and the unique constraint turns success into a 500.
8. **Storing 5xx idempotency responses.** A transient outage becomes a permanent replayed error. Only responses
   below 500 are durable outcomes.
9. **Using a key as the only fingerprint.** Keys are client-chosen; without method, path and body, one token
   can replay an unrelated request.
10. **Caching health, docs or non-200 GETs.** Only `GET /api/v1/...` with a 200 response is cached.
11. **Invalidating on failed mutations.** A rolled-back mutation changes nothing; evicting on 5xx discards good
    cached reads.
12. **Depending on Redis or RabbitMQ in tests.** They are optional; lazily imported memory defaults keep the
    suite offline.
13. **Adding foreign keys to infrastructure tables.** Outbox, marker, saga and idempotency rows are replayed
    and pruned independently; foreign keys would couple their lifetime to business rows.
14. **Adding the saga to a module.** Only `SagaOrdering` and composition know about it; the API only names
    `SagaPaused` in the error translator.

---

## 19. Advantages

- **Facts survive broker outages.** A committed outbox row is queryable; the relay retries after any
  outage instead of silently losing the notification.
- **Checkout progress survives process death.** The saga row records every reserved unit, created order
  and gateway answer, so recovery is deterministic and idempotent.
- **Failure modes are explicit.** Declines, pauses, compensation, poison rows and key conflicts have
  names, tests and HTTP responses an operator can read without a stack trace.
- **Retries are safe for clients.** An optional header makes a mutation replayable; the 402 case proves
  even a declined checkout can be retried without a second charge.
- **Reads are cheaper without a second model.** Cache-aside avoids repeated queries while the database
  stays authoritative and the API unchanged; no projection or rebuild is needed.
- **External systems stay optional.** Memory defaults keep the run and tests offline; RabbitMQ or Redis
  are configuration and adapter changes, not rewrites.
- **Boundaries remain enforceable.** Architecture tests check imports, transaction order, table names and
  foreign keys, so accidental coupling fails the build.

---

## 20. Disadvantages

- **More tables and more code.** Ninety application files implement the same nineteen operations; four
  infrastructure tables and several adapters must be understood and operated.
- **At-least-once is not exactly-once.** Every consumer must be idempotent, and duplicate delivery is
  normal rather than exceptional.
- **Saga logic is subtle.** Compensation ordering, partial reservations and recovery branches are easy to
  get wrong; the code is longer than one transaction.
- **A single database could have been simpler.** Checkout would be atomic with one ACID transaction; the
  saga deliberately teaches a shape real distributed systems need.
- **Idempotency creates storage responsibility.** Keys need lifetime rules and client discipline; without
  expiry the table grows forever.
- **Cache invalidation is a permanent tax.** Every new mutation must be reviewed for affected GET families;
  broad prefixes waste misses, narrow ones serve stale data.
- **Operations are still manual.** Relay and recovery are hand-invoked; production needs scheduling,
  monitoring and dead-letter handling.
- **No real scaling demonstration.** One process and one SQLite file do not prove independent scaling; the
  seams are real, the deployment exercise is not.

---

## 21. When Should We Use This Architecture?

- **An event must not be lost** - an outbox when a business fact must survive a broker outage or a crash
  after commit.
- **A workflow spans boundaries** - a saga when participants cannot share one transaction: another
  service, a payment gateway or a separate database.
- **Clients retry mutations** - request idempotency for checkout and payment endpoints, especially where
  a retry could move money.
- **Reads dominate and are expensive** - cache-aside when the same GETs repeat and bounded staleness is
  acceptable.
- **Failures must be explainable** - durable rows turn "something went wrong" into "this saga is paused
  at this step."

A concrete checklist: can you name the transaction that makes data and event atomic? Is every consumer
idempotent? Does the saga store enough facts to recover without the original request? Which mutations are
keyed, and for how long? Which GET families does each mutation invalidate? Who runs the CLIs, and how do
they know to? Do tests assert failure paths, not only the happy path?

---

## 22. When Should We NOT Use This Architecture?

- **One local transaction is enough** - if all work fits one database with no external side effect, a saga
  adds code without safety.
- **The volume is tiny** - a handful of users and cheap queries do not justify idempotency storage or a
  cache.
- **The team cannot operate the machinery** - relays, recovery and poison rows need monitoring and runbooks;
  unowned infrastructure causes incidents.
- **Strong read-after-write is mandatory** - cache-aside leaves a staleness window; skip it or add
  read-your-writes handling.
- **The domain changes daily** - saga steps and invalidation rules must follow every business change.
- **You want a message bus to fix modeling** - an outbox makes delivery reliable; it does not decide which
  events should exist or which module owns a fact.

> These patterns are not free upgrades. Each is a bet that a specific failure is expensive enough to
> justify durable state and operational work. Phase 8 shows four such bets, with failure modes visible in
> tests.

---

## 23. Comparison with Previous Implementations

### The same system, eight times

| # | Phase | Deployables | Databases | Tests | Main lesson |
|---:|---|---:|---:|---:|---|
| 1 | Layered | 1 | 1 | 87 | Technical layers |
| 2 | Clean | 1 | 1 | 118 | Dependency inversion |
| 3 | Hexagonal | 1 | 1 | 161 | Ports and adapters |
| 4 | Modular monolith | 1 | 1 | 138 | Enforced module contracts |
| 5 | Event-driven | 1 + worker | 1 | 159 | Asynchronous notification |
| 6 | Microservices | 6 | 5 | 111 | Independent deployables |
| 7 | CQRS | 1 | 2 | 130 | Separate read and write models |
| 8 | Advanced Patterns | 1 + optional CLIs | 1 | 189 | Outbox, saga, idempotency, caching |

Test counts are not rankings. They reflect how coverage is distributed, not quality.

### Measured size

| Metric | Phase 7 CQRS | Phase 8 Advanced Patterns |
|---|---:|---:|
| Application `.py` files | 51 | 90 |
| Application lines (non-blank) | 3,619 | 5,625 |
| Test `.py` files | 25 | 29 |
| Test lines (non-blank) | 1,846 | 2,825 |
| Tests (collected) | 130 | 189 |
| Databases | 2 | 1 |
| Deployables | 1 | 1 + three CLIs |

Phase 8 returns to one database but adds four infrastructure seams. The extra lines are mostly the
orchestrator, the middleware, adapters and the tests that prove their failure paths.

### Phase 5 versus Phase 8: publishing

| Aspect | Phase 5 direct publish | Phase 8 outbox |
|---|---|---|
| Event storage | In-memory collector, drained after commit | `outbox_messages` row in the same transaction |
| Broker down after commit | Notification lost | Row stays `PENDING`, relay retries |
| Delivery guarantee | Best effort | At-least-once |
| Duplicate delivery | Not addressed | `processed_events` markers |
| Observation | Log line | Queryable `status`, `attempts`, `last_error` |

Phase 5 was honest about the gap; Phase 8 replaces silent loss with retryable delivery.

### Workflow and reads versus Phases 6 and 7

Phase 6 used HTTP choreography and compensations with no durable log, so a crash between a charge and a
local commit could leave a charge with no order. Phase 8 keeps the vocabulary but persists every step in
`saga_instances`, exposes a pause point and recovers without recharging. Phase 7 split reads and writes
into two models in two databases; Phase 8 keeps one model behind a cache. A CQRS read row is derived data
with a rebuild procedure, a cached response a byte copy with a TTL - both accept staleness but solve
different problems: query shape versus query cost.

### Idempotency versus retries without a key

| Question | Plain retry | With `Idempotency-Key` |
|---|---|---|
| Duplicate customer possible? | Yes | No, the first response is replayed |
| Declined checkout retried | Charges again if the card is changed | Replays 402, no second charge |
| Client can distinguish success from lost response? | No | Yes, the stored response is the answer |
| Cost | None | One table row per keyed mutation |

### Delivery guarantees compared

| Phase | Guarantee | Failure mode |
|---|---|---|
| 5 | At-most-once in practice | Event lost after commit |
| 6 | Best effort across HTTP | No durable workflow state |
| 7 | Projection after commit | Read stale, 503, rebuild required |
| 8 | At-least-once with deduplication | Duplicate delivery, poison rows, stale cache |

### What improved, and what got harder

Improved: a broker outage no longer loses an event; checkout pauses and resumes from durable facts;
repeated mutations replay; hot GETs are served with a visible `X-Cache` header; state is inspectable via
`/health` and the CLIs. Harder: four new tables and two optional dependencies; compensation and recovery
code; keys clients and operators must manage; invalidation rules for every new mutation.

### Honest conclusion

Phase 8 does not make the happy path shorter. It makes bad days recoverable. The public API stayed
identical on purpose: comparing architectures fairly means holding the contract still and changing what
happens behind it.

---

## 24. Advanced Learning Exercises

1. **Flip the relay mode.** Set `OUTBOX_RELAY_MODE=worker`, restart, check out, inspect
   `outbox_messages`, then run `python -m app.relay`. Repeat with `sync` and compare when the notification
   becomes visible.
2. **Insert a poison outbox row.** Add an `outbox_messages` row with `payload_json="{not valid json"`,
   run the relay and confirm a valid row after it is still published while the poison row stays
   `PENDING` with one attempt. `tests/test_outbox.py` already does this.
3. **Pause a real checkout.** Set `SAGA_PAUSE_AFTER=CHARGE_PAYMENT`, create a cart, check out and note
   the 503 `saga_id`. Run `python -m app.recover`, then `GET /orders/{id}` and confirm one charge.
4. **Pause before the charge.** Set `SAGA_PAUSE_AFTER=CREATE_ORDER`, recover and verify that no payment
   was invented: the saga becomes `COMPENSATED` and stock is restored.
5. **Recover twice.** After a successful recovery, run `python -m app.recover` again. It should report
   zero changes and leave `updated_at` untouched.
6. **Disable the cache.** Set `CACHE_ENABLED=false`, repeat a GET twice and confirm there is no
   `X-Cache` header and no cache storage. Restore it and observe MISS then HIT.
7. **Use Redis.** Set `CACHE_BACKEND=redis` with a Redis server you provide, repeat the HIT/MISS
   experiment and stop Redis to confirm requests degrade to misses instead of 500s.
8. **Reuse an idempotency key.** Send the same key with a different body and read the 409 envelope.
   Then send the original body again and confirm the original response still replays.
9. **Replay a declined checkout.** Checkout with a `0002` card and a key, repeat the exact request and
   assert `fake_gateway.charges` or the provider log contains one call.
10. **Try a 5xx with a key.** Inject a failing handler, observe that no idempotency record is written,
    then fix the handler and retry with the same key.
11. **Extend the outbox.** Add a third event type, register it in `EVENT_TYPES` and prove the relay can
    publish it without any change to command handlers.
12. **Dead-letter poison rows.** After three attempts, move a failing row to a dead-letter table and
    decide whether the main relay should keep retrying it forever.
13. **Add a fifth saga step.** Insert a `SEND_EMAIL` step after confirmation with its own commit and
    compensation story. Update the state diagram and the tests.
14. **Make recovery automatic.** Replace the manual CLI with a small loop that polls recoverable sagas.
    Explain what prevents two workers from recovering the same row.
15. **Add idempotency expiry.** Give `idempotency_records` a retention window and design what happens
    when a client replays a key after the row was pruned.
16. **Narrow an invalidation prefix.** Replace the broad `GET|/api/v1/customers/` eviction with
    owner-specific keys. Write the test that catches the stale cart you will inevitably create.
17. **Measure cache effectiveness.** Instrument `InMemoryCache.stats`, run a mixed GET/mutation workload
    and report hit rate versus eviction count.
18. **Argue for a transaction.** Write a short design note recommending Phase 5 for this system and
    name the evidence - broker reliability, retry rate, workflow size - that would change your mind.

---

## Summary

Phase 8 does not add a feature. It adds memory of failure.

```text
commit, then publish           ->  event row committed with the data
workflow in a stack frame      ->  durable saga with steps and compensations
blind retry of a POST          ->  fingerprinted response replay
GET that repeats all work      ->  cache-aside with HIT/MISS and invalidation
process death loses context    ->  python -m app.relay / python -m app.recover
```

It delivers:

```text
at-least-once delivery with idempotent consumers
checkout that can be paused, inspected and resumed
mutations that are safe to retry with an optional key
cached GETs that are cheap without changing the public contract
189 offline tests covering both happy paths and failure paths
```

The bill is visible too:

```text
four infrastructure tables and two optional external systems
compensation code that must track every new step
cache invalidation that must track every new mutation
keys and relay rows that need operational ownership
```

> Advanced patterns are not decorations on a working system. They are answers to questions that only
> get asked when something fails: where is the event, where did the workflow stop, did this request
> already run, and can this answer be served without doing the work again. Phase 8 keeps the question
> "what does the API do?" identical to every earlier phase and changes only the quality of the answers
> under stress.

---

## Start Here

⬅️ [Phase 7 - CQRS](../07-cqrs/README.md)  •  [Lab Home](../README.md)

**Next:** none - you have reached the final phase of the lab.
