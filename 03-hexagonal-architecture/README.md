# Phase 3 — Hexagonal Architecture (Ports & Adapters)

An educational **E-Commerce / Order Management API** built with **FastAPI, SQLAlchemy, Pydantic and
SQLite**.

This is the third implementation in the Software Architecture Learning Lab. Phase 2 already moved the
business rules into a framework-free core, but its HTTP layer still named concrete use-case classes and
its composition root handed out a container with an `Engine` and a `sessionmaker`. Phase 3 makes the
boundary explicit on **both sides**:

```text
driving adapter  →  driving port  →  core  →  driven port  →  driven adapter
   (HTTP, CLI)                      (use cases)                (SQL, payment, email)
```

The same core is now reachable through two completely different delivery mechanisms. The HTTP adapter and
the command-line adapter share no code and know nothing about each other. They both depend on the same
input ports and call the same use cases.

The goal is not more features. The goal is to feel the difference between "the domain does not import
SQLAlchemy" and "any adapter can be replaced without touching the core" — and to make that difference
testable rather than aspirational.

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

An order-management backend with the following business capabilities:

| Capability | Behavior |
|---|---|
| Customers | Create, read, partially update. Every customer owns one cart. |
| Products | Create, list, search, read, update, set stock. |
| Cart | Add, merge, change quantity, remove, compute totals from current prices. |
| Checkout | Turn a cart into an order, freeze prices, reserve stock, simulate payment. |
| Payments | Simulated provider: approve, decline, keep a reference, refund on cancellation. |
| Orders | Detail, history, cancellation, fulfilment status transitions. |
| Inventory | Atomic reservation, release after decline or cancellation, oversell prevention. |
| Notifications | Simulated e-mails that are persisted and visible through the API and the CLI. |

### Shared business rules

These rules are deliberately identical to Phase 1 and Phase 2. Keeping them identical is what makes the
comparison fair.

1. **Money is exact.** Stored as integer cents, exposed as `Decimal`.
2. **Order history is immutable.** Order lines freeze the product name and unit price.
3. **A cart is intent, not a reservation.** Stock is reserved only during checkout.
4. **Overselling is impossible.** Stock reservation is atomic in the persistence adapter.
5. **A declined payment must not consume stock.** Stock is released before the error is reported.
6. **Cancellation happens once.** It restores stock and refunds the successful payment exactly once.
7. **Fulfilment is a state machine.** `CONFIRMED → SHIPPED → DELIVERED`; cancellation is a separate
   use case because it has inventory and financial side effects.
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
| `app/core/ports/driving.py` | The core's public surface: 18 input ports that adapters may call. |
| `app/core/ports/driven.py` | The core's requirements: repositories, unit of work, gateway, sender, clock, health. |
| `Application` façade | Exposes every use case as a driving port; adapters never import a use-case class. |
| CLI adapter | A second driving adapter that calls the same ports without FastAPI. |
| Port conformance tests | Prove every use case satisfies its port and every UoW satisfies the driven contract. |
| Adapter contract suite | Runs the same expectations against SQLAlchemy and the in-memory fake. |
| Symmetry guard | The architecture test now forbids driving adapters from importing driven adapters. |

### Scope boundaries

Deliberately absent:

- authentication and authorization,
- Docker / Compose / Kubernetes,
- a real payment or e-mail provider,
- Alembic migrations (`create_all()` builds the schema),
- horizontal scaling, caching, message brokers.

These belong to later phases. This phase isolates one lesson: **make every boundary an explicit port and
prove that the adapters are substitutable.**

---

## 2. What Problem Does This Architecture / Pattern Solve?

Phase 2 was already a clean architecture. The domain did not import SQLAlchemy, use cases depended on
Protocols, and tests were fast. So what was still wrong?

### Problem 1: the driving side had no port

Routers imported concrete use-case classes:

```python
from app.application.use_cases.orders import CheckoutOrderUseCase

@router.post("/customers/{customer_id}/orders")
def checkout(
    customer_id: int,
    payload: OrderCreate,
    use_case: CheckoutOrderUseCase = Depends(get_checkout_order_use_case),
):
    ...
```

The dependency arrows still pointed inward, but the HTTP adapter was glued to an implementation. To
replace checkout with a decorated or composed variant, you had to edit the router. More importantly, the
"application boundary" existed only as a convention: there was no single type that said *this is what an
adapter is allowed to call*.

### Problem 2: the composition root leaked infrastructure

Phase 2's `Container` exposed `engine` and `session_factory`. That was convenient for tests, but it meant
an adapter could bypass the ports and start writing SQL. A boundary that can be bypassed is a suggestion,
not a boundary.

### Problem 3: substitutability was never tested

The repository had one HTTP adapter and one SQL adapter. Nothing in the test suite proved that the HTTP
layer would still work if the driving adapter changed, or that the in-memory fake genuinely behaved like
the SQL unit of work. Fake drift could hide integration bugs.

### Problem 4: the vocabulary was asymmetric

Everything outside the core was called "infrastructure" or "presentation". That hides a useful symmetry:
HTTP and the database are both **adapters**, just on opposite sides of the core. One drives the
application; the other is driven by it.

### The anti-pattern this phase exists to prevent

```python
# DO NOT DO THIS: a driving adapter constructs a use case directly and
# reaches into the database, so it can never be swapped or tested in isolation.
from app.core.application.use_cases.orders import CheckoutOrderUseCase
from app.adapters.driven.persistence.repositories import SqlAlchemyOrderRepository

def checkout(customer_id: int, card: str) -> None:
    session = SessionLocal()
    use_case = CheckoutOrderUseCase(
        uow=SqlAlchemyUnitOfWork(session),
        clock=SystemClock(),
        gateway=SimulatedPaymentGateway(),
        notifications=SimulatedEmailSender(SystemClock()),
    )
    use_case.execute(Checkout(customer_id, card, "Ada"))
```

A CLI written this way knows the database, the gateway and the use-case constructor. Change any of them
and the CLI changes too.

### What Hexagonal changes

| Concern | Phase 2 | Phase 3 |
|---|---|---|
| HTTP → core | Router depends on a concrete use-case class | Router depends on a driving-port Protocol |
| Core surface | Implicit: "import a use case" | Explicit: `app/core/ports/driving.py` |
| Composition output | `Container` with engine and session factory | `Application` exposing ports and an `initialize` hook |
| Delivery mechanisms | HTTP only | HTTP and CLI, sharing zero adapter code |
| Adapter substitution | Claimed by the architecture | Proved by port and contract tests |
| Adapter vocabulary | presentation / infrastructure | driving / driven |
| Adapter coupling | Not checked | Architecture test forbids cross-adapter imports |

The point is not that Phase 2 was wrong. It was a correct clean architecture. The point is that a boundary
becomes real when it is **named, narrow, and tested**.

---

## 3. What Is the Architecture?

Hexagonal Architecture — also called **Ports & Adapters** — puts the application core in the middle and
surrounds it with adapters. The core exposes **ports**: interfaces that describe what it offers and what it
needs. Adapters implement or call those ports. Nothing in the core knows which adapter is attached.

### The shape

| Part | Contains | Depends on |
|---|---|---|
| **Core — domain** | Entities, value objects, enums, domain errors, state rules | Standard library and itself |
| **Core — application** | Use cases, commands, `PageResult`, application errors | Domain |
| **Core — ports** | Driving and driven `Protocol` definitions | Domain and application types |
| **Driving adapters** | HTTP routers, Pydantic schemas, dependency wiring, CLI | Driving ports, commands, domain types |
| **Driven adapters** | SQLAlchemy models, mappers, repositories, UoW, gateway, sender, clock, health | Driven ports, domain types |
| **Composition root** | `Application`, `build_application()` | Everything; the only module allowed to know all concrete types |

### Driving and driven

- A **driving adapter** (primary / input) starts an operation. HTTP is one. The CLI is another. A test, a
  worker or a message consumer would be others.
- A **driven adapter** (secondary / output) is called by the core. Repositories, the payment gateway, the
  notification sender, the clock and the health probe are driven adapters.
- A **driving port** is an interface the core implements and an adapter calls. In this phase each use case
  satisfies a Protocol such as `CheckoutPort`.
- A **driven port** is an interface the core calls and an adapter implements, such as `UnitOfWork` or
  `PaymentGateway`.

### The dependency rule

```text
driving adapter ──▶ driving port ◀── core (implements)
                                      │
                                      ▼
                                 driven port ◀── driven adapter (implements)
```

