"""Standalone notification worker.

Run this in a second terminal when ``BROKER_BACKEND=rabbitmq``:

    python -m app.worker

The worker builds the same application wiring as the API, but it does not serve
HTTP. It subscribes a notification consumer to the durable queue and blocks,
handling one message at a time (``prefetch_count=1``). This is the process that
makes the notification eventually consistent. With the memory backend the
consumer runs inside the API process instead, and this worker is not needed.
"""

from __future__ import annotations

import logging
import sys

from app.adapters.notification_events import NotificationEventConsumer
from app.composition import build_application
from app.config import Settings, get_settings
from app.messaging.events import OrderCancelled, OrderPlaced
from app.messaging.rabbitmq import RabbitMQEventBus


def run_worker(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if settings.broker_backend.lower() != "rabbitmq":
        raise SystemExit(
            "The worker needs a real broker. Set BROKER_BACKEND=rabbitmq "
            "and BROKER_URL before starting it."
        )

    application = build_application(settings)
    application.initialize()
    consumer = NotificationEventConsumer(application.new_session, application.clock)
    bus = RabbitMQEventBus(settings)

    try:
        bus.consume(
            consumer,
            queue=settings.broker_notification_queue,
            event_types=(OrderPlaced, OrderCancelled),
        )
    except KeyboardInterrupt:  # pragma: no cover - interactive shutdown
        logging.getLogger(__name__).info("Worker stopped")
    finally:
        bus.close()


if __name__ == "__main__":
    run_worker()
    sys.exit(0)
