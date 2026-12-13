"""Customer traffic through the gateway: /orders/{id} reads against Orders.

A few workers call Orders at a steady rate, as customers checking their
orders would, and count every response in http_requests_total. The Orders
SLO is measured here, where customers see it.
"""
import os
import random
import threading
import time

import httpx
from opentelemetry import propagate
from opentelemetry.trace import SpanKind, Status, StatusCode

from common import config, telemetry

tracer = telemetry.setup("gateway")
requests_total = telemetry.meter().create_counter("http_requests_total")
RPS = float(os.getenv("GATEWAY_RPS", "8"))
WORKERS = int(os.getenv("GATEWAY_WORKERS", "6"))


def call(client, order_id):
    with tracer.start_as_current_span("GET /orders/{id}", kind=SpanKind.CLIENT) as span:
        span.set_attribute("http.route", "/orders/*")
        span.set_attribute("server.address", "orders")
        span.set_attribute("order.id", order_id)
        headers = {}
        propagate.inject(headers)
        try:
            r = client.get(f"{config.ORDERS_URL}/orders/{order_id}", headers=headers, timeout=3.0)
            code = r.status_code
        except httpx.TimeoutException:
            code = 504
        except httpx.HTTPError:
            code = 502
        span.set_attribute("http.response.status_code", code)
        requests_total.add(1, {"service": "gateway", "route": "/orders/*", "code": str(code)})
        if code >= 500:
            span.set_status(Status(StatusCode.ERROR, f"upstream {code}"))
            msg = "upstream timeout" if code == 504 else f"upstream error {code}"
            telemetry.error(f"{msg} /orders/{order_id}", order_id=order_id)


def worker():
    client = httpx.Client()
    pause = WORKERS / RPS
    while True:
        started = time.monotonic()
        call(client, str(random.randint(1000, 1199)))
        time.sleep(max(0.0, pause - (time.monotonic() - started)))


if __name__ == "__main__":
    time.sleep(5)
    for _ in range(WORKERS):
        threading.Thread(target=worker, daemon=True).start()
    while True:
        time.sleep(3600)
