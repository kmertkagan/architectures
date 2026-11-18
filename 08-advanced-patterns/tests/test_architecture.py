"""Architecture guards for the advanced-patterns monolith.

A modular monolith is only modular while the boundaries are real. Phase 5
introduced the module/event boundary; Phase 8 adds four infrastructure seams.
These tests parse the source with ``ast`` and inspect SQLAlchemy metadata so a
broken boundary fails the build instead of quietly becoming a big ball of mud.

The rules enforced here:

* a module may import another module only through ``contract``;
* contracts never import other modules' contracts;
* the shared kernel knows nothing about modules, outer layers or messaging;
* domain, rules, contracts and the payment port stay framework-free;
* module services never commit;
* modules may import ``app.messaging.events`` (the vocabulary) and nothing else
  from the messaging package;
* only the RabbitMQ adapter imports ``pika`` and only the cache adapter imports
  ``redis``;
* Redis is a cache concern, never a domain, messaging or API concern;
* the outbox repository is called by the transaction boundary, not by modules;
* the saga owns its durable steps; ordering only delegates checkout to it;
* every business table is prefixed with its owning module, and infrastructure
  tables use their own explicit prefixes;
* no foreign key crosses a module boundary.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[1] / "app"
MODULES_ROOT = APP_ROOT / "modules"
MESSAGING_ROOT = APP_ROOT / "messaging"
MODULES = ("customers", "catalog", "ordering", "notifications")
FRAMEWORK_MODULES = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "pydantic",
    "pydantic_settings",
)
OUTER_LAYER_MODULES = (
    "app.api",
    "app.adapters",
    "app.composition",
    "app.config",
    "app.main",
    "app.schema",
    "app.worker",
)
BROKER_ADAPTER_MODULES = (
    "app.messaging.broker",
    "app.messaging.memory",
    "app.messaging.rabbitmq",
    "pika",
)
CACHE_ROOT = APP_ROOT / "cache"
IDEMPOTENCY_ROOT = APP_ROOT / "idempotency"
OUTBOX_ROOT = APP_ROOT / "outbox"
SAGA_ROOT = APP_ROOT / "saga"
INFRASTRUCTURE_FILE = APP_ROOT / "infrastructure.py"


def _python_files(root: Path) -> list[Path]:
    return sorted(root.rglob("*.py"))


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found.add(node.module)
    return found


def _module_imports(path: Path) -> set[tuple[str, str]]:
    """Return ``(owning module, imported module path)`` for module imports.

    The symbol names are deliberately dropped: the boundary rule is about the
    module path a file reaches into, not about which class it imports.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    pairs: set[tuple[str, str]] = set()
    prefix = "app.modules."
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith(prefix):
                owner = node.module[len(prefix) :].split(".", 1)[0]
                pairs.add((owner, node.module))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith(prefix):
                    owner = alias.name[len(prefix) :].split(".", 1)[0]
                    pairs.add((owner, alias.name))
    return pairs


def _owning_module(path: Path) -> str:
    relative = path.relative_to(MODULES_ROOT)
    return relative.parts[0]


def _assert_no_forbidden_imports(path: Path, forbidden: tuple[str, ...]) -> None:
    for imported in _imports(path):
        assert not imported.startswith(forbidden), (
            f"{path.relative_to(APP_ROOT)} imports forbidden {imported!r}"
        )


# ---------------------------------------------------------------------------
# Module boundaries
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("module", MODULES)
def test_module_cross_imports_only_the_contract(module: str) -> None:
    for path in _python_files(MODULES_ROOT / module):
        for owner, imported in _module_imports(path):
            if owner == module:
                continue
            assert imported == f"app.modules.{owner}.contract", (
                f"{path.relative_to(APP_ROOT)} reaches into module {owner!r} "
                f"through {imported!r}; only its contract is public"
            )


@pytest.mark.parametrize("module", MODULES)
def test_contracts_do_not_depend_on_other_module_contracts(module: str) -> None:
    contract = MODULES_ROOT / module / "contract.py"
    for owner, imported in _module_imports(contract):
        assert owner == module, (
            f"{contract.relative_to(APP_ROOT)} imports {imported!r}; a contract "
            "must be self-contained so modules can evolve independently"
        )


