import logging
import os

from pydantic import ValidationError
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from .models import Ticket
from .settings import log


client = Redis.from_url(
    os.getenv("REDIS_URL", "redis://redis:6379/0"),
    socket_connect_timeout=1, socket_timeout=1, retry=Retry(NoBackoff(), 0),
)


def read(ticket_id):
    try:
        raw = client.get(f"ticket:{ticket_id}")
        if raw is not None:
            return Ticket.model_validate_json(raw)
    except (RedisError, ValidationError):
        log(logging.WARNING, "cache_read_failed", ticket_id=ticket_id)
    return None


def write(ticket):
    try:
        client.set(f"ticket:{ticket.id}", ticket.model_dump_json(), ex=60)
    except RedisError:
        log(logging.WARNING, "cache_write_failed", ticket_id=ticket.id)


def invalidate(ticket_id):
    try:
        client.delete(f"ticket:{ticket_id}")
    except RedisError:
        log(logging.WARNING, "cache_invalidation_failed", ticket_id=ticket_id)
