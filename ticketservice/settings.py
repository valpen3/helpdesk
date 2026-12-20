import json
import logging
import os
import socket
from datetime import datetime, timezone
from ipaddress import ip_address, ip_network


def env_items(name, default=""):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


INSTANCE = os.getenv("INSTANCE_NAME") or socket.gethostname()
LOOPBACK = "127.0.0.1/32,::1/128"
CLIENT_NETWORKS = tuple(map(ip_network, env_items("ALLOWED_CLIENT_CIDRS", LOOPBACK)))
INTERNAL_NETWORKS = tuple(map(ip_network, env_items("INTERNAL_CIDRS", LOOPBACK)))
PROXIES = frozenset(map(ip_address, env_items("TRUSTED_PROXY_IPS")))
QUEUE = "ticket.events"
logger = logging.getLogger("ticketservice")


def log(level, event, **fields):
    logger.log(level, json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "component": INSTANCE,
        "level": logging.getLevelName(level),
        "event": event,
        **fields,
    }))


def configure_logging():
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler())
    logging.getLogger("pika").setLevel(logging.CRITICAL + 1)