- `app/core/**` imports no framework, no adapter and no composition root.
- Driving adapters import ports and commands; they never import a use-case class or a driven adapter.
- Driven adapters import ports and domain types; they never import a driving adapter.
- `app/composition.py` is the only module that names every concrete adapter.
- `tests/test_architecture.py` parses imports and fails on violations.

### What each part knows

**Domain**

- `Money` is an exact, non-negative cent amount.
- `Email` normalizes itself once at construction.
- `Cart.add_product()` enforces availability and stock limits.
- `Order.cancel()` and `Order.transition_to()` enforce the state machine.
- Domain errors carry a `code`, a message and structured `details`.

**Application**

- One class per business operation: `CreateCustomerUseCase`, `CheckoutOrderUseCase`, …
- Commands are immutable dataclasses. `UNSET` distinguishes "not sent" from "sent as null".
- Use cases orchestrate: load → ask the domain → persist → commit → return a domain object.

**Ports**

- `driving.py` describes 18 use-case-shaped contracts.
- `driven.py` describes the repository, UoW, gateway, sender, clock and health contracts.
- Every Protocol is `@runtime_checkable`, so substitutability can be asserted with `isinstance`.
- `app/core/ports/__init__.py` intentionally re-exports nothing. Import the side you mean.

**Driving adapters**

- HTTP validates, builds a command, calls exactly one port, maps the result to a DTO.
- The CLI parses arguments, builds the same commands, calls the same ports, serializes to JSON.
- Neither adapter contains a business rule or a SQL statement.

**Driven adapters**

- `models.py` holds dumb SQLAlchemy rows.
- `mappers.py` translates rows ↔ domain entities.
- `repositories.py` owns SQL, eager loading, atomic stock updates and compare-and-set transitions.
- `unit_of_work.py` shares one session and one transaction across all repositories.
- `payments.py`, `notifications.py`, `clock.py`, `health.py` provide simulated and system adapters.

**Composition root**

- Builds driven adapters from settings.
- Returns an `Application` whose factory methods are typed as driving ports.
- Injects the clock, gateway and sender into checkout/cancel use cases.
- Provides `initialize()` so the outer edge creates the schema — the core never calls `create_all()`.

### Deliberate simplifications

| Simplification | Why | What a production system would do |
|---|---|---|
| `create_all()` instead of migrations | Schema evolution is not this phase's lesson | Versioned migrations with Alembic |
| Synchronous FastAPI endpoints | Keeps use cases plain Python | Async endpoints and async ports |
| Simulated payment and e-mail | Reproducible tests and demos | Provider SDKs, tokens, retries, idempotency keys |
| One process, one SQLite file | Zero infrastructure | PostgreSQL, pooling, replicas |
| No authentication | Noise that does not change the architecture comparison | OAuth2 / JWT at the edge |
| Notification persisted inside the order transaction | Keeps the lab observable | Outbox + relay, because network I/O must not live inside a DB transaction |
| CLI reuses the same SQLite database | Demonstrates a second adapter cheaply | A separate client process calling a remote API or a queue |

These are labeled simplifications, not best practices.

### WHY / WHAT / HOW / WHEN

| Question | This phase's answer |
|---|---|
| **WHY** | To make the application boundary explicit on both sides and to prove adapters are replaceable instead of merely claiming it. |
| **WHAT** | A framework-free core with driving and driven ports; adapters on the left and right; a composition root that exposes ports only. |
| **HOW** | `Protocol` ports, a port-returning `Application` façade, HTTP and CLI driving adapters, SQLAlchemy driven adapters, port-conformance tests, adapter contract tests and an import guard. |
| **WHEN** | When the system has more than one delivery mechanism, may swap storage or providers, or when the team needs the boundary to be reviewable and testable. |

---

## 4. Architecture Diagram

### The hexagon

```mermaid
flowchart LR
    subgraph Driving["Driving adapters (left)"]
        HTTP["HTTP<br/>FastAPI routers + schemas"]
        CLI["CLI<br/>argparse commands"]
        TEST["Tests<br/>ports + fakes"]
    end

    subgraph Core["Application core"]
        direction TB
        IN["Driving ports<br/>CreateCustomerPort … ListNotificationsPort"]
        UC["Use cases<br/>customers, products, carts, orders, notifications"]
        OUT["Driven ports<br/>UnitOfWork, PaymentGateway, …"]
        DOM["Domain<br/>entities, value objects, rules"]
        IN --> UC
        UC --> OUT
        UC --> DOM
    end

    subgraph Driven["Driven adapters (right)"]
        SQL["SQLAlchemy<br/>repositories + UoW"]
        PAY["Simulated<br/>payment gateway"]
        MAIL["Simulated<br/>e-mail sender"]
        SYS["Clock +<br/>health probe"]
    end

    HTTP --> IN
    CLI --> IN
    TEST --> IN
    OUT -. implemented by .-> SQL
    OUT -. implemented by .-> PAY
    OUT -. implemented by .-> MAIL
    OUT -. implemented by .-> SYS
```

The left and right sides are symmetric. HTTP does not sit "above" the core and the database does not sit
"below" it. Both are details at the edge.

### The dependency rule in detail

```mermaid
flowchart LR
    HA["HTTP adapter"] --> PIN["Driving port"]
    CA["CLI adapter"] --> PIN
    PIN -. implemented by .-> UC["Use case"]
    UC --> POUT["Driven port"]
    POUT -. implemented by .-> SQL["SQL adapter"]
    POUT -. implemented by .-> SIM["Simulated adapters"]
    COMP["Composition root"] --> HA
    COMP --> CA
    COMP --> UC
    COMP --> SQL
    COMP --> SIM

    classDef core fill:#eef,stroke:#446,stroke-width:2px;
    class PIN,UC,POUT core;
```

Dotted arrows are dependency inversion: the core owns the interface, the adapter supplies the
implementation. The composition root is outside the hexagon because *someone* has to know the concrete
types.

### Port symmetry

```mermaid
flowchart TB
    subgraph Left["Driving ports: what the world can ask"]
        direction LR
        L1["CreateCustomerPort"]
        L2["CheckoutPort"]
        L3["CancelOrderPort"]
        L4["… 15 more"]
    end

    subgraph Right["Driven ports: what the core needs"]
        direction LR
        R1["UnitOfWork<br/>6 repositories"]
        R2["PaymentGateway"]
        R3["NotificationSender"]
        R4["Clock / HealthProbe"]
    end

    Left --- Core["Core"] --- Right
```

A driving port is implemented **by the core**. A driven port is implemented **by an adapter**. Same word
"port", opposite direction of implementation.

### Module-level view

```mermaid
flowchart TB
    main["app/main.py<br/>create_app"]
    comp["app/composition.py<br/>Application + build_application"]
    hdeps["adapters/driving/http/deps.py"]
    routers["adapters/driving/http/routers"]
    schemas["adapters/driving/http/schemas"]
    errors["adapters/driving/http/errors.py"]
    cli["adapters/driving/cli/main.py"]
    ucs["core/application/use_cases"]
    pin["core/ports/driving.py"]
    pout["core/ports/driven.py"]
    domain["core/domain"]
    repos["adapters/driven/persistence"]
    adapters["adapters/driven/*.py"]

    main --> comp
    main --> routers
    main --> errors
    routers --> schemas
    routers --> hdeps
    hdeps --> pin
    hdeps --> comp
    cli --> comp
    cli --> pin
    ucs -. satisfies .-> pin
    ucs --> pout
    ucs --> domain
    repos -. implements .-> pout
    adapters -. implements .-> pout
    comp --> repos
    comp --> adapters
```

---

## 5. Folder Structure

