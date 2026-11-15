"""The HTTP contract must match the earlier phases one-for-one.

Keeping the API identical makes the implementations comparable: the same client
calls work, so the only variable is the architecture behind them. Even the
operation count matters, because an accidental extra endpoint would hide a
boundary that the phase is supposed to demonstrate.
"""

EXPECTED_OPERATIONS = {
    ("/api/v1/customers", "post"),
    ("/api/v1/customers/{customer_id}", "get"),
    ("/api/v1/customers/{customer_id}", "patch"),
    ("/api/v1/products", "post"),
    ("/api/v1/products", "get"),
    ("/api/v1/products/{product_id}", "get"),
    ("/api/v1/products/{product_id}", "patch"),
    ("/api/v1/products/{product_id}/stock", "patch"),
    ("/api/v1/customers/{customer_id}/cart", "get"),
    ("/api/v1/customers/{customer_id}/cart/items", "post"),
    ("/api/v1/customers/{customer_id}/cart/items/{product_id}", "patch"),
    ("/api/v1/customers/{customer_id}/cart/items/{product_id}", "delete"),
    ("/api/v1/customers/{customer_id}/orders", "post"),
    ("/api/v1/customers/{customer_id}/orders", "get"),
    ("/api/v1/orders/{order_id}", "get"),
    ("/api/v1/orders/{order_id}/cancel", "post"),
    ("/api/v1/orders/{order_id}/status", "patch"),
    ("/api/v1/customers/{customer_id}/notifications", "get"),
    ("/health", "get"),
}


def _operations(client) -> set[tuple[str, str]]:
    schema = client.get("/openapi.json").json()
    return {
        (path, method)
        for path, item in schema["paths"].items()
        for method in item
        if method in {"get", "post", "patch", "put", "delete"}
    }


def test_openapi_exposes_exactly_nineteen_operations(client) -> None:
    operations = _operations(client)

    assert len(operations) == 19
    assert operations == EXPECTED_OPERATIONS


def test_openapi_documents_the_payment_decline_response(client) -> None:
    schema = client.get("/openapi.json").json()
    checkout = schema["paths"]["/api/v1/customers/{customer_id}/orders"]["post"]

    assert "402" in checkout["responses"]
