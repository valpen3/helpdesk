import logging
import os
from contextlib import asynccontextmanager
from ipaddress import ip_address
from time import perf_counter
from typing import Annotated

import psycopg
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.concurrency import run_in_threadpool

from . import cache, db
from .events import publish
from .models import NEXT_STATUS, Role, RoleChange, Status, StatusChange, Ticket, TicketCreate, User, UserCreate
from .settings import CLIENT_NETWORKS, INSTANCE, INTERNAL_NETWORKS, PROXIES, configure_logging, log


configure_logging()
CREATED = Counter("ticket_created", "Tickets created")
CLOSED = Counter("ticket_closed", "Tickets closed")
CACHE = Counter("ticket_cache_reads", "Ticket cache hits and misses", ["result"])
for result in ("hit", "miss"):
    CACHE.labels(result)
LATENCY = Histogram("ticket_api_request_duration_seconds", "HTTP response time", ["method", "route"])
DUMMY_HASH = db.PASSWORDS.hash(os.urandom(24))
basic = HTTPBasic(auto_error=False)
TicketID = Annotated[int, Path(gt=0, le=2**63 - 1)]


def init_database():
    with db.connect() as connection:
        db.initialize(connection)


@asynccontextmanager
async def lifespan(app):
    if db.configured():
        try:
            await run_in_threadpool(init_database)
        except (psycopg.Error, ValueError, OSError):
            log(logging.ERROR, "database_initialization_failed")
            raise RuntimeError("Database initialization failed. Check database and bootstrap configuration.") from None
    yield


app = FastAPI(title="TicketService", lifespan=lifespan)


def in_networks(ip, networks):
    return any(ip in network for network in networks)


@app.middleware("http")
async def access_control(request: Request, call_next):
    started = perf_counter()
    try:
        peer = ip_address(request.client.host if request.client else "")
        if request.url.path in ("/health", "/ready", "/metrics"):
            allowed = in_networks(peer, INTERNAL_NETWORKS) and "X-Real-IP" not in request.headers
        else:
            forwarded = request.headers.getlist("X-Real-IP")
            client = ip_address(forwarded[0]) if peer in PROXIES and len(forwarded) == 1 else peer
            allowed = (peer not in PROXIES or len(forwarded) == 1) and in_networks(client, CLIENT_NETWORKS)
            request.state.client_ip = str(client)
    except ValueError:
        allowed = False
    response = await call_next(request) if allowed else JSONResponse({"detail": "IP access denied"}, 403)
    response.headers["X-Instance"] = INSTANCE
    route = request.scope.get("route")
    if route and request.url.path != "/metrics":
        method = request.method if request.method in {"GET", "POST", "PATCH"} else "OTHER"
        LATENCY.labels(method, route.path).observe(perf_counter() - started)
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse({"detail": "Invalid request parameters or body"}, 422)


@app.exception_handler(psycopg.Error)
async def database_error(request, exc):
    log(logging.ERROR, "database_unavailable")
    return JSONResponse({"detail": "Database is temporarily unavailable"}, 503)


def authenticated(request: Request, credentials: Annotated[HTTPBasicCredentials | None, Depends(basic)]):
    if credentials is not None:
        with db.connect() as connection:
            row = connection.execute(
                "SELECT id, username, role, password_hash FROM users WHERE username = %s",
                (credentials.username,),
            ).fetchone()
        try:
            db.PASSWORDS.verify(row["password_hash"] if row else DUMMY_HASH, credentials.password)
            if row:
                return User.model_validate(row)
        except VerificationError:
            log(logging.WARNING, "auth_failed", client_ip=request.state.client_ip)
    raise HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Basic"})


CurrentUser = Annotated[User, Depends(authenticated)]


def admin_only(user: CurrentUser):
    if user.role != Role.ADMIN:
        raise HTTPException(403, "Administrator role required")
    return user


Admin = Annotated[User, Depends(admin_only)]


def authorize_read(ticket, user):
    if user.role == Role.USER and ticket.author_id != user.id:
        raise HTTPException(403, "Ticket belongs to another user")