```text
03-hexagonal-architecture/
├── app/
│   ├── core/                              # the hexagon: no frameworks, no adapters
│   │   ├── domain/
│   │   │   ├── entities/
│   │   │   │   ├── customer.py            # rename / change e-mail / change phone
│   │   │   │   ├── product.py             # price, stock and availability invariants
│   │   │   │   ├── cart.py                # merge, stock limits, derived total
│   │   │   │   ├── order.py               # frozen lines, state machine, cancellation
│   │   │   │   ├── payment.py             # pending / success / failed / refunded
│   │   │   │   └── notification.py
│   │   │   ├── enums.py
│   │   │   ├── exceptions.py              # DomainError, ValidationError, BusinessRuleViolation
│   │   │   ├── rules.py                   # allowed order transitions
│   │   │   ├── value_objects.py           # Money, Email
│   │   │   └── __init__.py
│   │   │
│   │   ├── application/
│   │   │   ├── commands.py                # immutable inputs + UNSET sentinel
│   │   │   ├── common.py                  # PageResult[T]
│   │   │   ├── exceptions.py              # NotFoundError, ConflictError, PaymentDeclinedError
│   │   │   ├── use_cases/
│   │   │   │   ├── base.py                # UseCase(uow, clock)
│   │   │   │   ├── customers.py
│   │   │   │   ├── products.py
│   │   │   │   ├── carts.py
│   │   │   │   ├── orders.py              # checkout, cancel, history, status
│   │   │   │   └── notifications.py
│   │   │   └── __init__.py
│   │   │
│   │   └── ports/                         # the boundary, in two directions
│   │       ├── driving.py                 # 18 input ports (the core's public API)
│   │       ├── driven.py                  # repositories, UoW, gateway, sender, clock, health
│   │       └── __init__.py                # documentation only; no re-exports
│   │
│   ├── adapters/
│   │   ├── driving/                       # they start a use case
│   │   │   ├── http/
│   │   │   │   ├── routers/               # customers, products, carts, orders, notifications, health
│   │   │   │   ├── schemas/               # Pydantic DTOs + to_command()/from_entity()
│   │   │   │   ├── deps.py                # request-scoped UoW, port-typed use cases
│   │   │   │   └── errors.py              # exception → HTTP envelope
│   │   │   └── cli/
│   │   │       └── main.py                # argparse → same ports → JSON
│   │   │
│   │   └── driven/                        # the core calls them
│   │       ├── persistence/
│   │       │   ├── models.py              # SQLAlchemy rows only
│   │       │   ├── mappers.py             # row ↔ domain
│   │       │   ├── repositories.py        # SQL, eager loading, atomic updates
│   │       │   └── unit_of_work.py        # one session, one transaction
│   │       ├── clock.py                   # SystemClock
│   │       ├── database.py                # engine, SQLite pragmas, create_all
│   │       ├── health.py                  # DatabaseHealthProbe
│   │       ├── notifications.py           # SimulatedEmailSender
│   │       └── payments.py                # SimulatedPaymentGateway
│   │
│   ├── composition.py                     # Application + build_application()
│   ├── config.py                          # pydantic-settings
│   ├── main.py                            # create_app()
│   └── __init__.py
│
├── tests/
│   ├── domain/                            # 35 pure tests
│   ├── application/                       # 38 use-case tests with fakes
│   ├── infrastructure/                    # 8 SQLAlchemy adapter tests
│   ├── api/                               # 34 HTTP contract tests
│   ├── core/                              # 20 port-conformance tests
│   ├── contracts/                         # 16 shared adapter-contract tests
│   ├── cli/                               # 3 CLI driving-adapter tests
│   ├── fakes.py
│   ├── helpers.py
│   ├── conftest.py
│   └── test_architecture.py               # 7 import guards
│
├── .env.example
├── pytest.ini
├── requirements.txt
├── README.md
└── README.tr.md
```

The folder names now state the dependency rule. `core/` is the inside. `adapters/driving/` is the left
edge. `adapters/driven/` is the right edge. `composition.py` is the only place that touches all three.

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
| E-mail validation | email-validator | `>=2.2,<3.0` |
| Database | SQLite | standard-library driver |
| CLI | `argparse` | standard library |
| Tests | Pytest + HTTPX / TestClient | `pytest>=8.3,<9.0`, `httpx>=0.27,<1.0` |

### Technologies deliberately not present

- **Alembic.** Schema evolution is not this phase's lesson; `create_all()` keeps setup small.
- **A dependency-injection container library.** `build_application()` and FastAPI dependencies are enough
  to keep wiring explicit. A container framework would hide the very arrows this phase is about.
- **Docker.** Every phase runs as a local process.
- **Redis / RabbitMQ.** Caching and messaging belong to later phases.
- **Click / Typer / Rich.** The CLI is intentionally `argparse` so the adapter contains no framework
  magic: arguments, commands, ports, JSON.

---

## 7. Why Did We Choose These Technologies?

**Python 3.12+.** Architecture should be visible in the code. Python lets entities, protocols and use
cases read like the diagrams instead of disappearing under boilerplate.

**FastAPI.** Typed request parsing, dependency injection and OpenAPI generation. Most importantly, it can
live entirely in `adapters/driving/http/`. The framework is a delivery detail, not the application.

**SQLAlchemy 2.x.** Real transactions, constraints and conditional updates matter for the stock lesson.
It also keeps the adapter boundary honest: the ORM appears only in `adapters/driven/persistence/`.

**Pydantic 2.x.** Validates HTTP input and serializes output. It is deliberately not used for domain
entities or application commands. `to_command()` / `from_entity()` make the translation explicit.

**SQLite.** Zero setup and it supports the conditional `UPDATE ... WHERE stock >= n` that prevents
overselling. Its lack of a native timezone type is handled by a `UTCDateTime` decorator in the adapter.

**`typing.Protocol` instead of ABC.** Ports do not force adapters to inherit from anything. A fake is a
valid implementation as long as it has the right methods. `@runtime_checkable` lets tests assert that
substitution actually holds.

**`argparse`.** The CLI exists to prove that the core is transport-independent. A heavyweight CLI
framework would add noise without adding architectural evidence.

### Alternatives considered

| Decision | Alternative | Why we did not choose it here |
|---|---|---|
| Structural `Protocol` ports | Abstract base classes | More inheritance and import coupling; `Protocol` is lighter and matches fakes naturally |
| Driving ports per use case | One `ApplicationService` interface with 18 methods | Convenient, but a single fat interface makes substitution coarse and hides which operation changed |
| `Application` façade returning ports | Adapters receive a service locator | A locator hides dependencies; explicit factory methods keep them visible |
| Hand-written mappers | Pydantic `from_attributes` everywhere | Would pull Pydantic into the domain or application boundary |
| One use case per operation | A multi-method service | Simpler in small apps; hides dependencies and becomes a mini-monolith |
| CLI with `argparse` | Click / Typer | Fewer dependencies and a clearer demonstration of "no web framework needed" |
| Explicit composition root | Global singleton container | Hidden dependencies, harder tests, framework leakage |

---

## 8. Important Concepts

### Driving port versus driven port

A driving port is a promise the **core makes to the outside**: "you may call this operation". A driven
port is a promise the **outside makes to the core**: "I can load a customer" or "I can charge a card".

```python
# app/core/ports/driving.py
@runtime_checkable
class CheckoutPort(Protocol):
    def execute(self, command: Checkout) -> Order: ...


# app/core/ports/driven.py
@runtime_checkable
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

`CheckoutOrderUseCase` never inherits from `CheckoutPort`. It satisfies it structurally because it has
the right `execute` signature. The test suite asserts that:

```python
assert isinstance(CheckoutOrderUseCase(...), CheckoutPort)
```

### Structural typing and `@runtime_checkable`

`@runtime_checkable` only checks that the required attributes exist. It does not check types, argument
names or return values. That is a deliberate trade-off:

- it catches "the method was renamed" and "the adapter is missing a capability";
- it does not replace static typing or contract tests;
- the adapter contract suite covers behavior, which `isinstance` cannot.

Together they answer two different questions: *does the shape match?* and *does the behavior match?*

### The `Application` façade

Adapters must not import `CheckoutOrderUseCase`. They receive an `Application` and ask for a port:

```python
@dataclass(frozen=True, slots=True)
class Application:
    _unit_of_work: Callable[[], UnitOfWork]
    clock: Clock
    gateway: PaymentGateway
    notifications: NotificationSender
    health_probe: HealthProbe
    initialize: Callable[[], None]

    def checkout(self, uow: UnitOfWork) -> CheckoutPort:
        return CheckoutOrderUseCase(
            uow, self.clock, self.gateway, self.notifications
        )

    def cancel_order(self, uow: UnitOfWork) -> CancelOrderPort:
        return CancelOrderUseCase(
            uow, self.clock, self.gateway, self.notifications
        )
```

The return annotation is the contract. If a use case stops satisfying its port, this module is where the
compiler and the port tests complain.

### Composition root

The core cannot import adapters, and adapters cannot wire themselves. `composition.py` is outside the
hexagon and knows every concrete type:

```python
def build_application(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
) -> Application:
    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    return Application(
        _unit_of_work=lambda: SqlAlchemyUnitOfWork(factory()),
        clock=clock,
        gateway=gateway or SimulatedPaymentGateway(),
        notifications=SimulatedEmailSender(clock),
        health_probe=DatabaseHealthProbe(factory),
        initialize=lambda: init_db(engine),
    )
