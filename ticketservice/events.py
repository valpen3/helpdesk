import json
import logging
import os
from datetime import datetime, timezone
from urllib.parse import quote

import pika

from .settings import QUEUE, log


def connect_broker():
    url = os.getenv("AMQP_URL")
    if not url:
        user = quote(os.getenv("RABBITMQ_USER", "helpdesk"), safe="")
        password = quote(os.getenv("RABBITMQ_PASSWORD", ""), safe="")
        host = os.getenv("RABBITMQ_HOST", "rabbitmq")
        port = os.getenv("RABBITMQ_PORT", "5672")
        url = f"amqp://{user}:{password}@{host}:{port}/%2F"
    params = pika.URLParameters(url)
    params.connection_attempts = 1
    params.socket_timeout = 2
    params.stack_timeout = 4
    params.blocked_connection_timeout = 3
    params.heartbeat = 10
    return pika.BlockingConnection(params)


def publish(event, ticket_id):
    message = {
        "type": event, "ticket_id": ticket_id,
        "time": datetime.now(timezone.utc).isoformat(),
    }
    try:
        with connect_broker() as connection:
            channel = connection.channel()
            channel.queue_declare(queue=QUEUE, durable=True)
            channel.confirm_delivery()
            channel.basic_publish(
                exchange="", routing_key=QUEUE, body=json.dumps(message), mandatory=True,
                properties=pika.BasicProperties(delivery_mode=2, content_type="application/json"),
            )
    except (pika.exceptions.AMQPError, OSError):
        log(logging.ERROR, "event_publish_failed", ticket_id=ticket_id, event_type=event)
