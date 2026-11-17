"""HTTP adapter: routers, schemas and dependency wiring.

Routers are split by responsibility at this edge too: GET endpoints receive a
``QueryScope`` and mutation endpoints receive a ``CommandScope``. No router
touches a write repository or a read table directly.
"""