def test_module_dependency_graph_is_acyclic() -> None:
    edges: dict[str, set[str]] = {module: set() for module in MODULES}
    for module in MODULES:
        for path in _python_files(MODULES_ROOT / module):
            for owner, _ in _module_imports(path):
                if owner != module:
                    edges[module].add(owner)

    def visit(node: str, stack: tuple[str, ...]) -> None:
        if node in stack:
            raise AssertionError(
                "Module import cycle detected: " + " -> ".join((*stack, node))
            )
        for dependency in edges[node]:
            visit(dependency, (*stack, node))

    for module in MODULES:
        visit(module, ())


def test_api_edge_imports_only_module_contracts() -> None:
    for path in _python_files(APP_ROOT / "api"):
        for owner, imported in _module_imports(path):
            assert imported == f"app.modules.{owner}.contract", (
                f"{path.relative_to(APP_ROOT)} imports {imported!r}; the HTTP "
                "edge may only use a module's public contract"
            )


@pytest.mark.parametrize("module", MODULES)
def test_modules_do_not_import_broker_adapters_or_outer_layers(
    module: str,
) -> None:
    forbidden = OUTER_LAYER_MODULES + BROKER_ADAPTER_MODULES
    for path in _python_files(MODULES_ROOT / module):
        _assert_no_forbidden_imports(path, forbidden)


@pytest.mark.parametrize("module", MODULES)
def test_modules_may_only_import_the_event_vocabulary(module: str) -> None:
    for path in _python_files(MODULES_ROOT / module):
        for imported in _imports(path):
            if imported.startswith("app.messaging"):
                assert imported == "app.messaging.events", (
                    f"{path.relative_to(APP_ROOT)} imports {imported!r}; "
                    "modules may share event DTOs but never a broker adapter"
                )


def test_ordering_does_not_depend_on_notifications(scope) -> None:
    assert not hasattr(scope.ordering, "notifications"), (
        "Ordering must publish an event, not call the notifications module "
        "synchronously"
    )


def test_shared_kernel_does_not_know_about_modules_or_outer_layers() -> None:
    forbidden = (
        "app.modules",
        "app.api",
        "app.adapters",
        "app.composition",
        "app.messaging",
        "app.schema",
        "app.main",
        "app.config",
    )
    for path in _python_files(APP_ROOT / "shared"):
        _assert_no_forbidden_imports(path, forbidden)


# ---------------------------------------------------------------------------
# Framework isolation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("module", MODULES)
def test_domain_contract_rules_and_ports_are_framework_free(module: str) -> None:
    candidates = [
        MODULES_ROOT / module / "domain.py",
        MODULES_ROOT / module / "contract.py",
        MODULES_ROOT / module / "rules.py",
        MODULES_ROOT / module / "payments.py",
    ]
    for path in candidates:
        if path.exists():
            _assert_no_forbidden_imports(path, FRAMEWORK_MODULES)


def test_shared_value_objects_and_errors_are_framework_free() -> None:
    for name in ("errors.py", "money.py", "pagination.py", "updates.py", "clock.py"):
        _assert_no_forbidden_imports(APP_ROOT / "shared" / name, FRAMEWORK_MODULES)


def test_event_vocabulary_and_broker_ports_are_framework_free() -> None:
    for name in ("events.py", "broker.py"):
        _assert_no_forbidden_imports(
            MESSAGING_ROOT / name, FRAMEWORK_MODULES
        )


def test_only_the_rabbitmq_adapter_imports_pika() -> None:
    for path in _python_files(APP_ROOT):
        imports = _imports(path)
        uses_pika = any(
            imported == "pika" or imported.startswith("pika.")
            for imported in imports
        )
        if uses_pika:
            assert path == MESSAGING_ROOT / "rabbitmq.py", (
                f"{path.relative_to(APP_ROOT)} imports pika; keep the RabbitMQ "
                "client inside the adapter so the memory backend stays portable"
            )


# ---------------------------------------------------------------------------
# Transaction ownership
# ---------------------------------------------------------------------------