@app.get("/")
def root():
    return {"message": "Hello World"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    if not db.configured():
        raise HTTPException(503, "Database is not configured")
    with db.connect() as connection:
        connection.execute("SELECT id FROM users LIMIT 1").fetchone()
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/tickets", status_code=201)
def create_ticket(body: TicketCreate, user: CurrentUser) -> Ticket:
    with db.connect() as connection:
        ticket = Ticket.model_validate(connection.execute(
            "INSERT INTO tickets (title, description, author_id) VALUES (%s, %s, %s) RETURNING *",
            (body.title, body.description, user.id),
        ).fetchone())
    CREATED.inc()
    cache.invalidate(ticket.id)
    publish("ticket_created", ticket.id)
    return ticket


@app.get("/tickets")
def list_tickets(
    user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 100,
    before_id: Annotated[int | None, Query(gt=0, le=2**63 - 1)] = None,
) -> list[Ticket]:
    with db.connect() as connection:
        rows = connection.execute(
            """SELECT * FROM tickets WHERE (%s::bigint IS NULL OR author_id = %s)
               AND (%s::bigint IS NULL OR id < %s) ORDER BY id DESC LIMIT %s""",
            (user.id if user.role == Role.USER else None, user.id, before_id, before_id, limit),
        ).fetchall()
    return [Ticket.model_validate(row) for row in rows]


@app.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: TicketID, user: CurrentUser) -> Ticket:
    ticket = cache.read(ticket_id)
    if ticket is not None:
        CACHE.labels("hit").inc()
        authorize_read(ticket, user)
        log(logging.INFO, "ticket_read", ticket_id=ticket_id, data_source="redis")
        return ticket

    CACHE.labels("miss").inc()
    with db.connect() as connection:
        # Keep a concurrent update from committing before this cache fill finishes.
        row = connection.execute("SELECT * FROM tickets WHERE id = %s FOR SHARE", (ticket_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Ticket not found")
        ticket = Ticket.model_validate(row)
        authorize_read(ticket, user)
        cache.write(ticket)
    log(logging.INFO, "ticket_read", ticket_id=ticket_id, data_source="postgresql")
    return ticket


@app.patch("/tickets/{ticket_id}")
def change_status(ticket_id: TicketID, body: StatusChange, user: CurrentUser) -> Ticket:
    if user.role == Role.USER:
        raise HTTPException(403, "Support or administrator role required")
    with db.connect() as connection:
        row = connection.execute("SELECT * FROM tickets WHERE id = %s FOR UPDATE", (ticket_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Ticket not found")
        changed = row["status"] != body.status
        if changed:
            if NEXT_STATUS.get(row["status"]) != body.status:
                raise HTTPException(409, "Invalid status transition")
            row = connection.execute(
                "UPDATE tickets SET status = %s WHERE id = %s RETURNING *", (body.status.value, ticket_id),
            ).fetchone()
        ticket = Ticket.model_validate(row)
    cache.invalidate(ticket.id)
    if changed:
        if ticket.status == Status.CLOSED:
            CLOSED.inc()
        publish("ticket_status_changed", ticket.id)
    return ticket


@app.post("/users", status_code=201)
def create_user(body: UserCreate, admin: Admin) -> User:
    password_hash = db.PASSWORDS.hash(body.password.get_secret_value())
    with db.connect() as connection:
        row = connection.execute(
            """INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s)
               ON CONFLICT (username) DO NOTHING RETURNING id, username, role""",
            (body.username, password_hash, body.role.value),
        ).fetchone()
        if row is None:
            raise HTTPException(409, "Username already exists")
    return User.model_validate(row)


@app.patch("/users/{user_id}/role")
def change_role(user_id: TicketID, body: RoleChange, admin: Admin) -> User:
    with db.connect() as connection:
        connection.execute("SELECT pg_advisory_xact_lock(684120513)")
        row = connection.execute("SELECT id, username, role FROM users WHERE id = %s", (user_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "User not found")
        if row["role"] == Role.ADMIN and body.role != Role.ADMIN:
            if connection.execute("SELECT count(*) AS total FROM users WHERE role = 'admin'").fetchone()["total"] == 1:
                raise HTTPException(409, "At least one administrator is required")
        changed = connection.execute(
            "UPDATE users SET role = %s WHERE id = %s RETURNING id, username, role", (body.role.value, user_id),
        ).fetchone()
    return User.model_validate(changed)
