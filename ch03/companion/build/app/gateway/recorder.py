"""Records forwarded requests for the contract job's replay (section 3.4.3).

Requests go onto an in-memory queue and a background thread writes them to
recorded_requests, so recording never adds a database round trip to a
request. Headers are never stored, and body keys that hold personal data are
replaced before the row is written. If the queue is full, the request is not
recorded.
"""
import queue
import threading

from common import config, db
from common.logs import log

PERSONAL_KEYS = {"email", "phone", "address", "customer_id", "customer_name", "card",
                 "card_number", "ip", "shipping_address", "billing_address"}

_queue = queue.Queue(maxsize=5000)


def redact(value):
    if isinstance(value, dict):
        return {k: ("[redacted]" if k in PERSONAL_KEYS else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def record(service, request, response):
    if not config.RECORD_REQUESTS or not service:
        return
    try:
        _queue.put_nowait((service, request.method, request.path,
                           redact({k: v for k, v in request.query.items()}),
                           redact(request.body), response.status, redact(response.body)))
    except queue.Full:
        pass


def _writer():
    while True:
        row = _queue.get()
        try:
            db.execute("INSERT INTO recorded_requests (service, method, path, query, body,"
                       " status, response) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                       (row[0], row[1], row[2], db.jsonb(row[3]), db.jsonb(row[4]), row[5],
                        db.jsonb(row[6])))
        except Exception as exc:
            log("WARN", "could not record a request", error=type(exc).__name__)


def start():
    threading.Thread(target=_writer, daemon=True, name="recorder").start()