```

Notice what it does **not** expose: no `engine`, no `session_factory`, no repositories. An adapter that
wants to bypass the core has nothing to grab.

### Port ownership

Ports are defined where they are used, not where they are implemented:

- driving ports live in the core because the core implements them;
- driven ports live in the core because the core calls them.

This is the dependency inversion point. If `driven.py` imported SQLAlchemy, the inversion would be
cosmetic.

### Unit of Work and the transaction boundary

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

FastAPI creates one UoW per request and closes it in a `finally` block. The CLI does the same per command.
Closing an uncommitted session rolls back.

### Commands and `UNSET`

PATCH needs three states per field: not sent, sent with a value, sent as null. Pydantic models know
`model_fields_set`, but the application layer cannot import Pydantic. The solution is an immutable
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

The HTTP schema decides which fields are present and builds the command. The use case checks
`is not UNSET` before applying a change. The CLI can do the same without Pydantic.

### Why the CLI imports commands but not use cases

A command is an input DTO. It is part of the call contract, exactly like the port's argument type. A
use-case class is an implementation. The CLI may name `Checkout`; it may not name `CheckoutOrderUseCase`.

```python
# allowed: a driving adapter builds the input and calls a port
port = application.checkout(uow)
order = port.execute(Checkout(customer_id=1, card_number="4242…", card_holder="Ada"))
```

### Explicit DTO mapping

The HTTP adapter does not rely on `from_attributes` for domain objects. It maps explicitly:

```python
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

### Atomic stock reservation

The race belongs to the adapter, not the domain:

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

### Compare-and-set transitions

Cancellation and fulfilment use the current status in the `WHERE` clause, so two concurrent requests
cannot both succeed:

```python
update(OrderModel)
.where(OrderModel.id == order_id, OrderModel.status == expected)
.values(status=target)
```

The domain still decides whether the transition is legal. The adapter only makes the write conditional.

### Errors at the edge

Domain `ValidationError` or `BusinessRuleViolation`; application `NotFoundError`, `ConflictError` or
`PaymentDeclinedError`. None of them import FastAPI. `adapters/driving/http/errors.py` maps them to status
codes and one JSON envelope. The CLI maps the same errors to a JSON error object and exit code `1`.

### WHY / WHAT / HOW / WHEN in this phase

- **WHY** make both sides of the hexagon explicit: a boundary you cannot name is a boundary you cannot
  review or replace.
- **WHAT** driving and driven ports, a port-returning `Application`, two driving adapters, driven
  adapters, a composition root and conformance tests.
- **HOW** `Protocol` + `runtime_checkable`, explicit factory methods, adapter-isolated imports, one UoW
  per operation, and an AST test that fails on violations.
- **WHEN** when more than one transport exists, storage or providers may change, or when the team needs
  adapter substitutability to be a tested fact.

---

## 9. How Does a Request Travel Through the Application?

### HTTP checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant R as HTTP router
    participant D as deps.py
    participant A as Application
    participant P as CheckoutPort
    participant U as UnitOfWork
    participant DB as SQLite
    participant G as PaymentGateway
    participant N as NotificationSender

    C->>R: POST /api/v1/customers/1/orders
    R->>D: Depends(get_checkout_order_use_case)
    D->>A: get_application(request)
    D->>A: unit_of_work()
    D->>A: checkout(uow)
    A-->>D: CheckoutPort
    D-->>R: CheckoutPort
    R->>R: OrderCreate.to_command()
    R->>P: execute(command)
    P->>U: customers.get(1)
    U->>DB: SELECT customer
    P->>U: carts.get_by_customer(1)
    U->>DB: SELECT cart + items + products
    P->>P: validate stock and availability
    P->>P: Order.create() freezes lines and total
    P->>U: orders.add(order)
    U->>DB: INSERT order + items
    P->>U: products.reserve_stock(...)
    U->>DB: UPDATE ... WHERE stock >= qty
    P->>G: charge(amount, card, reference)
    alt approved
        G-->>P: PaymentResult(success, SIM-...)
        P->>U: mark succeeded, clear cart, add notification
        P->>U: commit()
        P-->>R: Order
        R-->>C: 201 CONFIRMED
    else declined
        G-->>P: PaymentResult(declined)
        P->>U: mark failed, release stock
        P->>U: commit() failure record
        P-->>R: PaymentDeclinedError
        R-->>C: 402 payment_declined
    end
```

The router validates, builds a command, calls exactly one port and maps the result. It knows nothing about
SQL, stock rules or payment rules. The port hides the use-case class entirely.

### CLI checkout: the same core, no HTTP

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant C as CLI adapter
    participant A as Application
    participant P as CheckoutPort
    participant UC as CheckoutOrderUseCase
    participant DB as SQLite

    U->>C: python -m app.adapters.driving.cli.main checkout ...
    C->>C: argparse → Checkout command
    C->>A: build_application(settings)
    C->>A: initialize()
    A->>DB: create_all()
    C->>A: unit_of_work()
    C->>A: checkout(uow)
    A-->>C: CheckoutPort
    C->>P: execute(command)
    P->>UC: same orchestration as HTTP
    UC->>DB: same repositories, same transaction
    UC-->>P: Order
    P-->>C: Order
    C-->>U: JSON
```

The two sequence diagrams meet at `CheckoutPort`. Everything above the port is transport-specific.
Everything below it is shared.

### A read request: `GET /api/v1/products?search=keyboard`

1. The router receives `limit`, `offset`, `search` and `is_active`.
2. It builds a `ListProducts` command.
3. It calls `application.list_products(uow).execute(command)`.
4. `ListProductsUseCase` asks `uow.products.list(...)`.
5. The SQL adapter runs a filtered, paginated query and maps rows to entities.
6. The router maps each entity with `ProductRead.from_entity()`.

There is no shortcut from a router to SQLAlchemy.

### The anti-pattern this phase prevents

```python
# Not present in Phase 3: the router reaches directly into the ORM.
@router.get("/products")
def list_products(db: Session = Depends(get_db)):
    return db.scalars(select(ProductModel)).all()
```

This shortcut couples the HTTP contract to the persistence model and bypasses validation, mapping and the
core. The architecture guard also blocks the imports that would make it possible.

---

## 10. Step-by-Step Workflow

### Application startup

1. `create_app()` reads settings through `get_settings()`.
2. If no `Application` was supplied, it calls `build_application(settings)`.
3. `build_application()` creates the engine, session factory, clock, gateway, sender, health probe and an
   `initialize` callable.
4. `create_app()` stores the `Application` on `app.state.application`.
5. FastAPI lifespan calls `application.initialize()` unless tests disabled it.
6. `initialize()` imports the persistence models and runs `Base.metadata.create_all()`.
7. Routers are mounted under `/api/v1`; `/health` stays outside the version prefix.
8. Routers depend on port types, not use-case types.

### Happy-path checkout over HTTP

1. The router validates `OrderCreate`; `to_command()` produces a `Checkout` command.
2. `get_uow()` creates one `SqlAlchemyUnitOfWork` for the request.
3. `deps.py` asks `Application.checkout(uow)` for a `CheckoutPort`.
4. `CheckoutOrderUseCase` loads the customer and cart through driven ports.
5. It validates product availability and current stock.
6. `Order.create()` freezes names and prices and computes the total with `Money`.
7. `orders.add(order)` inserts the order and lines and assigns the id.
8. Each line is reserved with a conditional `UPDATE`. A lost race raises a conflict and rolls back.
9. A `PENDING` `Payment` is created and attached to the order.
10. The gateway charges the total. On success the payment becomes `SUCCESS` and the order `CONFIRMED`.
11. The cart is cleared and an `ORDER_CREATED` notification is recorded.
12. `commit()` persists order, stock, payment, cart and notification together.
13. The use case reloads the order and returns a domain entity.
14. The router maps it with `OrderRead.from_entity()` and returns `201`.

### Happy-path checkout over the CLI

1. `argparse` parses `checkout --customer 1 --card … --holder …`.
2. The adapter builds an `Application` from the same settings and calls `initialize()`.
3. It opens a UoW and asks for the `CheckoutPort`.
4. The same `Checkout` command runs through the same use case.
5. The adapter serializes the returned order to JSON and prints it.

No HTTP, router, Pydantic schema or FastAPI dependency is involved. That is the proof.

### Declined payment

