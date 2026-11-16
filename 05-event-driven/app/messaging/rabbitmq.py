"""RabbitMQ adapter using ``pika``.

This is the real transport. The API process is a publisher; ``app.worker`` is a
consumer. The adapter is intentionally thin:

* one durable topic exchange;
* one durable queue per consumer;
* routing key = event type (``order.placed``, ``order.cancelled``);
* persistent messages with a stable ``message_id``;
* manual acknowledgement: ack after the handler commits, nack on failure.

The lab does not install RabbitMQ for you and does not use Docker. Tests and the
default local mode use ``InMemoryEventBus`` instead, so the broker is optional.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from typing import Any

import pika
from pika.adapters.blocking_connection import BlockingChannel

from app.config import Settings
from app.messaging.broker import EventPublishError, MessageHandler
from app.messaging.events import (
    EVENT_TYPES,
    IntegrationEvent,
    OrderCancelled,
    OrderPlaced,
    from_message,
    to_message,
)

logger = logging.getLogger(__name__)


class RabbitMQEventBus:
    """Blocking publisher plus a blocking consume loop.

    Connections are lazy: importing the API or running the memory backend never
    touches the network. The first ``publish`` or ``consume`` opens the
    connection.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._connection: pika.BlockingConnection | None = None
        self._channel: BlockingChannel | None = None

    # --- publisher ---------------------------------------------------------

    def publish(self, event: IntegrationEvent) -> None:
        try:
            channel = self._channel_or_connect()
            channel.basic_publish(
                exchange=self.settings.broker_exchange,
                routing_key=event.event_type,
                body=json.dumps(to_message(event)).encode("utf-8"),
                properties=pika.BasicProperties(
                    content_type="application/json",
                    content_encoding="utf-8",
                    delivery_mode=2,  # persistent
                    message_id=event.event_id,
                    type=event.event_type,
                    timestamp=int(event.occurred_at.timestamp()),
                ),
            )
        except pika.exceptions.AMQPError as exc:
            self._reset()
            raise EventPublishError(
                f"Could not publish {event.event_type} for order "
                f"{event.order_id}: {exc}"
            ) from exc

        logger.info(
            "Published %s event_id=%s order=%s",
            event.event_type,
            event.event_id,
            event.order_id,
        )

    # --- consumer ----------------------------------------------------------

    def consume(
        self,
        handler: MessageHandler,
        *,
        queue: str | None = None,
        event_types: Iterable[type[IntegrationEvent]] | None = None,
    ) -> None:
        """Block and deliver messages until the connection is stopped.

        The handler is called only after a message is parsed. The message is
        acknowledged after the handler returns. A handler exception nacks the
        message without requeueing: a real system would route it to a
        dead-letter queue and alert, which is deliberately out of scope here.
        """

        channel = self._channel_or_connect()
        queue_name = queue or self.settings.broker_notification_queue
        selected = tuple(event_types or (OrderPlaced, OrderCancelled))

        channel.queue_declare(queue=queue_name, durable=True)
        for event_type in selected:
            routing_key = _routing_key(event_type)
            channel.queue_bind(
                queue=queue_name,
                exchange=self.settings.broker_exchange,
                routing_key=routing_key,
            )

        channel.basic_qos(prefetch_count=1)

        def on_message(
            _channel: BlockingChannel,
            method: Any,
            _properties: Any,
            body: bytes,
        ) -> None:
            try:
                event = from_message(json.loads(body.decode("utf-8")))
                handler(event)
            except Exception:
                logger.exception(
                    "Consumer failed for delivery_tag=%s; nacking without requeue",
                    method.delivery_tag,
                )
                _channel.basic_nack(
                    delivery_tag=method.delivery_tag, requeue=False
                )
            else:
                _channel.basic_ack(delivery_tag=method.delivery_tag)

        channel.basic_consume(
            queue=queue_name,
            on_message_callback=on_message,
            auto_ack=False,
        )
        logger.info(
            "Consuming %s from %s bound to %s",
            queue_name,
            self.settings.broker_exchange,
            ", ".join(_routing_key(t) for t in selected),
        )
        channel.start_consuming()

    # --- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        self._reset()

    def _channel_or_connect(self) -> BlockingChannel:
        if self._channel is not None and self._channel.is_open:
            return self._channel

        parameters = pika.URLParameters(self.settings.broker_url)
        parameters.blocked_connection_timeout = self.settings.broker_timeout_seconds
        self._connection = pika.BlockingConnection(parameters)
        self._channel = self._connection.channel()
        self._channel.exchange_declare(
            exchange=self.settings.broker_exchange,
            exchange_type="topic",
            durable=True,
        )
        return self._channel

    def _reset(self) -> None:
        if self._channel is not None and self._channel.is_open:
            try:
                self._channel.close()
            except pika.exceptions.AMQPError:  # pragma: no cover - best effort
                pass
        if self._connection is not None and self._connection.is_open:
            try:
                self._connection.close()
            except pika.exceptions.AMQPError:  # pragma: no cover - best effort
                pass
        self._channel = None
        self._connection = None


def _routing_key(event_type: type[IntegrationEvent]) -> str:
    if event_type is OrderPlaced:
        return "order.placed"
    if event_type is OrderCancelled:
        return "order.cancelled"
    for routing_key, registered in EVENT_TYPES.items():
        if registered is event_type:
            return routing_key
    raise ValueError(f"No routing key registered for {event_type!r}")


__all__ = ["RabbitMQEventBus"]