def test_module_services_never_commit() -> None:
    for path in _python_files(MODULES_ROOT):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "commit"
            ):
                raise AssertionError(
                    f"{path.relative_to(APP_ROOT)} calls commit(); module "
                    "services must leave the transaction boundary to the edge "
                    "or to a consumer adapter"
                )


def test_every_module_shares_the_request_session(scope) -> None:
    session = scope.session
    assert scope.customers.repository.session is session
    assert scope.catalog.repository.session is session
    assert scope.notifications.repository.session is session
    assert scope.ordering.delegate.carts.session is session
    assert scope.ordering.delegate.orders.session is session
    assert scope.ordering.delegate.payments.session is session


# ---------------------------------------------------------------------------
# Data ownership
# ---------------------------------------------------------------------------


def test_every_table_is_prefixed_with_its_owner() -> None:
    from app.modules.catalog import models as catalog_models
    from app.modules.customers import models as customer_models
    from app.modules.notifications import models as notification_models
    from app.modules.ordering import models as ordering_models
    from app.shared.database import Base

    expected_prefixes = {
        catalog_models: "catalog_",
        customer_models: "customers_",
        notification_models: "notifications_",
        ordering_models: "ordering_",
    }
    for module_models, prefix in expected_prefixes.items():
        tables = {
            value
            for name, value in vars(module_models).items()
            if isinstance(value, type)
            and issubclass(value, Base)
            and value is not Base
            and hasattr(value, "__tablename__")
        }
        assert tables, f"{module_models.__name__} declares no tables"
        for model in tables:
            assert model.__tablename__.startswith(prefix), (
                f"{model.__name__}.__tablename__ = {model.__tablename__!r} "
                f"should start with {prefix!r}"
            )


def test_no_foreign_key_crosses_a_module_boundary() -> None:
    from app.schema import register_models
    from app.shared.database import Base

    register_models()

    prefixes = {module: f"{module}_" for module in MODULES}
    infrastructure_tables = {
        "idempotency_records",
        "processed_events",
        "outbox_messages",
        "saga_instances",
    }

    def owner_of(table_name: str) -> str:
        # Infrastructure rows are intentionally unlinked; they are replayed,
        # retried and pruned independently of any business module.
        if table_name in infrastructure_tables:
            return "infrastructure"
        for module, prefix in prefixes.items():
            if table_name.startswith(prefix):
                return module
        raise AssertionError(f"Table {table_name!r} has no module prefix")

    for table in Base.metadata.tables.values():
        if table.name in infrastructure_tables:
            continue
        owner = owner_of(table.name)
        for foreign_key in table.foreign_keys:
            target = foreign_key.column.table.name
            assert owner_of(target) == owner, (
                f"Foreign key {table.name}.{foreign_key.parent.name} -> "
                f"{target} crosses from {owner} to {owner_of(target)}"
            )


def test_cross_module_reference_columns_are_plain_integers() -> None:
    from app.schema import register_models
    from app.shared.database import Base

    register_models()
    cross_module_columns = {
        "ordering_carts": {"customer_id"},
        "ordering_cart_items": {"product_id"},
        "ordering_orders": {"customer_id"},
        "ordering_order_items": {"product_id"},
        "notifications_entries": {"customer_id", "order_id"},
    }
    for table_name, column_names in cross_module_columns.items():
        table = Base.metadata.tables[table_name]
        for column_name in column_names:
            column = table.c[column_name]
            assert not column.foreign_keys, (
                f"{table_name}.{column_name} must be a plain ID, not a "
                "foreign key to another module's table"
            )


def test_cart_and_order_lines_are_the_only_child_tables() -> None:
    from app.schema import register_models
    from app.shared.database import Base

    register_models()
    child_tables = {
        table.name
        for table in Base.metadata.tables.values()
        if any(True for _ in table.foreign_keys)
    }
    assert child_tables == {
        "ordering_cart_items",
        "ordering_order_items",
        "ordering_payments",
    }


# ---------------------------------------------------------------------------
# Phase 8 infrastructure boundaries
# ---------------------------------------------------------------------------


