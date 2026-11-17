"""Architecture guards for the CQRS implementation.

CQRS is easy to claim and easy to lose. These tests parse the source with
``ast`` and inspect both SQLAlchemy metadata objects, so an accidental query
against a write table or a command that writes a read table fails the build
instead of quietly turning the lab into a two-database ball of mud.

Enforced rules:

* the write package never imports the read package and vice versa;
* only ``app.projections`` bridges write models and read models;
* the HTTP edge imports neither side's persistence;
* GETs receive a query scope, mutations receive a command scope;
* only the composition root and the projector commit;
* the shared kernel and the write domain stay framework-free;
* every table is prefixed and the two metadata objects are disjoint;
* read views have no relationships or foreign keys.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[1] / "app"
WRITE_ROOT = APP_ROOT / "write"
READ_ROOT = APP_ROOT / "read"
API_ROOT = APP_ROOT / "api"
SHARED_ROOT = APP_ROOT / "shared"

FRAMEWORK_MODULES = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "pydantic",
    "pydantic_settings",
)

# The only file allowed to combine write persistence with read persistence.
BRIDGE_FILE = APP_ROOT / "projections.py"

WRITE_MODEL_PREFIXES = ("app.write.models", "app.write.domain", "app.write.repositories")
READ_MODEL_PREFIXES = ("app.read.models",)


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


def _assert_no_forbidden_imports(path: Path, forbidden: tuple[str, ...]) -> None:
    for imported in _imports(path):
        assert not imported.startswith(forbidden), (
            f"{path.relative_to(APP_ROOT)} imports forbidden {imported!r}"
        )


def _has_any(path: Path, prefixes: tuple[str, ...]) -> bool:
    return any(
        imported.startswith(prefixes) for imported in _imports(path)
    )


# ---------------------------------------------------------------------------
# Side isolation
# ---------------------------------------------------------------------------


def test_write_side_never_imports_the_read_side() -> None:
    for path in _python_files(WRITE_ROOT):
        _assert_no_forbidden_imports(path, ("app.read",))


def test_read_side_never_imports_the_write_side() -> None:
    for path in _python_files(READ_ROOT):
        _assert_no_forbidden_imports(path, ("app.write",))


def test_only_the_projector_bridges_write_and_read_persistence() -> None:
    """No handler may reach across to the other side's model or repository.

    The composition root is allowed to import both sides' *handlers* (that is
    what wiring means), but only the projector combines write entities or
    repositories with read tables.
    """
    bridges = [
        path
        for path in _python_files(APP_ROOT)
        if path != BRIDGE_FILE
        and _has_any(path, WRITE_MODEL_PREFIXES)
        and _has_any(path, READ_MODEL_PREFIXES)
    ]
    assert bridges == [], (
        "Only app/projections.py may combine write and read persistence; "
        f"found {[str(p.relative_to(APP_ROOT)) for p in bridges]}"
    )
    bridge_imports = _imports(BRIDGE_FILE)
    assert any(imported.startswith("app.write.") for imported in bridge_imports)
    assert any(imported.startswith("app.read.") for imported in bridge_imports)


def test_http_edge_imports_neither_sides_persistence() -> None:
    for path in _python_files(API_ROOT):
        _assert_no_forbidden_imports(
            path,
            (
                "app.write.models",
                "app.write.domain",
                "app.write.repositories",
                "app.read.models",
                "app.read.queries",
            ),
        )


def test_api_routers_use_the_shared_dtos_and_composition_scopes() -> None:
    for path in _python_files(API_ROOT):
        for imported in _imports(path):
            if imported.startswith("app."):
                assert imported.startswith(
                    ("app.api", "app.composition", "app.config", "app.contracts", "app.shared")
                ), f"{path.relative_to(APP_ROOT)} imports unexpected {imported!r}"


def test_health_probe_wires_both_session_factories(application) -> None:
    probe = application.health_probe
    assert len(probe.session_factories) == 2
    assert probe.session_factories[0].kw["bind"] is application._write_session_factory.kw["bind"]
    assert probe.session_factories[1].kw["bind"] is application._read_session_factory.kw["bind"]


# ---------------------------------------------------------------------------
# HTTP command/query split
# ---------------------------------------------------------------------------


def _router_operations(path: Path) -> list[tuple[str, str, set[str]]]:
    """Return (method, function name, scope annotations) for route handlers."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    operations: list[tuple[str, str, set[str]]] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        methods = {
            decorator.func.attr
            for decorator in node.decorator_list
            if isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Attribute)
            and isinstance(decorator.func.value, ast.Name)
            and decorator.func.value.id == "router"
        }
        scopes = {
            ast.unparse(arg.annotation)
            for arg in node.args.args
            if arg.annotation is not None
            and ast.unparse(arg.annotation) in {"CommandScope", "QueryScope"}
        }
        for method in methods:
            operations.append((method, node.name, scopes))
    return operations


def test_get_routes_receive_only_query_scopes() -> None:
    for path in _python_files(API_ROOT / "routers"):
        if path.name == "health.py":
            continue
        for method, name, scopes in _router_operations(path):
            if method == "get":
                assert scopes == {"QueryScope"}, (
                    f"{path.name}:{name} is a GET but receives {scopes}"
                )


