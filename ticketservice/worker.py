import json
import logging
import os
import signal
from datetime import datetime
from threading import Event

import pika
from prometheus_client import Counter, start_http_server

from .events import connect_broker
from .settings import QUEUE, configure_logging, log


PROCESSED = Counter("ticket_worker_messages", "Messages processed by the worker", ["type"])
STOP = Event()


def process(channel, method, properties, body):
    try:
        event = json.loads(body)
        kind, ticket_id = event["type"], event["ticket_id"]
        datetime.fromisoformat(event["time"])
        if kind not in ("ticket_created", "ticket_status_changed") or type(ticket_id) is not int:
            raise ValueError("Invalid event")
    except (ValueError, KeyError, TypeError):
        log(logging.WARNING, "invalid_event")
        channel.basic_reject(method.delivery_tag, requeue=False)
        return
    log(logging.INFO, "event_processed", event_type=kind, ticket_id=ticket_id, event_time=event["time"])
    channel.basic_ack(method.delivery_tag)
    PROCESSED.labels(kind).inc()


def main():
    configure_logging()
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())
    signal.signal(signal.SIGINT, lambda *_: STOP.set())
    start_http_server(int(os.getenv("WORKER_METRICS_PORT", "9101")))
    delay = 1
    while not STOP.is_set():
        try:
            with connect_broker() as connection:
                channel = connection.channel()
                channel.queue_declare(queue=QUEUE, durable=True)
                channel.basic_qos(prefetch_count=10)
                channel.basic_consume(queue=QUEUE, on_message_callback=process)
                delay = 1
                while not STOP.is_set():
                    connection.process_data_events(time_limit=1)
        except (pika.exceptions.AMQPError, OSError):
            log(logging.ERROR, "worker_broker_unavailable")
            STOP.wait(delay)
            delay = min(delay * 2, 15)


if __name__ == "__main__":
    main()
