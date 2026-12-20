import csv
import os
from collections import Counter
from pathlib import Path

from locust import HttpUser, between, events, task


instances = Counter()


@events.test_start.add_listener
def reset_instance_counts(environment, **kwargs):
    instances.clear()


@events.test_stop.add_listener
def write_instance_counts(environment, **kwargs):
    report = Path(os.environ["LOCUST_INSTANCE_CSV"])
    with report.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["instance", "successful_requests"])
        writer.writerows(sorted(instances.items()))


class TicketReader(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self):
        self.client.auth = (os.environ["LOCUST_TICKET_USER"], os.environ["LOCUST_TICKET_PASSWORD"])
        self.ticket_id = int(os.environ["LOCUST_TICKET_ID"])
        self.client.verify = os.getenv("LOCUST_CA_FILE") or True

    def read(self, path, name):
        with self.client.get(path, name=name, catch_response=True, timeout=10) as response:
            if response.status_code != 200:
                response.failure(f"HTTP {response.status_code}")
                return
            instance = response.headers.get("X-Instance")
            if not instance:
                response.failure("Missing X-Instance")
                return
            instances[instance] += 1

    @task
    def list_tickets(self):
        self.read("/tickets", "/tickets")

    @task
    def open_ticket(self):
        self.read(f"/tickets/{self.ticket_id}", "/tickets/{id}")
