"""Architecture guard: the hexagon is enforced by a test.

A hexagonal architecture is only hexagonal while the dependencies point at the
core. This module parses the source with ``ast`` and fails when:

* ``app/core`` imports a framework, an adapter or the composition root;
* the application layer imports a driving port (that would close a cycle);
* a driving adapter imports a driven adapter, or the reverse;
* the domain imports anything outside itself.

The test is intentionally structural. It cannot prove the design is good, only
that the arrows in the README still match the arrows in the code.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[1] / "app"

FRAMEWORK_MODULES = ("fastapi", "starlette", "sqlalchemy", "pydantic", "pydantic_settings")

CORE_FORBIDDEN = (
    *FRAMEWORK_MODULES,
    "app.adapters",
    "app.composition",
    "app.config",
    "app.main",
)

FORBIDDEN_IMPORTS = {
    # The core owns the ports; it never knows who implements them.
    "core": CORE_FORBIDDEN,
    # Inside the core, driving ports already import application commands.
    # Importing them back would create a cycle.
    "core/application": CORE_FORBIDDEN + ("app.core.ports.driving",),
    # Adapters only depend on the core (and the composition root, at the edge).
    "adapters/driving": ("app.adapters.driven",),
    "adapters/driven": ("app.adapters.driving",),
}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def _violates(module: str, forbidden: tuple[str, ...]) -> bool:
    return any(
        module == prefix or module.startswith(f"{prefix}.")
        for prefix in forbidden
    )


def _files(layer: str) -> list[Path]:
    return sorted((APP_ROOT / layer).rglob("*.py"))


@pytest.mark.parametrize("layer", sorted(FORBIDDEN_IMPORTS))
def test_layers_respect_dependency_direction(layer: str) -> None:
    forbidden = FORBIDDEN_IMPORTS[layer]
    violations: list[str] = []

    for path in _files(layer):
        for module in _imported_modules(path):
            if _violates(module, forbidden):
                violations.append(f"{path.relative_to(APP_ROOT)} imports {module}")

    assert violations == [], (
        f"app/{layer} must not depend on frameworks, adapters or outer modules:\n"
        + "\n".join(violations)
    )


def test_domain_has_no_imports_outside_itself() -> None:
    violations: list[str] = []
    for path in _files("core/domain"):
        for module in _imported_modules(path):
            if module == "app" or (
                module.startswith("app.")
                and not module.startswith("app.core.domain")
            ):
                violations.append(f"{path.relative_to(APP_ROOT)} imports {module}")

    assert violations == [], (
        "The domain must only import itself and the standard library:\n"
        + "\n".join(violations)
    )


def test_ports_are_protocols_without_implementation() -> None:
    """Ports declare contracts; they must not import concrete adapters."""
    violations: list[str] = []
    for path in _files("core/ports"):
        for module in _imported_modules(path):
            if _violates(module, ("app.adapters", "app.composition")):
                violations.append(f"{path.relative_to(APP_ROOT)} imports {module}")

    assert violations == [], "\n".join(violations)


def test_use_cases_do_not_import_the_composition_root() -> None:
    """Only the outermost edge is allowed to know how the graph is wired."""
    violations: list[str] = []
    for path in _files("core/application"):
        for module in _imported_modules(path):
            if _violates(module, ("app.composition",)):
                violations.append(f"{path.relative_to(APP_ROOT)} imports {module}")

    assert violations == [], "\n".join(violations)
