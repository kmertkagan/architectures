# Software Architecture Learning Lab

One e-commerce / order management system, implemented **eight times** with eight different architectures
and patterns. Same business capabilities, same API shape where it makes sense, deliberately different
structure.

The purpose is not to declare a winner. It is to make architectural trade-offs tangible: you can read the
same checkout flow in a layered monolith, a clean-architecture codebase, a modular monolith, an
event-driven system, microservices, a CQRS model and an outbox/saga implementation, and feel what each
one costs.

> Each implementation is independent. There is **no shared application code** between phase directories.
> Duplication is intentional: each phase must be readable on its own.

---

## Table of Contents

1. [The Business System](#1-the-business-system)
2. [The Implementations](#2-the-implementations)
3. [Comparison Table](#3-comparison-table)
4. [Key Comparisons](#4-key-comparisons)
5. [Repository Layout](#5-repository-layout)
6. [Technology Choices](#6-technology-choices)
7. [How to Use This Lab](#7-how-to-use-this-lab)
8. [Documentation Conventions](#8-documentation-conventions)
9. [Roadmap](#9-roadmap)

---

## 1. The Business System

Every phase implements the same core capabilities:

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

These rules are the invariant across all eight implementations. They are what makes the comparison fair.

1. **Money is exact.** Stored as integer minor units, exposed as `Decimal`.
2. **Order history is immutable.** Order lines snapshot the product name and unit price.
3. **The cart is intent, not a reservation.** Stock is reserved only at checkout.
4. **Overselling is impossible.** Stock reservation is atomic at the storage level.
5. **A declined payment must not consume stock.** It is restored before the failure is reported.
6. **Cancellation happens once.** It restores stock and refunds the successful payment exactly once.
7. **Fulfilment is a state machine.** `CONFIRMED → SHIPPED → DELIVERED`; cancellation is a separate use
   case because it has inventory and financial side effects.
8. **The client never supplies prices or totals.** The server computes them.

### Payment simulation

No real gateway. Any card number ending in `0002` is declined; everything else is approved:

```
4242 4242 4242 4242  -> approved
4000 0000 0000 0002  -> declined
```

---

## 2. The Implementations

| # | Directory | Architecture / pattern | Status |
|---|---|---|---|
| 01 | [`01-layered-architecture/`](01-layered-architecture/) | Layered architecture (router → service → repository → model) | **Implemented** |
| 02 | [`02-clean-architecture/`](02-clean-architecture/) | Clean Architecture (domain, use cases, ports, adapters) | **Implemented** |
| 03 | [`03-hexagonal-architecture/`](03-hexagonal-architecture/) | Hexagonal / Ports & Adapters | **Implemented** |
| 04 | [`04-modular-monolith/`](04-modular-monolith/) | Modular monolith with explicit module boundaries | **Implemented** |
| 05 | [`05-event-driven/`](05-event-driven/) | Event-driven architecture with RabbitMQ | **Implemented** |
| 06 | [`06-microservices/`](06-microservices/) | Microservices with independent services and data | **Implemented** |
| 07 | [`07-cqrs/`](07-cqrs/) | CQRS with separated read and write models | **Implemented** |
| 08 | [`08-advanced-patterns/`](08-advanced-patterns/) | Outbox, saga, idempotency, Redis caching | **Implemented** |

Each directory contains:

- runnable source code,
- `README.md` in English,
- `README.tr.md` in Turkish with the same content,
- tests that prove the business rules.

Phases were added one at a time. A phase is only listed as implemented when its code runs and its tests
pass. Documentation is written after the code, against the behavior that actually exists.

---

## 3. Comparison Table

All eight rows are measured against the real code. No phase is marked implemented until its tests pass.

| Architecture | Main idea | Complexity | Maintainability | Scalability | Testability | Infrastructure | Best use cases |
|---|---|---|---|---|---|---|---|
| **01 Layered** | Split code into HTTP, business, persistence and data layers; dependencies point down | Low | Good for CRUD; degrades when the domain is complex | Vertical only; one deployable, one database | Fair: pure rules are easy, use cases need a real DB | Python process + SQLite | Internal tools, admin backends, MVPs, CRUD-heavy systems |
| **02 Clean** | Business entities and use cases in the center; frameworks and DB at the edge | Medium | High: rules survive framework and DB changes | Vertical; deployment can be split later | High: use cases testable with fakes | Python process + SQLite | Long-lived products with non-trivial business rules |
| **03 Hexagonal** | Explicit ports and adapters around an application core | Medium | High: adapters are swappable per side | Vertical; adapters scale independently | High: driven and driving adapters are replaceable | Python process + SQLite | Systems with multiple transports or storage backends |
| **04 Modular Monolith** | One deployment, strong module boundaries and module-owned data | Medium–High | High if boundaries are enforced | Horizontal per module (scaled copies) | High within a module; contract tests at boundaries | One process + one DB with module schemas | Teams that want microservice discipline without distributed operations |
| **05 Event-Driven** | Modules/services communicate through events on a broker | High | Medium: flows are decoupled but harder to trace | High: consumers scale independently | Medium: needs broker and async test harness | RabbitMQ + workers + DB | Notifications, integrations, workflows with several consumers |
| **06 Microservices** | Independently deployable services with their own data | Very high | Medium: local reasoning is easy, global reasoning is hard | Highest: independent scaling and deployment | High per service, hard end-to-end | Five databases + six processes + a gateway | Large organizations with independent teams and scaling needs |
| **07 CQRS** | Separate write model and read model, each optimized | High | Medium: two models to keep consistent | High: reads and writes scale separately | Medium: two sides to test plus projection correctness | Two SQLite files + in-process projector | Read-heavy systems, dashboards, complex query needs |
| **08 Advanced** | Outbox for reliable events, saga for distributed transactions, idempotency, Redis cache | Very high | Medium: more moving parts, but failures are explicit | High | Medium–High: failure paths must be tested deliberately | RabbitMQ, Redis, DB, workers | Payment flows, distributed transactions, at-least-once delivery |

Complexity is measured in concepts a new developer must learn before making a safe change, not in lines
of code.

### Measured size

| Phase | Application files | Application lines (non-blank) | Test files | Test lines (non-blank) | Tests |
|---|---:|---:|---:|---:|---:|
| 01 Layered | 49 | 1,793 | 18 | 1,148 | 87 |
| 02 Clean | 58 | 3,233 | 29 | 2,033 | 118 |
| 03 Hexagonal | 63 | 3,650 | 35 | 2,471 | 161 |
| 04 Modular Monolith | 62 | 3,159 | 24 | 1,635 | 138 |
| 05 Event-Driven | 69 | 3,785 | 25 | 2,014 | 159 |
| 06 Microservices | 86 | 5,375 | 18 | 2,079 | 111 |
| 07 CQRS | 51 | 3,619 | 25 | 1,846 | 130 |
| 08 Advanced | 90 | 5,625 | 29 | 2,825 | 189 |

The numbers are counted from the production and test Python files of each phase. They are not a quality
score; they show what each boundary costs. Hexagonal adds about 13% more application code and 22% more
test code than Clean, in exchange for explicit ports, a second transport and adapter-substitution tests.
Modular Monolith is slightly smaller than Hexagonal because it dropped the CLI adapter and the
port-per-operation layer, but it carries more boundary-specific tests than the layered version: removing
a transport is a size win, while enforcing contracts and table ownership is a testing cost. Event-Driven
is about 20% larger than Modular Monolith in non-blank application lines and 23% larger in non-blank test
lines, for the same HTTP API: the growth is an event vocabulary, two broker adapters, a consumer, a
worker and the tests that pin their failure modes. Microservices is about 42% larger than Event-Driven in
non-blank application lines for the same nineteen operations, because every service carries its own
configuration, database module, error classes, clock and handlers, plus the gateway and four HTTP
adapters. Its test count is lower than Phase 3 and Phase 5: the services are smaller, and end-to-end
coverage is concentrated in eight scenarios that cross process boundaries. Phase 7 is smaller than Phase 6
in application lines because it returns to one deployable, yet it has more test files because commands,
queries, projections and architecture guards each need dedicated coverage. It has two databases rather than
five and keeps the public contract at nineteen operations. Phase 8 is the largest single-phase jump:
advanced patterns add four infrastructure seams (outbox, saga, idempotency store, cache) and four new
failure-path test files while keeping the same nineteen operations. That growth is the price of making
retries, crashes and cache staleness explicit instead of hoping they do not happen.

---

## 4. Key Comparisons

These are the questions the lab exists to answer. Each is introduced here and demonstrated in the phase
where the code can actually prove it. Links are added as phases land.

### Layered vs Clean Architecture

Layered architecture organizes code by **technical layer** (HTTP, business, SQL). Clean Architecture
organizes code by **distance from the domain**: entities and use cases in the center, frameworks and
databases at the edge, with dependencies pointing inward.

The practical difference appears when you change infrastructure. In Phase 1, a service imports
SQLAlchemy's `Session` and commits transactions itself; in Phase 2, a use case depends on repository
interfaces and the ORM lives in an adapter. Phase 1 tests need SQLite; Phase 2 use-case tests can use
in-memory fakes.

Layered is cheaper to start. Clean is cheaper to keep when the domain and the number of integrations grow.

### Clean vs Hexagonal Architecture

They share the same core idea: the domain must not depend on delivery mechanisms or storage. Hexagonal
makes the boundary explicit with **ports** (interfaces) and **adapters** (implementations), and treats
every external actor symmetrically: HTTP, CLI, message consumer, database, payment provider.

Clean Architecture is a layered onion with named rings and use-case interactors. Hexagonal is a core with
a left side (driving adapters) and a right side (driven adapters). In practice, most Hexagonal codebases
are Clean codebases with different vocabulary. The useful distinction is what each emphasizes: Clean
emphasizes dependency direction and use-case boundaries; Hexagonal emphasizes symmetry and replaceable
adapters.

### Modular Monolith vs Microservices

Both enforce module boundaries. A modular monolith keeps them **in one process and one deployment**; a
microservice architecture puts each module in **its own process and often its own database**.

Microservices buy independent deployment, independent scaling and failure isolation, and pay with network
calls, partial failure, distributed transactions, versioned contracts, duplicate data and operational
overhead. A modular monolith gets most of the design discipline (explicit contracts, module-owned data, no
reaching into another module's tables) without the distributed systems tax.

The right question is not "monolith or microservices" but "how strong do the boundaries need to be, and
who needs to deploy independently?"

Phase 4 answers the first half of that question in code: four modules, one contract file per module,
prefixed tables, no cross-module foreign keys and a single request-scoped transaction. Phase 6 keeps the
same capabilities but gives each module its own process and database, which is exactly when the cheap
atomic checkout turns into a saga or an outbox workflow.

### Synchronous vs Asynchronous

Synchronous calls are simple: the caller knows success or failure immediately, and one transaction can
cover the work. They also couple availability and latency: if the callee is slow or down, the caller is
slow or down.

Asynchronous messaging decouples time and availability, enables retries and multiple consumers, and makes
partial failure normal. The cost is eventual consistency: the caller gets an acknowledgement, not a
result. Bugs become timing-dependent, and debugging spans a broker.

Rule of thumb: use synchronous calls for queries and for operations whose outcome the user must know now;
use asynchronous messages for side effects that can happen later (notifications, projections, analytics).

Phase 5 draws that line inside one checkout. The order, stock reservation and payment stay synchronous
because the customer cannot be told "order placed" before they succeed. The confirmation e-mail becomes
an event consumed after the database commit, so it can fail or lag without undoing a paid order. The API
response does not change; only the delivery guarantee does.

Phase 6 draws the same line again, but at process boundaries. Every call in checkout crosses the network
and every call can fail independently, so the flow is synchronous where the answer is needed immediately
(reserve stock, charge the card) and best-effort after the local commit (the e-mail). It shows what
synchronous communication costs when the callee is a separate deployable rather than an in-process
function.

### Message Queue vs Event Bus

A **message queue** is point-to-point: a producer sends a command or job, one consumer processes it, and
the message is removed. It is a work queue with competing consumers.

An **event bus** is publish/subscribe: a producer publishes a fact, many subscribers may react, and the
publisher does not know or care who listens. Adding a consumer does not change the producer.

The distinction is intent. "Send an email" is a command for a queue. "OrderConfirmed happened" is an event
for a bus. RabbitMQ can implement both with different exchange types, which is why the lab uses it in
Phase 5 and shows the semantic difference rather than just the technology.

Phase 5's topology is deliberately the smallest event bus: one topic exchange (`ecommerce.events`), one
routing key per event type (`order.placed`, `order.cancelled`) and one durable queue per consumer
(`ecommerce.notifications`). A second consumer would get its own queue bound to the same exchange; sharing
one queue would make the consumers compete instead of both receiving every fact.

### CQRS vs CRUD

CRUD uses one model for reading and writing: the same tables, the same shape, the same code path. It is
simple and works until reads and writes have different shapes, volumes or performance needs.

CQRS separates the write model (commands, invariants, normalized state) from the read model (denormalized
projections optimized for specific queries). The write side stays authoritative; the read side is derived
and eventually consistent.

CQRS is not a synonym for "better". It roughly doubles the model surface and requires projection
maintenance, rebuilds and consistency thinking. Use it when read and write workloads genuinely diverge.

[Phase 7](07-cqrs/README.md) implements this literally: `write_*` tables live in one SQLite file,
`read_*` tables in another, and `app/projections.py` is the only module allowed to bridge them. Commands
return DTOs, queries return the same DTOs from denormalized views, and a failed projection produces
`503 projection_error` because the write already committed. A rebuild command and architecture tests keep
the two sides honest.

### CQRS vs Event Sourcing

CQRS separates **how you read** from **how you write**. Event sourcing changes **what you store**: instead
of current state, you store the ordered sequence of events that produced it, and state is a fold over that
sequence.

They are often combined but independent. You can have CQRS with a normal state-stored write model
(Phase 7), and you can have event sourcing without separate read models. Event sourcing gives a perfect
audit log and temporal queries, and costs schema evolution for events, snapshots, replays and a steeper
learning curve.

[Phase 7](07-cqrs/README.md) is the concrete CQRS-without-event-sourcing example: the write store keeps
current state in normalized tables and the read store is derived from it. Its projection events carry only
aggregate keys, not event history, so a rebuild re-copies current state instead of replaying a log.

### Saga vs Database Transactions

A database transaction gives **atomicity across one database**: all writes commit or none do, with
isolation. It cannot span services without distributed transactions, which are operationally expensive and
rarely supported end to end.

A saga replaces atomicity with **a sequence of local transactions plus compensating actions**. If step 3
fails, steps 1 and 2 are undone by explicit compensations (refund, release stock). There is no isolation:
intermediate states are visible, so you need idempotency and careful ordering.

Use a transaction when the work fits in one database. Use a saga when it genuinely spans services, and
accept that you are trading consistency guarantees for availability and independence.

Phase 6 has the **shape** of a saga and none of its durability: checkout calls catalog reserve, then
payments charge, and compensates with release/refund when a later step fails. But there is no saga log and
no recovery worker, so a crash between the charge and the local commit leaves a charge with no order.
[Phase 8](08-advanced-patterns/README.md) closes that gap with a durable saga log, compensations and a
recovery CLI that resumes from stored state.

### Outbox vs Direct Publishing

Direct publishing writes to the database and publishes to the broker as two separate operations. If the
process crashes between them, the event is lost or the database write is lost while the event exists:
the classic dual-write problem.

The **outbox pattern** writes the business change and the event row in the **same database transaction**.
A separate relay reads unpublished outbox rows and publishes them, marking them as sent. Delivery becomes
at-least-once, so consumers must be idempotent, but the business change and the event can no longer
disagree.

Phase 5 shows direct publishing and its failure mode; Phase 8 shows the outbox fix. In Phase 5 the
business write commits first and the event is published afterwards, so a rollback can never emit a
phantom event. The reverse case is real and is tested: if publishing fails after the commit, the order and
stock survive, the notification is lost, and the HTTP client may still have received `201` because the
publish happens in dependency teardown. In Phase 8 the event row is committed with the business data, the
relay retries pending rows, and a processed-event marker prevents duplicate notifications. At-least-once
replaces silent loss; exactly-once is not promised.

---

## 5. Repository Layout

```text
architecture/
├── README.md                       # this file
├── README.tr.md                    # Turkish version
├── .gitignore
│
├── 01-layered-architecture/        # implemented
│   ├── app/
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 02-clean-architecture/          # implemented
│   ├── app/                        # domain, application, infrastructure, presentation
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 03-hexagonal-architecture/      # implemented
│   ├── app/                        # core (domain, application, ports), adapters, composition
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 04-modular-monolith/            # implemented
│   ├── app/                        # shared, modules/{customers,catalog,ordering,notifications}, api
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 05-event-driven/                # implemented
│   ├── app/                        # shared, messaging, modules/{customers,catalog,ordering,notifications}, api
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 06-microservices/               # implemented
│   ├── gateway/                    # public API, routing only, no database
│   ├── services/                   # customers, catalog, ordering, payments, notifications
│   ├── tests/                      # per-service, gateway, end-to-end stack, architecture guards
│   ├── run_all.py                  # starts six uvicorn processes
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 07-cqrs/                        # implemented
│   ├── app/                        # shared, adapters, write, read, projections, api
│   ├── tests/                      # API, domain, write, read, projections, architecture guards
│   ├── app/rebuild.py              # read-model recovery command
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
└── 08-advanced-patterns/           # implemented
    ├── app/                        # modules, outbox, saga, cache, idempotency, messaging, api
    ├── tests/                      # API, domain, module, outbox, saga, cache, idempotency guards
    ├── data/                       # local SQLite file (gitignored)
    ├── app/relay.py                # outbox delivery command
    ├── app/recover.py              # saga recovery command
    ├── README.md
    ├── README.tr.md
    ├── requirements.txt
    └── pytest.ini
```

Every phase directory is self-contained: it has its own virtual environment, tests and documentation, and
no phase imports application code from another phase.

---

## 6. Technology Choices

| Concern | Choice | Why |
|---|---|---|
| Language | Python 3.12+ | Readable, concise, widely understood; keeps the architecture visible instead of buried in boilerplate |
| Web framework | FastAPI | Typed DTOs, dependency injection, OpenAPI docs out of the box |
| ORM | SQLAlchemy 2.x | Real transaction and constraint semantics; works with SQLite and PostgreSQL |
| Validation | Pydantic 2.x | Request/response contracts and explicit validation errors |
| Database | SQLite (one file per service in Phase 6, two files in Phase 7, one file with infrastructure tables in Phase 8) | Zero setup; separate files make data ownership and read/write separation physical |
| Tests | Pytest + HTTPX | Fast in-process tests, fixtures, clear assertions |
| Messaging | RabbitMQ (Phase 5) | Real broker semantics: queues, exchanges, routing, acknowledgements |
| Inter-service calls | HTTPX (Phase 6) | Explicit timeouts and pluggable transports; the network becomes a testable adapter |
| Cache | Redis (Phase 8 only) | Demonstrates cache-aside and invalidation where it is justified |
| Migrations | Alembic (when schema evolution matters) | `create_all()` is not a deployment strategy |

### Explicitly excluded

- **Docker / Compose / Kubernetes.** The lab is about architecture, not container orchestration; every
  phase runs as local processes.
- **Shared libraries between phases.** Each phase must be readable alone. Duplicated helpers are cheaper
  than hidden coupling in a teaching repository.
- **Authentication and authorization.** Out of scope for all phases unless a phase's lesson requires it;
  it would add noise without changing the architectural comparison.
- **Cloud services.** Everything runs locally.

---

## 7. How to Use This Lab

### If you are learning architecture

1. Read Phase 1 completely and run it. Use `/docs` to execute the checkout and cancellation flows.
2. Break it: remove `selectinload`, use a float price, replace the conditional stock update with
   check-then-act, and watch the tests fail. The failure is the lesson.
3. Read Phase 2 and compare the same checkout use case. Ask what became easier and what became harder.
4. Continue in order. Each phase's README has a "Comparison With Previous Implementations" section and
   exercises that build on the previous one.

### If you are evaluating a design for your own system

Read the comparison table, then read the phase whose constraints match yours. Pay more attention to the
"Disadvantages" and "When should we NOT use this" sections than to the advantages; they are where the
real decision lives.

### If you are reviewing the code

Each phase is standalone. Start from its README, then read the five files listed under "Where to look
first". Every phase has a test suite that encodes the shared business rules, which makes cross-phase
behavioral comparison possible.

---

## 8. Documentation Conventions

- Every phase README uses the **same 24-section structure** so phases can be read side by side.
- English (`README.md`) and Turkish (`README.tr.md`) versions carry the same content.
- Diagrams are Mermaid and render on GitHub.
- Code snippets are taken from the working implementation, not invented.
- Status codes, paths and error codes in the docs are verified against the code and tests.
- Limitations are documented as limitations. A deliberate simplification is labeled as such, never
  presented as a best practice.

---

## 9. Roadmap

| Phase | Focus | What it should make obvious |
|---|---|---|
| 01 | Layered | Where code belongs; the cost of services knowing the ORM |
| 02 | Clean | Dependency inversion; testing use cases without a database |
| 03 | Hexagonal | Symmetric adapters; multiple transports on one core |
| 04 | Modular Monolith | Strong boundaries without distributed operations |
| 05 | Event-Driven | Decoupling side effects; eventual consistency and direct-publish failure |
| 06 | Microservices | Independent deployment; the real cost of distribution |
| 07 | CQRS | Read/write divergence; projections and their consistency |
| 08 | Advanced | Outbox, saga, idempotency, caching under failure |

Each phase stops for review before the next one begins. The repository is built incrementally on purpose:
an architecture lab that is generated all at once teaches much less than one where each decision is made
in front of you.

---

## Start Here

→ [Phase 1 — Layered Architecture](01-layered-architecture/README.md) ·
[Türkçe](01-layered-architecture/README.tr.md)

→ [Phase 2 — Clean Architecture](02-clean-architecture/README.md) ·
[Türkçe](02-clean-architecture/README.tr.md)

→ [Phase 3 — Hexagonal Architecture](03-hexagonal-architecture/README.md) ·
[Türkçe](03-hexagonal-architecture/README.tr.md)

→ [Phase 4 — Modular Monolith](04-modular-monolith/README.md) ·
[Türkçe](04-modular-monolith/README.tr.md)

→ [Phase 5 — Event-Driven Architecture](05-event-driven/README.md) ·
[Türkçe](05-event-driven/README.tr.md)

→ [Phase 6 — Microservices](06-microservices/README.md) ·
[Türkçe](06-microservices/README.tr.md)

→ [Phase 7 — CQRS](07-cqrs/README.md) ·
[Türkçe](07-cqrs/README.tr.md)