1. Stock has already been reserved.
2. The gateway returns a failure reason.
3. The payment becomes `FAILED`, the order `PAYMENT_FAILED`.
4. `release_stock()` returns every reserved line.
5. `commit()` records the failed attempt.
6. The use case raises `PaymentDeclinedError`.
7. HTTP maps it to `402 payment_declined` with the order id; the CLI prints an error object and exits `1`.
8. The cart is intentionally kept so the customer can retry with another card.

### Cancellation

1. The order is loaded with its lines and payment.
2. `order.cancel(now)` checks the state machine and sets `CANCELLED` and `cancelled_at`.
3. `orders.try_transition(expected=CONFIRMED, target=CANCELLED, cancelled_at=now)` performs a
   compare-and-set. A concurrent cancellation loses and receives `409`.
4. Stock is returned for every line.
5. The successful payment is refunded through the gateway and marked `REFUNDED`.
6. An `ORDER_CANCELLED` notification is recorded.
7. `commit()` persists all of it.
8. The response is `200` with the cancelled order.

### Fulfilment status

1. The order is loaded.
2. `order.transition_to(target)` validates `CONFIRMED → SHIPPED → DELIVERED`.
3. `orders.try_transition(expected=current, target=target)` makes the write conditional.
4. An invalid transition raises `BusinessRuleViolation` and maps to `409 invalid_transition`.
5. `PATCH /orders/{id}/status` can never cancel; cancellation is a separate use case with financial
   side effects.

---

## 11. Explanation of Important Code Files

### `app/core/ports/driving.py`

The central lesson of the phase. It declares 18 input ports, one per business operation:

```python
@runtime_checkable
class CheckoutPort(Protocol):
    def execute(self, command: Checkout) -> Order: ...
```

Why it matters: a driving adapter can be written against this file alone. It does not need to know that
`CheckoutOrderUseCase` exists.

Alternative: one `ApplicationService` Protocol with 18 methods. Simpler to inject, but it hides which
operation an adapter uses and makes substitution coarse.

### `app/core/ports/driven.py`

The core's requirements: six repository Protocols, `UnitOfWork`, `PaymentGateway`,
`NotificationSender`, `Clock` and `HealthProbe`, plus the `PaymentResult` value object.

This is where dependency inversion happens. If this file imports SQLAlchemy, the architecture is broken.
The guard test enforces that it does not.

### `app/composition.py`

The only module that knows `SimulatedPaymentGateway`, `SimulatedEmailSender`, `DatabaseHealthProbe` and
`SqlAlchemyUnitOfWork` together.

It returns an `Application` whose factory methods are annotated with driving ports. It exposes no engine
or session factory. Tests pass an in-memory engine and a fake gateway; production passes nothing.

The `initialize` callable is the schema hook. The core never calls `create_all()` itself.

### `app/core/application/use_cases/orders.py`

Checkout orchestration is the clearest example of the phase. It:

- loads through ports,
- asks the domain to validate and freeze,
- reserves stock atomically,
- calls the payment port,
- records a notification,
- owns the transaction boundary,
- raises application errors rather than HTTP exceptions.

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

### `app/adapters/driving/http/deps.py`

FastAPI binding for the left side of the hexagon:

```python
def get_application(request: Request) -> Application:
    return request.app.state.application


def get_uow(application: Application = Depends(get_application)) -> Iterator[UnitOfWork]:
    uow = application.unit_of_work()
    try:
        yield uow
    finally:
        uow.close()


def get_checkout_order_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> CheckoutPort:
    return application.checkout(uow)
```

Every dependency is annotated with a port. The routers never see a use-case class.

### `app/adapters/driving/http/routers/orders.py`

The router is a translator:

```python
def create_order(
    customer_id: int,
    payload: OrderCreate,
    use_case: CheckoutPort = Depends(get_checkout_order_use_case),
) -> OrderRead:
    command = payload.to_command(customer_id)
    return OrderRead.from_entity(use_case.execute(command))
```

Validation, one command, one port, one DTO mapping.

### `app/adapters/driving/cli/main.py`

The second driving adapter. It imports `Application`, ports, commands and domain types — never a use-case
class, never FastAPI or SQLAlchemy. It calls `application.initialize()`, opens a UoW, asks for a port and
prints JSON.

This file is the executable proof that the core is transport-independent.

### `app/adapters/driven/persistence/repositories.py`

The SQL adapter. Two details deserve attention:

1. **Eager loading.** `selectinload(CartModel.items).selectinload(CartItemModel.product)` prevents the
   N+1 queries that mapping every line would cause.
2. **Conditional writes.** `reserve_stock()` and `try_transition()` put the precondition in the `WHERE`
   clause.

### `app/adapters/driven/persistence/unit_of_work.py`

One session, shared by every repository. `commit()`, `rollback()` and `close()` are the only transaction
operations the application can call. Closing an uncommitted session rolls back.

### `app/adapters/driving/http/schemas/customer.py`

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
        phone=customer.phone,
        created_at=customer.created_at,
        updated_at=customer.updated_at,
    )
```

`model_fields_set` is used here, and only here, to build commands with `UNSET` for absent fields.

### `tests/core/test_ports.py`

The claim "every use case satisfies its driving port" as an executable test:

```python
assert isinstance(CheckoutOrderUseCase(...), CheckoutPort)
assert isinstance(InMemoryUnitOfWork(), UnitOfWork)
```

It also walks all 18 `Application` factory methods and asserts the returned object satisfies the expected
port.

### `tests/contracts/test_unit_of_work_contract.py`

One expectation set, two implementations. The same seven behaviors run against
`SqlAlchemyUnitOfWork` and `InMemoryUnitOfWork`. If the fake drifts, this suite fails. That is how fake
drift stops hiding integration bugs.

### `tests/test_architecture.py`

The rule is documented and enforced:

```python
FORBIDDEN_IMPORTS = {
    "core": (*FRAMEWORK_MODULES, "app.adapters", "app.composition", "app.config", "app.main"),
    "core/application": (... plus "app.core.ports.driving"),
    "adapters/driving": ("app.adapters.driven",),
    "adapters/driven": ("app.adapters.driving",),
}
```

If `app/core/` imports FastAPI or SQLAlchemy, or a driving adapter imports a driven adapter, the suite
fails with the exact file and module.

### Where to look first

1. `app/core/ports/driving.py` — the core's public surface.
2. `app/core/ports/driven.py` — dependency inversion.
3. `app/composition.py` — how ports meet adapters.
4. `app/adapters/driving/cli/main.py` — a second transport.
5. `app/adapters/driven/persistence/repositories.py` — the SQL adapter.
6. `tests/contracts/` — substitutability as a test.

---

## 12. Database Design

The schema is deliberately identical to Phase 1 and Phase 2. The architecture changed; the data model did
not.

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
| `customers` | `email` unique and indexed; normalized by the `Email` value object |
| `products` | `price_cents > 0`; `stock_quantity >= 0` |
| `carts` | `customer_id` unique, one cart per customer |
| `cart_items` | `(cart_id, product_id)` unique; `quantity > 0` |
| `orders` | `total_cents >= 0`; index on `(customer_id, created_at)` |
| `order_items` | `unit_price_cents > 0`; `quantity > 0`; `line_total_cents > 0` |
| `payments` | `amount_cents > 0`; one payment per order |
| `notifications` | indexed by customer; `order_id` nullable with `ON DELETE SET NULL` |

### Why prices are integers

SQLite has no exact `DECIMAL` storage class. Floating point makes `0.1 + 0.2 != 0.3`. Integer cents are
exact everywhere: in the database, inside `Money`, and in arithmetic.

### Why order lines are frozen copies

`order_items.product_name`, `unit_price_cents` and `line_total_cents` are copied during checkout. The
domain `OrderItem` is a frozen snapshot. A later price change must not rewrite history.

### Why the cart total is not stored

`Cart.total` sums `CartItem.line_total`, and each line uses the product's current price. A stored total
would be stale the moment a price changed. This is a deliberate trade-off: reads do more work, but the
cart is always correct.

### Why one cart per customer

The customer aggregate owns exactly one cart. `CreateCustomerUseCase` creates it in the same transaction,
so `GET /cart` never has to invent state.

### Status values

- `OrderStatus`: `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED`.
- `PaymentStatus`: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.
- `NotificationType`: `ORDER_CREATED`, `ORDER_CANCELLED`.
- `NotificationStatus`: `SENT`, `FAILED`.

SQLAlchemy enums are stored as strings (`native_enum=False`, length 32), which keeps SQLite portable and
avoids PostgreSQL-specific enum types.

### No migrations

`Base.metadata.create_all()` is used. That is acceptable for a lab that starts from an empty database and
has no deployment strategy. Adding a column requires deleting the SQLite file.

A production system would use Alembic, and the infrastructure adapter is the right place for it.

---

## 13. API Endpoints and Example Requests

The HTTP contract is **exactly the same as Phase 1 and Phase 2**: 14 paths and 19 operations.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/customers` | Create a customer and its cart |
| `GET` | `/api/v1/customers/{customer_id}` | Read a customer |
| `PATCH` | `/api/v1/customers/{customer_id}` | Partially update a customer |
| `POST` | `/api/v1/products` | Create a product |
| `GET` | `/api/v1/products` | List, paginate, search, filter |
| `GET` | `/api/v1/products/{product_id}` | Read a product |
| `PATCH` | `/api/v1/products/{product_id}` | Partially update a product |
| `PATCH` | `/api/v1/products/{product_id}/stock` | Set stock |
| `GET` | `/api/v1/customers/{customer_id}/cart` | Read the cart |
| `POST` | `/api/v1/customers/{customer_id}/cart/items` | Add or merge a product |
| `PATCH` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Change quantity |
| `DELETE` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Remove a product |
| `POST` | `/api/v1/customers/{customer_id}/orders` | Checkout |
| `GET` | `/api/v1/customers/{customer_id}/orders` | Order history |
| `GET` | `/api/v1/orders/{order_id}` | Read an order |
| `POST` | `/api/v1/orders/{order_id}/cancel` | Cancel and refund |
| `PATCH` | `/api/v1/orders/{order_id}/status` | Advance fulfilment |
| `GET` | `/api/v1/customers/{customer_id}/notifications` | List simulated e-mails |
| `GET` | `/health` | Service and database health |

