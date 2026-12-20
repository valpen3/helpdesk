import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 256 * 1024:
                raise ValueError("Invalid content length")
            payload = json.loads(self.rfile.read(length))
            event = payload["event"]
            if not isinstance(event["id"], str) or not isinstance(payload["event_definition_title"], str):
                raise ValueError("Unknown format")
        except (ValueError, KeyError, TypeError):
            self.send_error(400)
            return
        print(json.dumps({
            "event": "graylog_notification_received",
            "definition": payload["event_definition_title"],
            "event_id": event["id"],
        }))
        self.send_response(204)
        self.end_headers()

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Receiver).serve_forever()
