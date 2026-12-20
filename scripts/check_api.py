"""Exercise the API on a disposable stand via its normal HTTP endpoints."""

import argparse
import base64
import json
import os
import secrets
import ssl
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--ca-file")
    args = parser.parse_args()
    client_tls = ssl.create_default_context(cafile=args.ca_file)
    admin = (os.getenv("BOOTSTRAP_ADMIN_USERNAME", "admin"), os.environ["BOOTSTRAP_ADMIN_PASSWORD"])

    def call(method, path, expected, credentials=None, data=None):
        headers = {}
        if credentials:
            token = base64.b64encode(":".join(credentials).encode("ascii")).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            args.base_url.rstrip("/") + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers=headers, method=method,
        )
        try:
            response = urlopen(request, timeout=15, context=client_tls)
        except HTTPError as error:
            response = error
        with response:
            if response.code != expected:
                raise RuntimeError(f"{method} {path}: expected {expected}, got {response.code}")
            if not response.headers.get("X-Instance"):
                raise RuntimeError(f"{method} {path}: missing X-Instance")
            return json.load(response)

    def account(role):
        username = f"check-{secrets.token_hex(4)}"
        password = secrets.token_urlsafe(24)
        user = call("POST", "/users", 201, admin, {
            "username": username, "password": password, "role": role,
        })
        if "password" in user or "password_hash" in user:
            raise RuntimeError("Account response contains password data")
        return (username, password), user["id"]

    if call("GET", "/", 200) != {"message": "Hello World"}:
        raise RuntimeError("Unexpected root response")
    call("GET", "/tickets", 401)
    owner, _ = account("user")
    outsider, outsider_id = account("user")
    support, _ = account("support")

    ticket = call("POST", "/tickets", 201, owner, {"title": "Printer", "description": "Smoke check"})
    ticket_id = ticket["id"]
    path = f"/tickets/{ticket_id}"
    call("GET", path, 200, support)
    call("GET", path, 403, outsider)
    call("GET", path, 200, owner)
    if any(row["id"] == ticket_id for row in call("GET", "/tickets", 200, outsider)):
        raise RuntimeError("List contains another user's ticket")
    call("PATCH", path, 403, owner, {"status": "in_progress"})
    call("PATCH", path, 409, support, {"status": "closed"})
    call("PATCH", path, 200, support, {"status": "in_progress"})
    if call("GET", path, 200, owner)["status"] != "in_progress":
        raise RuntimeError("Stale ticket after status change")
    call("PATCH", f"/users/{outsider_id}/role", 200, admin, {"role": "support"})
    call("GET", path, 200, outsider)
    call("PATCH", path, 200, outsider, {"status": "closed"})
    if call("GET", path, 200, owner)["status"] != "closed":
        raise RuntimeError("Ticket was not closed")
    print(f"API roles, ownership and status transitions OK for ticket {ticket_id}")


if __name__ == "__main__":
    main()