### Example flow (bash / curl)

```bash
BASE=http://127.0.0.1:8000

# 1. Customer (its cart is created automatically)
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

# 6. Declined card (with a filled cart) -> HTTP 402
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

### The same flow through the CLI

```bash
# from 03-hexagonal-architecture, with the virtualenv active
python -m app.adapters.driving.cli.main health
python -m app.adapters.driving.cli.main create-customer --name "Ada Lovelace" --email ada@example.com
python -m app.adapters.driving.cli.main create-product --name "Mechanical Keyboard" --price 129.90 --stock 10
python -m app.adapters.driving.cli.main add-item --customer 1 --product 1 --quantity 2
python -m app.adapters.driving.cli.main cart --customer 1
python -m app.adapters.driving.cli.main checkout --customer 1 --card 4242424242424242 --holder "Ada Lovelace"
python -m app.adapters.driving.cli.main show-order --order 1
python -m app.adapters.driving.cli.main ship-order --order 1
python -m app.adapters.driving.cli.main cancel-order --order 1
python -m app.adapters.driving.cli.main list-orders --customer 1
```

Both adapters use the same `DATABASE_URL` and produce the same state.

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

Money is serialized as a decimal string with two places, never as a JSON float.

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

(The abbreviated item above shows only the envelope; real responses always include order lines and the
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

The failed order remains readable through `GET /orders/{id}` with status `PAYMENT_FAILED`, and the cart
still contains its items.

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
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the hexagonal architecture lab.",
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
Clients can branch on `error.code` and inspect `error.details.reason`.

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

### Why inner layers do not raise `HTTPException`

The domain and application layers are framework-independent. A CLI, a worker or a test can reuse them.
Only the HTTP adapter knows that `NotFoundError` means `404`. The CLI maps the same errors to a JSON error
object and exit code `1`:

```json
{
  "error": {
    "code": "payment_declined",
    "message": "Payment was declined",
    "details": {
      "order_id": 1,
      "reason": "card_declined"
    }
  }
}
```

### Validation failures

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

A domain `ValidationError` uses the same status code and code, so a value-object rejection is
indistinguishable from a request-shape rejection at the transport level. That is deliberate: both are
client errors.

### Database constraint races

Use cases check duplicates in advance, but two concurrent requests can still reach a unique constraint.
The `IntegrityError` handler logs the SQL and returns a generic `409`. It never leaks table or column
names.

### Deliberately not handled

- no retry policy for gateway failures,
- no idempotency key for checkout or cancellation,
- no dead-letter queue, because there is no broker,
- no distinction between a declined card and a provider outage; both are failures in this simulation.

These are documented limitations, not hidden behavior. Later phases address them.

---

## 16. Testing Strategy

### Test layout

```mermaid
flowchart TB
    A["7 architecture tests<br/>import and cross-adapter rules"]
    B["34 API tests<br/>FastAPI + in-memory SQLite"]
    C["3 CLI tests<br/>same core, no HTTP"]
    D["16 contract tests<br/>2 UoW implementations × 8 behaviors"]
    E["20 port tests<br/>18 use cases + driven ports"]
    F["8 infrastructure tests<br/>SQLAlchemy + in-memory SQLite"]
    G["38 application tests<br/>use cases + in-memory fakes"]
    H["35 domain tests<br/>pure entities and value objects"]

    H --> G --> F --> B --> A
    E --> A
    D --> F
    C --> B
```

| Suite | Count | What it proves | Dependencies |
|---|---:|---|---|
| `tests/domain` | 35 | Value objects, cart rules, order state machine, stock invariants | none |
| `tests/application` | 38 | Use-case orchestration, transactions, oversell prevention, notifications | in-memory fakes only |
| `tests/infrastructure` | 8 | Mapping, eager loading, cart-line sync, atomic stock, rollback | in-memory SQLite |
| `tests/api` | 34 | HTTP contract, status codes, error envelope, OpenAPI parity | FastAPI + in-memory SQLite |
| `tests/core` | 20 | Every use case satisfies its driving port; every UoW satisfies the driven port | fakes + `Application` |
| `tests/contracts` | 16 | One behavioral contract for SQLAlchemy and in-memory UoW | both implementations |
| `tests/cli` | 3 | The CLI runs the same checkout, decline and cancel flows as HTTP | in-memory SQLite |
| `tests/test_architecture.py` | 7 | Core isolation, port direction, adapter isolation | source files only |
| **Total** | **161** | | |

### Test database

Every API, CLI, infrastructure or contract test gets a fresh in-memory SQLite engine:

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

`StaticPool` keeps a single connection alive so the in-memory database is visible to every session. Tests
never touch `ecommerce.db`.

### Fakes instead of a database for use cases

`tests/fakes.py` implements every driven port in memory:

- `InMemoryUnitOfWork` owns all repositories.
- `commit()` stores a snapshot; `rollback()` restores the last committed snapshot.
- `InMemoryCartRepository` rehydrates each line from the product repository, like a JOIN.
- `InMemoryOrderRepository` rehydrates the payment from the payment repository, like a separate table.
- `FakePaymentGateway` reproduces the `0002` decline rule and records charges/refunds.
- `RecordingNotificationSender` composes messages without I/O.
- `FakeClock` advances one second per call, making timestamps deterministic.

This is the central testability claim. Phase 1's service tests needed SQLite. Phase 3's use-case tests run
in milliseconds without a database, FastAPI or a network.

### Port conformance: shape

`tests/core/test_ports.py` asserts structural substitutability:

- all 18 use cases satisfy their driving `Protocol`;
- `InMemoryUnitOfWork` satisfies the `UnitOfWork` `Protocol`;
- every `Application` factory method returns the advertised port.

`isinstance` against a `runtime_checkable` Protocol catches renamed or missing methods. It cannot catch
wrong behavior, which is why the next suite exists.

### Adapter contract: behavior

`tests/contracts/test_unit_of_work_contract.py` runs one set of expectations against two implementations:

1. customer and cart round trip,
2. atomic reservation and release,
3. inactive products cannot be reserved,
4. pagination and search,
5. order and payment round trip,
6. compare-and-set transitions,
7. rollback discards uncommitted rows,
8. both satisfy the same `UnitOfWork` port.

If the fake drifts from SQL, this suite fails. That is the answer to "how do you know the fake is honest?"

### CLI tests

`tests/cli/test_cli.py` drives the real CLI adapter against an `Application` wired to in-memory SQLite.
It checks the health probe, the full create → cart → checkout → cancel → history flow, and the declined
payment path. The CLI uses the same commands and ports as HTTP, so a divergence is a real bug.

### Domain tests are real unit tests

No fixtures, no database, no framework. For example:

```python
def test_cart_total_uses_current_product_price() -> None:
    cart = _cart()
    product = make_product(price="10.00")
    cart.add_product(product, 2, NOW)

    product.price = Money.from_amount(Decimal("11.00"))

    assert cart.total.amount == Decimal("22.00")