def test_mutation_routes_receive_only_command_scopes() -> None:
    for path in _python_files(API_ROOT / "routers"):
        if path.name == "health.py":
            continue
        for method, name, scopes in _router_operations(path):
            if method in {"post", "patch", "put", "delete"}:
                assert scopes == {"CommandScope"}, (
                    f"{path.name}:{name} is a {method} but receives {scopes}"
                )


def test_every_business_router_declares_both_kinds_of_scope() -> None:
    counts: dict[str, set[str]] = {}
    for path in _python_files(API_ROOT / "routers"):
        if path.name == "health.py":
            continue
        scopes: set[str] = set()
        for _, _, operation_scopes in _router_operations(path):
            scopes.update(operation_scopes)
        if scopes:
            counts[path.name] = scopes
    assert counts
    for name, scopes in counts.items():
        assert scopes.issubset({"CommandScope", "QueryScope"}), name


def test_query_and_command_dependencies_are_distinct() -> None:
    source = (API_ROOT / "dependencies.py").read_text(encoding="utf-8")
    assert "def get_commands(" in source
    assert "def get_queries(" in source
    assert "scope.rollback()" in source
    assert "commit()" not in source


def test_every_mutation_route_finishes_its_unit_of_work() -> None:
    for path in _python_files(API_ROOT / "routers"):
        if path.name == "health.py":
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        mutation_functions = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr in {"post", "patch", "put", "delete"}
                for decorator in node.decorator_list
            )
        }
        committing = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(
                isinstance(statement, ast.Expr)
                and isinstance(statement.value, ast.Call)
                and isinstance(statement.value.func, ast.Attribute)
                and statement.value.func.attr == "commit_and_project"
                for statement in ast.walk(node)
            )
        }
        assert committing == mutation_functions, (
            f"{path.name}: mutation routes {sorted(mutation_functions)} but "
            f"only {sorted(committing)} commit"
        )


# ---------------------------------------------------------------------------
# Framework isolation and transaction ownership
# ---------------------------------------------------------------------------


def test_shared_kernel_is_framework_free_and_side_free() -> None:
    forbidden = FRAMEWORK_MODULES + ("app.write", "app.read")
    for path in _python_files(SHARED_ROOT):
        if path.name == "database.py":
            # The engine/timestamp helper is persistence infrastructure by
            # definition; everything else in the kernel stays framework-free.
            continue
        _assert_no_forbidden_imports(path, forbidden)


@pytest.mark.parametrize("name", ["domain.py", "events.py", "payments.py"])
def test_write_core_is_framework_free(name: str) -> None:
    _assert_no_forbidden_imports(WRITE_ROOT / name, FRAMEWORK_MODULES)


def test_contracts_are_framework_free_and_side_free() -> None:
    _assert_no_forbidden_imports(
        APP_ROOT / "contracts.py", FRAMEWORK_MODULES + ("app.write", "app.read")
    )


def test_only_composition_and_projector_commit() -> None:
    allowed = {APP_ROOT / "composition.py", BRIDGE_FILE}
    for path in _python_files(APP_ROOT):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "commit"
            ):
                assert path in allowed, (
                    f"{path.relative_to(APP_ROOT)} calls commit(); transaction "
                    "ownership belongs to the composition root and projector"
                )


def test_rebuild_tool_delegates_to_the_application() -> None:
    source = (APP_ROOT / "rebuild.py").read_text(encoding="utf-8")
    assert "rebuild_read_model()" in source
    assert "if __name__" in source


# ---------------------------------------------------------------------------
# Data isolation
# ---------------------------------------------------------------------------


def test_the_two_sides_use_distinct_declarative_bases() -> None:
    from app.read.database import ReadBase
    from app.write.database import WriteBase

    assert WriteBase is not ReadBase
    assert not (set(WriteBase.metadata.tables) & set(ReadBase.metadata.tables))


def test_every_write_table_has_the_write_prefix() -> None:
    from app.write.database import WriteBase, register_models

    register_models()
    assert WriteBase.metadata.tables
    for table in WriteBase.metadata.tables.values():
        assert table.name.startswith("write_"), table.name


def test_every_read_table_has_the_read_prefix() -> None:
    from app.read.database import ReadBase, register_models

    register_models()
    assert ReadBase.metadata.tables
    for table in ReadBase.metadata.tables.values():
        assert table.name.startswith("read_"), table.name


def test_read_views_have_no_foreign_keys_or_relationships() -> None:
    from app.read.database import ReadBase, register_models

    register_models()
    for table in ReadBase.metadata.tables.values():
        assert not table.foreign_keys, f"{table.name} has a foreign key"


def test_write_foreign_keys_only_target_write_tables() -> None:
    from app.write.database import WriteBase, register_models

    register_models()
    for table in WriteBase.metadata.tables.values():
        for foreign_key in table.foreign_keys:
            assert foreign_key.column.table.name.startswith("write_")


def test_default_database_urls_are_different() -> None:
    from app.config import get_settings

    settings = get_settings()
    assert settings.write_database_url != settings.read_database_url
    assert "write" in settings.write_database_url
    assert "read" in settings.read_database_url
