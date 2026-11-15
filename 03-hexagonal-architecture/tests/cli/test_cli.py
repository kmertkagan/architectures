"""The CLI is a driving adapter: prove it reaches the same core as HTTP.

These tests call ``_run`` with an ``Application`` wired to in-memory SQLite.
They deliberately use the same business flow as the API tests, because in a
hexagon both adapters must produce the same result through the same ports.
"""

from __future__ import annotations

import pytest

from app.adapters.driving.cli.main import _parser, _run
from app.composition import Application


def _args(*argv: str):
    return _parser().parse_args(list(argv))


@pytest.fixture()
def run(application: Application):
    def _invoke(*argv: str):
        return _run(_args(*argv), application)

    return _invoke


def test_cli_health_reaches_the_probe(run) -> None:
    assert run("health") == {"status": "ok", "database": "ok"}


def test_cli_runs_the_same_checkout_flow_as_http(run) -> None:
    customer = run(
        "create-customer", "--name", "Ada", "--email", "ada@example.com"
    )
    assert customer["id"] == 1

    product = run(
        "create-product", "--name", "Keyboard", "--price", "129.90", "--stock", "10"
    )
    assert product["price"] == "129.90"

    cart = run(
        "add-item",
        "--customer",
        "1",
        "--product",
        "1",
        "--quantity",
        "2",
    )
    assert cart["total"] == "259.80"

    order = run(
        "checkout",
        "--customer",
        "1",
        "--card",
        "4242424242424242",
        "--holder",
        "Ada",
    )
    assert order["status"] == "CONFIRMED"
    assert order["payment"]["status"] == "SUCCESS"
    assert order["payment"]["provider_reference"].startswith("SIM-")

    reloaded = run("show-order", "--order", "1")
    assert reloaded["id"] == order["id"]

    cancelled = run("cancel-order", "--order", "1")
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["payment"]["status"] == "REFUNDED"

    history = run("list-orders", "--customer", "1")
    assert history["total"] == 1
    assert history["items"][0]["status"] == "CANCELLED"


def test_cli_reports_a_declined_payment_like_http(run) -> None:
    from app.core.application.exceptions import PaymentDeclinedError

    run("create-customer", "--name", "Ada", "--email", "ada@example.com")
    run("create-product", "--name", "Keyboard", "--price", "10.00", "--stock", "5")
    run("add-item", "--customer", "1", "--product", "1", "--quantity", "1")

    with pytest.raises(PaymentDeclinedError):
        run(
            "checkout",
            "--customer",
            "1",
            "--card",
            "4000000000000002",
            "--holder",
            "Ada",
        )

    # The same state the API exposes: order recorded as failed, stock returned,
    # cart kept so the customer can retry.
    failed = run("show-order", "--order", "1")
    assert failed["status"] == "PAYMENT_FAILED"
    assert run("cart", "--customer", "1")["total"] == "10.00"