```

### Architecture guard

The rule is not documented and hoped for; it is executed:

```python
FORBIDDEN_IMPORTS = {
    "core": (*FRAMEWORK_MODULES, "app.adapters", "app.composition", "app.config", "app.main"),
    "core/application": CORE_FORBIDDEN + ("app.core.ports.driving",),
    "adapters/driving": ("app.adapters.driven",),
    "adapters/driven": ("app.adapters.driving",),
}
```

The test walks every `.py` file, parses imports with `ast`, and fails with `<file> imports <module>` if a
boundary is crossed. This is the difference between an architecture diagram and an architecture.

### OpenAPI contract test

`tests/api/test_openapi_contract.py` locks the API at exactly 14 paths and 19 operations. If a route is
renamed, added or dropped, the test fails. That is what makes the Phase 1 / Phase 2 / Phase 3 comparison
trustworthy: all three expose the same contract.

### What the tests prove

- Money arithmetic is exact and rejects fractional cents.
- The cart merges duplicates, respects stock and uses current prices.
- Order lines are immutable frozen snapshots.
- Checkout reserves stock, charges, confirms, clears the cart and records a notification.
- A declined payment releases stock, keeps the cart, records `PAYMENT_FAILED` and returns `402`.
- Two customers cannot oversell the last unit.
- Cancellation restores stock, refunds exactly once and records a notification.
- Invalid transitions return `409`.
- The unified error envelope is stable.
- The CLI and HTTP adapters produce the same business results.
- Every use case satisfies its driving port, and both UoWs satisfy the same driven contract.
- Outer layers never leak into the core.

### Running the tests

```bash
pytest
# or
python -m pytest -q
```

Expected result:

```text
161 passed
```

### A note about the deprecation warning

Starlette's `TestClient` currently emits a warning about `httpx` versus `httpx2`. It is harmless and
unrelated to the architecture. Pinning a newer `httpx` or switching the test client would remove it.

---

## 17. How to Run Locally

### Requirements

- Python 3.12 or newer
- `pip`
- No Docker, no external database, no broker

### Windows (PowerShell)

```powershell
cd 03-hexagonal-architecture
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# tests
python -m pytest -q

# HTTP adapter
python -m uvicorn app.main:app --reload

# CLI adapter, in a second terminal
python -m app.adapters.driving.cli.main health
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
cd 03-hexagonal-architecture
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

The first start creates `ecommerce.db` and all tables.

### Reset the database

Stop the server and delete the SQLite file:

```powershell
Remove-Item ecommerce.db
```

```bash
rm ecommerce.db
```

The next start recreates an empty schema.

### Configuration

Copy `.env.example` to `.env` if you want to override the defaults:

```text
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO
```

`Settings` loads from environment variables or `.env`, and `get_settings()` caches one instance per
process.

### Try the second adapter

With the same `.env`, the CLI talks to the same database as the HTTP API:

```bash
python -m app.adapters.driving.cli.main create-customer --name "Grace Hopper" --email grace@example.com
python -m app.adapters.driving.cli.main create-product --name "USB Cable" --price 7.50 --stock 20
python -m app.adapters.driving.cli.main add-item --customer 2 --product 2 --quantity 3
python -m app.adapters.driving.cli.main checkout --customer 2 --card 4242424242424242 --holder "Grace Hopper"
```

Then read the same order through `GET /api/v1/orders/{id}`. One core, two transports, one database.

---

## 18. Common Mistakes

### 1. Putting business logic in a router

```python
# wrong: the HTTP layer now knows stock and payment rules
@router.post("/customers/{customer_id}/orders")
def checkout(customer_id: int, payload: OrderCreate, db: Session = Depends(get_db)):
    cart = db.scalar(select(CartModel).where(...))
    if not cart.items:
        raise HTTPException(409)
    ...
```

A router validates, builds a command, calls one port and maps the result.

### 2. Importing a use-case class in a driving adapter

If a router or the CLI imports `CheckoutOrderUseCase`, the driving port is decorative. Ask
`Application` for the port instead.

### 3. Letting a driving adapter import a driven adapter

An HTTP router that imports `SqlAlchemyUnitOfWork` can build its own transaction and bypass the core. The
architecture test forbids it; do not weaken the test to make a shortcut compile.

### 4. Exposing engine or session factory from the composition root

If adapters can obtain an `Engine`, they can write SQL. Expose ports, not infrastructure. Tests can pass an
engine to `build_application()` without production code handing one out.

### 5. Making ports inherit from adapters

Ports are owned by the core. An adapter may implement a port; it must never define or own one.

### 6. Letting the core import the composition root

`app/core/**` must not import `app.composition`. The core defines contracts; the edge decides which
implementations exist.

### 7. Making `Application` a service locator

A generic `get(name)` method hides dependencies. Explicit factory methods (`checkout`, `cancel_order`, …)
keep the surface readable and greppable.

### 8. Building a different use case in each adapter

If HTTP calls `CheckoutOrderUseCase` and the CLI builds its own variant, they will drift. Both must go
through the same port factory.

### 9. Forgetting to close the UnitOfWork

An unclosed session holds a connection and may hold locks. Both adapters close it in a `finally` block.

### 10. Putting SQL in a use case

```python
# wrong: application now depends on SQLAlchemy
self.uow.session.execute(update(ProductModel)...)
```

The use case calls `products.reserve_stock(...)`. SQL belongs to the adapter.

### 11. Committing inside a repository

A repository that commits breaks the unit of work. One business operation can then produce several
transactions, and a later failure cannot undo earlier writes.

### 12. Treating the cart as a stock reservation

Adding to a cart must not decrement stock. Abandoned carts would lock inventory forever. Stock is reserved
atomically during checkout.

### 13. Check-then-update stock

```python
if product.stock_quantity >= quantity:      # two requests can both pass
    product.stock_quantity -= quantity
```

Use the conditional `UPDATE ... WHERE stock_quantity >= quantity` and let the database arbitrate.

### 14. Using floats for money

`0.1 + 0.2 != 0.3`. `Money` stores integer cents and rejects fractional cents at construction.

### 15. Forgetting to freeze prices

If `order_items` references the current product price, historical orders change when the catalog changes.
Freeze the name and price during checkout.

### 16. Cancelling through the status endpoint

`PATCH /orders/{id}/status` advances `CONFIRMED → SHIPPED → DELIVERED`. Cancellation has inventory and
refund side effects, so it is a separate use case and a separate endpoint.

### 17. Publishing a notification inside the transaction

This phase keeps a simulated notification record inside the order transaction to stay observable. A real
network call there is dangerous: it can succeed while the transaction rolls back, or fail after the
database commits. Phase 8 uses an outbox.

### 18. Mapping HTTP DTOs with `from_attributes` on domain objects

The API then accidentally follows the domain's internal shape. Use explicit `from_entity()` methods so the
contract is a conscious decision.

### 19. Trusting `isinstance` as a full contract

`runtime_checkable` checks attribute presence, not behavior. Keep the adapter contract suite; otherwise a
fake with the right method names and the wrong semantics passes.

### 20. Letting the fake drift from the adapter

A fake that returns different data hides integration bugs. The contract suite runs the same assertions
against both, and the API tests run the real SQLAlchemy adapter.

---

## 19. Advantages

- **Explicit boundary on both sides.** Driving and driven ports are named files. A reviewer can see what
  the core offers and what it requires without reading every adapter.
- **Adapters are genuinely replaceable.** The HTTP and CLI adapters share no code, and the contract suite
  runs against two UoW implementations.
- **Framework independence is enforced.** The core imports no FastAPI, SQLAlchemy or Pydantic, and an AST
  test fails on violations.
- **Fast, focused tests.** 38 use-case tests run without a database. Port and contract tests add
  substitutability evidence cheaply.
- **Symmetry clarifies design.** "Driving vs driven" is a better mental model than "presentation vs
  infrastructure" because it shows which direction the call goes.
- **Stable API contract.** HTTP DTOs are explicitly mapped, so database changes do not silently change
  the public API.
- **Clear transaction boundary.** The use case commits once through `UnitOfWork`.
- **Rules live in one place.** The order state machine and stock limits are in entities and can be reused
  from any adapter.
- **The CLI is a regression test for the architecture.** If the core ever depends on FastAPI, the CLI
  cannot be built; the fact that it exists is evidence.
- **Better onboarding.** A new developer can read `core/`, then one adapter, then the composition root.

---

## 20. Disadvantages

