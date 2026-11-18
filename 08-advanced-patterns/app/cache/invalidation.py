"""Cache key shapes and post-mutation invalidation prefixes.

Keys look like ``GET|/api/v1/products|limit=10``. The ``|`` separator keeps the
method, path and raw query string unambiguous, and a prefix of that string can
evict a whole family of cached responses (for example every page of a list).
Deliberately conservative: we would rather recompute one extra GET than serve
stale data, so broad prefixes such as ``GET|/api/v1/customers/`` stand in for
"all carts" when the cart owner is not present in the mutation path.
"""

from __future__ import annotations


def cache_key(method: str, path: str, query: str) -> str:
    """Build the exact key used by the middleware for an API GET."""
    return f"{method.upper()}|{path}|{query}"


def _segments(path: str) -> list[str]:
    return [segment for segment in path.split("/") if segment]


def _customer_prefixes(customer_id: str | None) -> list[str]:
    if customer_id is None:
        # A create has no id yet; evict the whole customer family.
        return ["GET|/api/v1/customers", "GET|/api/v1/customers/"]
    return [
        "GET|/api/v1/customers",
        f"GET|/api/v1/customers/{customer_id}",
        f"GET|/api/v1/customers/{customer_id}/cart",
        f"GET|/api/v1/customers/{customer_id}/orders",
        f"GET|/api/v1/customers/{customer_id}/notifications",
    ]


def _order_prefixes(customer_id: str | None) -> list[str]:
    # Order detail keys live under /orders/{id}; order list keys live under a
    # customer. Cancel/status mutations only carry the order id, so both the
    # detail family and (conservatively) every customer's list are evicted.
    prefixes = ["GET|/api/v1/orders", "GET|/api/v1/orders/"]
    if customer_id is None:
        prefixes.append("GET|/api/v1/customers/")
    else:
        prefixes.extend(
            [
                f"GET|/api/v1/customers/{customer_id}/orders",
                f"GET|/api/v1/customers/{customer_id}/notifications",
                # Checkout empties the cart; owner id is known but all carts
                # share this prefix, which is acceptable over-invalidation.
                "GET|/api/v1/customers/",
            ]
        )
    return prefixes


def invalidation_prefixes(method: str, path: str) -> list[str]:
    """Return cache prefixes to evict after a successful mutation.

    Scoped mutations evict their owner's related reads; product changes evict
    the catalogue plus all carts (a cart snapshot embeds product data).
    Health and documentation endpoints have no cache entries to invalidate.
    """
    normalized = path.rstrip("/") or "/"
    if (
        normalized.startswith("/health")
        or normalized.startswith("/docs")
        or normalized in {"/redoc", "/openapi.json"}
    ):
        return []

    segments = _segments(path)
    if len(segments) < 3 or segments[:2] != ["api", "v1"]:
        return []

    resource = segments[2]
    if resource == "customers":
        customer_id = segments[3] if len(segments) > 3 else None
        if len(segments) > 4 and segments[4] == "cart":
            return [f"GET|/api/v1/customers/{customer_id}/cart"]
        if len(segments) > 4 and segments[4] == "orders":
            return _order_prefixes(customer_id)
        if len(segments) > 4 and segments[4] == "notifications":
            return []
        return _customer_prefixes(customer_id)
    if resource == "orders":
        return _order_prefixes(segments[3] if len(segments) > 3 else None)
    if resource == "products":
        # Product list/detail plus every cart snapshot (which embeds products).
        return ["GET|/api/v1/products", "GET|/api/v1/customers/"]
    return []


__all__ = ["cache_key", "invalidation_prefixes"]
