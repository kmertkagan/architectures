"""Architecture guard: the dependency rule is enforced by a test.

A clean architecture is only clean while the imports point inward. This test
parses the source with ``ast`` and fails if a framework or an outer layer leaks
into the domain or the application layer.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[1] / "app"

FRAMEWORK_MODULES = ("fastapi", "starlette", "sqlalchemy", "pydantic")

FORBIDDEN_IMPORTS = {
    # The domain is the centre: it may only depend on itself and the stdlib.
    "domain": (*FRAMEWORK_MODULES, "app.application", "app.infrastructure", "app.presentation"),
    # Use cases may depend on the domain and their own ports, nothing outer.
    "application": (*FRAMEWORK_MODULES, "app.infrastructure", "app.presentation"),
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


def _layer_files(layer: str) -> list[Path]:
    return sorted((APP_ROOT / layer).rglob("*.py"))


@pytest.mark.parametrize("layer", sorted(FORBIDDEN_IMPORTS))
def test_inner_layers_do_not_import_frameworks_or_outer_layers(layer: str) -> None:
    forbidden = FORBIDDEN_IMPORTS[layer]
    violations: list[str] = []

    for path in _layer_files(layer):
        for module in _imported_modules(path):
            if _violates(module, forbidden):
                violations.append(f"{path.relative_to(APP_ROOT)} imports {module}")

    assert violations == [], (
        f"The {layer} layer must not depend on frameworks or outer layers:\n"
        + "\n".join(violations)
    )


def test_domain_has_no_imports_outside_itself() -> None:
    violations: list[str] = []
    for path in _layer_files("domain"):
        for module in _imported_modules(path):
            if module == "app" or (
                module.startswith("app.")
                and not module.startswith("app.domain")
            ):
                violations.append(f"{path.relative_to(APP_ROOT)} imports {module}")

    assert violations == []