- **More indirection than Phase 2.** A checkout now touches a command, a driving port, a use case, driven
  ports, repositories, a mapper and a DTO. Phase 3 has about 3,650 non-blank application lines versus
  Phase 2's 3,233 (+13%).
- **More tests and more concepts.** Ports, conformance, contracts, two adapters. Test code grew from
  about 2,033 to 2,471 non-blank lines (+22%).
- **Duplicated adapter plumbing.** Both HTTP and CLI must build commands, open a UoW and serialize
  results. Sharing that would couple the adapters, so some duplication is intentional.
- **Port explosion.** One port per operation is precise but verbose. A fat interface is shorter and
  worse at isolating change.
- **Manual mapping cost.** Row ↔ entity and entity ↔ DTO mapping is hand-written and easy to forget when
  a field is added.
- **Runtime-checkable Protocols are shallow.** `isinstance` does not verify signatures or behavior; it
  must be paired with contract tests and static typing.
- **No free consistency between adapters.** A bug can exist in HTTP and not in the CLI, or in the fake and
  not in SQL. The contract and API suites reduce this, but they do not eliminate it.
- **Still a single deployable.** This is not a distributed architecture, and adapters do not scale
  independently until a later phase.
- **Architecture tax for simple CRUD.** If the system is mostly forms over tables, the ports and adapters
  are ceremony.

---

## 21. When Should We Use This Architecture?

Use Hexagonal Architecture when:

- the same business rules must be reachable from more than one transport (HTTP, CLI, worker, queue
  consumer);
- storage or external providers are expected to change (database, payment provider, e-mail provider);
- the team wants adapter substitutability to be a tested property, not a promise;
- tests for business operations must run without a database or a web server;
- a large codebase needs a clear vocabulary for "who calls whom": driving vs driven;
- multiple teams contribute adapters and need a stable core contract;
- the cost of a checkout, inventory or payment bug justifies explicit boundaries.

A good signal: you have written "this service is hard to test because it needs the web framework" or "the
CLI reimplements the API". Hexagonal addresses both directly.

---

## 22. When Should We NOT Use This Architecture?

Avoid it when:

- the application is a thin CRUD admin over a few tables;
- there is exactly one transport and no realistic plan to add another;
- the domain has almost no behavior beyond validation;
- the team is small, the deadline is short, and a layered monolith is easier to review;
- the extra mapping and indirection would slow change more than it prevents bugs;
- the organization cannot sustain the discipline, so the core quietly imports SQLAlchemy (the guard test
  helps, but culture matters);
- you need a quick prototype to discover the domain. Start simple, then extract boundaries when behavior
  settles.

Hexagonal Architecture is a cost paid up front for changeability. If the system will not change, the cost
is not recovered.

---

## 23. Comparison with Previous Implementations

### Phase 2 — Clean vs Phase 3 — Hexagonal

| Dimension | Phase 2 Clean | Phase 3 Hexagonal |
|---|---|---|
| Organizing principle | Concentric layers by distance from the domain | Core with driving and driven adapters around it |
| Driver side | Routers import concrete use-case classes | Routers depend on driving-port Protocols |
| Core surface | Implicit; find the use case and import it | Explicit `core/ports/driving.py` |
| Driven side | `Protocol` ports in `application/ports.py` | `Protocol` ports in `core/ports/driven.py` |
| Composition output | `Container` with engine and session factory | `Application` exposing ports and an initialize hook |
| Adapters | `presentation` and `infrastructure` | `adapters/driving` and `adapters/driven` |
| Number of transports | One (HTTP) | Two (HTTP, CLI) |
| Adapter isolation | Not checked | Driving cannot import driven, and the reverse |
| Substitutability evidence | Use-case fakes | Port tests + shared adapter contract suite |
| Test strategy | Domain pure; use cases with fakes; API with SQLite | Same, plus ports, contracts and CLI |
| Test count | 118 | 161 |
| Application code | ~3,233 lines | ~3,650 lines |
| Test code | ~2,033 lines | ~2,471 lines |
| Framework coupling | Domain/application clean | Domain/application/ports clean, enforced |
| Time to first feature | Lower | Higher |
| Cost of change | Lower for domain and infrastructure changes | Lower again for adapters and transport changes |
| Best fit | Long-lived products with real business rules | Systems with multiple transports or swappable providers |

### What actually improved

1. **The core has a named public API.** A new adapter can be written from `core/ports/driving.py` and
   `core/application/commands.py` without reading a single use case.
2. **Substitutability is tested.** 20 port tests and 16 contract tests turn the central claim into
   executable evidence.
3. **The second adapter exposed real coupling.** Writing the CLI without FastAPI was easy precisely
   because Phase 2 had already separated the core; the remaining work was wiring.
4. **Cross-adapter imports are blocked.** Driving and driven adapters cannot reach each other, so a
   shortcut cannot quietly become the architecture.
5. **Composition no longer leaks infrastructure.** `Application` exposes no engine or session factory.
6. **The vocabulary is clearer.** "Driving" and "driven" describe direction; "presentation" and
   "infrastructure" only describe a layer.

### What got harder

1. **More code.** About 13% more application code and 22% more test code than Phase 2.
2. **More concepts.** Two kinds of ports, structural typing, a façade, adapter symmetry, contract tests.
3. **More wiring.** Every new operation needs a driving port, a factory method and a dependency function.
4. **Debugging indirection.** A stack trace crosses more small files before it reaches SQL.
5. **Duplication between adapters.** HTTP and CLI both translate inputs and outputs; sharing would violate
   adapter isolation.

### Honest conclusion

Phase 2 was not "wrong". It had a clean core and inward dependencies. Phase 3 buys something specific:
an explicit, tested boundary on both sides, plus a second adapter that proves the core is not secretly a
web framework.

The cost is real: more code, more interfaces, more tests. The benefit is real too: when a new transport or
a new storage adapter arrives, the change is local and the contract is already written down.

The most useful outcome of comparing the two implementations is not choosing a winner. It is seeing
exactly which lines in Phase 2 still named an implementation, and what it cost to remove that naming.

---

## 24. Advanced Learning Exercises

1. **Break the dependency rule.** Add `import sqlalchemy` to a domain entity and watch
   `tests/test_architecture.py` fail. Revert it and confirm the suite is green again.
2. **Break adapter isolation.** Import `SqlAlchemyUnitOfWork` in an HTTP router and observe the guard
   failure. Then implement the same behavior through the UoW port instead.
3. **Add a third driving adapter.** Write a tiny one-shot worker that calls `CancelOrderPort` for an order
   id from an environment variable. Which files did you touch? Which did you not?
4. **Replace the gateway.** Implement a `PaymentGateway` that always approves and bind it in
   `build_application()`. Prove that no core file changed.
5. **Replace storage.** Add a PostgreSQL URL and run the infrastructure and contract suites against it.
   What changes in the adapters? What does not change in the core?
6. **Add a use case.** Implement `ListCustomers` with a new command, port, use case, factory method and
   dependency. List every layer you had to edit.
7. **Remove `selectinload`.** Delete the eager loading in `SqlAlchemyCartRepository.get_by_customer()` and
   observe N+1 queries. Add a query counter to a test.
8. **Make the fake dishonest.** Introduce a deliberate bug in `InMemoryProductRepository.reserve_stock()`
   and see which tests still pass. Explain why the contract suite is the safety net.
9. **Add an idempotency key.** Let checkout accept a client-supplied key and return the same order on a
   retry instead of charging twice. Where does the key belong: domain, application or adapter?
10. **Move notifications outside the transaction.** Record a `PENDING` notification and add a simulated
    dispatcher after commit. What new failure modes appear?
11. **Replace `Protocol` with ABC.** Compare readability and test wiring. Which do you prefer, and why?
12. **Measure the cost.** Use `pytest --durations` and compare the Phase 1, Phase 2 and Phase 3 suites. How
    much faster are the use-case tests?
13. **Add a business rule.** For example, reject checkout if the customer has an unpaid `PAYMENT_FAILED`
    order. Where does the rule live, and how do you test it without HTTP or a database?
14. **Change the API contract.** Rename a domain field and verify the JSON response does not change unless
    you edit the DTO. Then change the DTO and confirm the domain is unaffected.

---

## Start Here

→ [Phase 2 — Clean Architecture](../02-clean-architecture/README.md) ·
[Türkçe](README.tr.md)

→ [Phase 4 — Modular Monolith](../04-modular-monolith/README.md) ·
[Türkçe](../04-modular-monolith/README.tr.md)
