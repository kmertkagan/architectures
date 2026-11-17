"""Architectural guardrails for the microservices phase.

These tests fail when the split silently degrades: a service importing another
service's package, a shared database file, a payment table reappearing in the
ordering database, or the gateway growing a database of its own.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SERVICE_PACKAGES: dict[str, Path] = {
    "customer_service": ROOT / "services" / "customers" / "customer_service",
    "catalog_service": ROOT / "services" / "catalog" / "catalog_service",
    "ordering_service": ROOT / "services" / "ordering" / "ordering_service",
    "payment_service": ROOT / "services" / "payments" / "payment_service",
    "notification_service": ROOT
    / "services"
    / "notifications"
    / "notification_service",
    "gateway": ROOT / "gateway" / "gateway",
}


def _source_files(directory: Path) -> list[Path]:
    return [
        path
        for path in directory.rglob("*.py")
        if "__pycache__" not in str(path)
    ]


def test_services_never_import_another_service_package() -> None:
    for package, directory in SERVICE_PACKAGES.items():
        for path in _source_files(directory):
            text = path.read_text(encoding="utf-8")
            for other in SERVICE_PACKAGES:
                if other == package:
                    continue
                pattern = rf"^\s*(?:from|import)\s+{other}\b"
                assert not re.search(pattern, text, re.MULTILINE), (
                    f"{path.relative_to(ROOT)} imports {other}"
                )


def test_each_service_owns_its_infrastructure_files() -> None:
    for package, directory in SERVICE_PACKAGES.items():
        if package == "gateway":
            continue
        for filename in ("database.py", "errors.py", "clock.py"):
            assert (directory / filename).is_file(), (
                f"{package} is missing its own {filename}"
            )

    assert not (ROOT / "shared").exists()
    assert not (ROOT / "services" / "shared").exists()


def test_services_use_distinct_sqlite_files() -> None:
    expected = {
        "customer_service": "customers.db",
        "catalog_service": "catalog.db",
        "ordering_service": "ordering.db",
        "payment_service": "payments.db",
        "notification_service": "notifications.db",
    }
    filenames = set()
    for package, filename in expected.items():
        config = (SERVICE_PACKAGES[package] / "config.py").read_text(
            encoding="utf-8"
        )
        assert f"'{filename}'" in config
        assert filename not in filenames
        filenames.add(filename)

    gateway_config = (SERVICE_PACKAGES["gateway"] / "config.py").read_text(
        encoding="utf-8"
    )
    assert "database_url" not in gateway_config


def test_ordering_database_has_no_payment_table() -> None:
    from ordering_service import models

    tables = set(models.Base.metadata.tables)
    assert tables == {
        "ordering_carts",
        "ordering_cart_items",
        "ordering_orders",
        "ordering_order_items",
    }
    assert not any("payment" in table for table in tables)


def test_gateway_is_database_free() -> None:
    for path in _source_files(SERVICE_PACKAGES["gateway"]):
        text = path.read_text(encoding="utf-8").lower()
        assert "sqlalchemy" not in text, f"{path.name} imports a database layer"


def test_ordering_exposes_only_its_public_surface() -> None:
    from fastapi.routing import APIRoute

    from ordering_service.main import create_app
    from tests.conftest import memory_setup
    from ordering_service import schema
    from tests.fakes import FakeRemotes

    engine, factory = memory_setup(schema)
    app = create_app(
        session_factory=factory,
        remotes=FakeRemotes().remotes,
        init_database_on_startup=False,
    )
    paths = {
        route.path
        for route in app.routes
        if isinstance(route, APIRoute)
    }

    assert "/health" in paths
    assert all(path.startswith("/api/v1/") or path == "/health" for path in paths)
    assert not any(path.startswith("/internal") for path in paths)
    assert not any("products" in path for path in paths)
    assert not any("payments" in path for path in paths)
    engine.dispose()


def test_no_container_or_orchestration_artifacts() -> None:
    names = {path.name.lower() for path in ROOT.rglob("*") if path.is_file()}
    assert "dockerfile" not in names
    assert "docker-compose.yml" not in names
    assert "docker-compose.yaml" not in names
    assert "kubernetes" not in names