def test_only_the_redis_adapter_imports_redis() -> None:
    redis_adapter = CACHE_ROOT / "redis_cache.py"
    for path in _python_files(APP_ROOT):
        uses_redis = any(
            imported == "redis" or imported.startswith("redis.")
            for imported in _imports(path)
        )
        if uses_redis:
            assert path == redis_adapter, (
                f"{path.relative_to(APP_ROOT)} imports redis; keep the client "
                "inside the cache adapter so memory mode stays portable"
            )


def test_modules_do_not_import_advanced_infrastructure() -> None:
    forbidden = (
        "app.cache",
        "app.idempotency",
        "app.infrastructure",
        "app.outbox",
        "app.saga",
    )
    for path in _python_files(MODULES_ROOT):
        _assert_no_forbidden_imports(path, forbidden)


def test_api_and_adapters_do_not_import_redis_or_advanced_storage() -> None:
    """Only the error translator may name a saga exception.

    ``SagaPaused`` must become an HTTP response somewhere; keeping that import
    in ``api/errors.py`` avoids leaking the workflow into routers or adapters.
    """

    forbidden = (
        "app.cache",
        "app.idempotency",
        "app.outbox",
        "redis",
    )
    for root in (APP_ROOT / "api", APP_ROOT / "adapters"):
        for path in _python_files(root):
            _assert_no_forbidden_imports(path, forbidden)
            text = path.read_text(encoding="utf-8")
            if "app.saga" in text:
                assert path.resolve() == (APP_ROOT / "api" / "errors.py").resolve(), (
                    f"{path.relative_to(APP_ROOT)} imports saga; only the error "
                    "translator may map SagaPaused to HTTP"
                )


def test_outbox_repository_is_used_by_the_transaction_boundary() -> None:
    composition = (APP_ROOT / "composition.py").read_text(encoding="utf-8")
    add_at = composition.find("self.outbox.add(")
    commit_at = composition.find("self.session.commit()")
    assert add_at != -1, "AppScope.commit must append events to the outbox"
    assert commit_at != -1, "AppScope.commit must still own the DB commit"
    assert add_at < commit_at, (
        "Outbox rows must be inserted before the business transaction commits; "
        "otherwise the event can disagree with the data"
    )


def test_outbox_is_not_written_by_business_modules() -> None:
    for path in _python_files(MODULES_ROOT):
        _assert_no_forbidden_imports(path, ("app.outbox",))


def test_saga_recovery_is_a_process_level_concern() -> None:
    """Only the CLI and composition root may run bulk recovery."""
    allowed = {
        (SAGA_ROOT / "orchestrator.py").resolve(),
        (APP_ROOT / "composition.py").resolve(),
        (APP_ROOT / "recover.py").resolve(),
    }
    for path in _python_files(APP_ROOT):
        text = path.read_text(encoding="utf-8")
        if "recover_all(" in text and path.resolve() not in allowed:
            raise AssertionError(
                f"{path.relative_to(APP_ROOT)} calls recover_all(); bulk recovery "
                "belongs to the CLI through the application wiring"
            )


def test_infrastructure_tables_have_explicit_prefixes() -> None:
    from app.idempotency import models as idempotency_models
    from app.messaging import models as messaging_models
    from app.outbox import models as outbox_models
    from app.saga import models as saga_models
    from app.shared.database import Base

    expected = {
        idempotency_models.IdempotencyRecordModel: "idempotency_records",
        messaging_models.ProcessedEventModel: "processed_events",
        outbox_models.OutboxMessageModel: "outbox_messages",
        saga_models.SagaInstanceModel: "saga_instances",
    }
    for model, table_name in expected.items():
        assert issubclass(model, Base)
        assert model.__tablename__ == table_name
        assert table_name in Base.metadata.tables


def test_infrastructure_tables_have_no_cross_module_foreign_keys() -> None:
    from app.schema import register_models
    from app.shared.database import Base

    register_models()
    infrastructure_tables = {
        "idempotency_records",
        "processed_events",
        "outbox_messages",
        "saga_instances",
    }
    for name in infrastructure_tables:
        assert not Base.metadata.tables[name].foreign_keys, (
            f"{name} must stay deliberately unlinked from business tables so "
            "it can be replayed, retried or pruned independently"
        )
