"""Standalone outbox relay CLI.

Run this to publish whatever the outbox accumulated while the API was serving
requests (``OUTBOX_RELAY_MODE=worker``), or to retry rows left behind by a crash:

    python -m app.relay

The relay publishes from committed rows, so a broker outage only delays delivery;
it never loses the business fact. Tests can call ``main(application=...)`` with an
already-wired application to avoid building settings and an engine.
"""

from __future__ import annotations

from app.composition import Application, build_application
from app.config import get_settings
from app.outbox.repository import OutboxRepository


def main(application: Application | None = None) -> None:
    """Drain one batch of outbox messages and print a short summary."""

    settings = get_settings()
    core = application or build_application(settings)
    core.initialize()

    published = core.relay.publish_pending(limit=settings.outbox_batch_size)

    with core.new_session() as session:
        pending = OutboxRepository(session).count_pending()

    print(f"Published {published} outbox message(s). {pending} still pending.")


if __name__ == "__main__":
    main()
