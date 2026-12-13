"""The Orders service: an HTTP API on /orders/{id} and the orders.confirmed consumer.

Both draw from one Postgres connection pool of 20. A confirmation that cannot
get a connection after three attempts goes to orders.confirmed.dlq and the
order is marked failed, through a separate bookkeeping connection.
/admin/hold opens long transactions to exhaust the pool (listing 6.7, #A).
"""
import json
import threading
import time

import psycopg
from opentelemetry import propagate, trace
from opentelemetry.trace import SpanKind, Status, StatusCode
from psycopg_pool import ConnectionPool, PoolTimeout

from common import bus, config, telemetry
from common.http import serve

tracer = telemetry.setup("orders")
log = telemetry.log
pool = ConnectionPool(config.DATABASE_URL, min_size=config.POOL_SIZE, max_size=config.POOL_SIZE,
                      timeout=config.POOL_TIMEOUT_S, open=True)
_book = threading.local()
requests_total = telemetry.meter().create_counter("http_requests_total")


def bookkeeping():
    c = getattr(_book, "c", None)
    if c is None or c.closed:
        c = psycopg.connect(config.DATABASE_URL, autocommit=True)
        _book.c = c
    return c


def _pool_gauges(_options):
    s = pool.get_stats()
    size = s.get("pool_size", config.POOL_SIZE)
    in_use = size - s.get("pool_available", 0)
    from opentelemetry.metrics import Observation
    return [Observation(in_use, {"service": "orders"})]


def _pool_waiting(_options):
    from opentelemetry.metrics import Observation
    return [Observation(pool.get_stats().get("requests_waiting", 0), {"service": "orders"})]


telemetry.meter().create_observable_gauge("orders_pool_in_use", callbacks=[_pool_gauges],
                                          description="Connections checked out of the pool")
telemetry.meter().create_observable_gauge("orders_pool_waiting", callbacks=[_pool_waiting],
                                          description="Requests waiting for a connection")


# ---------------------------------------------------------------- HTTP API

def get_order(path, query, body, headers):
    order_id = path.rsplit("/", 1)[-1]
    ctx = propagate.extract(dict(headers.items()))
    with tracer.start_as_current_span("GET /orders/{id}", context=ctx, kind=SpanKind.SERVER) as span:
        span.set_attribute("http.route", "/orders/{id}")
        span.set_attribute("order.id", order_id)
        try:
            with pool.connection() as c:
                with tracer.start_as_current_span("SELECT orders", kind=SpanKind.CLIENT) as db:
                    db.set_attribute("db.system.name", "postgresql")
                    row = c.execute("SELECT order_id, status, shipping_tier FROM orders"
                                    " WHERE order_id = %s", (order_id,)).fetchone()
        except PoolTimeout:
            span.set_status(Status(StatusCode.ERROR, "pool timeout"))
            span.set_attribute("error.type", "PoolTimeout")
            telemetry.error(f"connection pool exhausted: no connection after "
                            f"{config.POOL_TIMEOUT_S}s for GET /orders/{order_id}", order_id=order_id)
            return _done(span, 503, {"error": "database connection unavailable"})
        if row is None:
            return _done(span, 404, {"error": "no such order"})
        return _done(span, 200, {"order_id": row[0], "status": row[1], "shipping_tier": row[2]})


def _done(span, code, payload):
    span.set_attribute("http.response.status_code", code)
    requests_total.add(1, {"service": "orders", "route": "/orders/*", "code": str(code)})
    return code, payload


def health(path, query, body, headers):
    s = pool.get_stats()
    return 200, {"pool_size": s.get("pool_size"), "available": s.get("pool_available"),
                 "waiting": s.get("requests_waiting", 0)}


def hold(path, query, body, headers):
    """Open n long transactions against the pool (exhaust_orders_pool.sh)."""
    n = int(query.get("n", ["25"])[0])
    seconds = float(query.get("seconds", ["75"])[0])
    result = {"held": 0, "timed_out": 0}
    lock = threading.Lock()

    def one(i):
        with tracer.start_as_current_span("hold transaction", kind=SpanKind.INTERNAL) as span:
            span.set_attribute("app.hold.index", i)
            try:
                with pool.connection(timeout=config.POOL_TIMEOUT_S) as c:
                    with lock:
                        result["held"] += 1
                    c.execute("SELECT pg_sleep(%s)", (seconds,))
            except PoolTimeout:
                with lock:
                    result["timed_out"] += 1
                span.set_status(Status(StatusCode.ERROR, "pool timeout"))
                telemetry.error(f"connection pool exhausted: no connection after "
                                f"{config.POOL_TIMEOUT_S}s for a reporting transaction")

    for i in range(n):
        threading.Thread(target=one, args=(i,), daemon=True).start()
    time.sleep(config.POOL_TIMEOUT_S + 1)
    return 200, result


# ---------------------------------------------------------------- consumer

def start_order(msg):
    event = bus.to_event(msg)
    order_id = str(event.value["order_id"])
    ctx = telemetry.context_from_kafka(msg)
    with tracer.start_as_current_span(f"process {config.ORDERS_TOPIC}", context=ctx,
                                      kind=SpanKind.CONSUMER,
                                      links=telemetry.link_from_kafka(msg)) as span:
        span.set_attribute("messaging.system", "kafka")
        span.set_attribute("messaging.destination.name", msg.topic())
        span.set_attribute("messaging.destination.partition.id", str(msg.partition()))
        span.set_attribute("messaging.kafka.offset", msg.offset())
        span.set_attribute("order.id", order_id)
        span.set_attribute("shipping.tier", event.value.get("shipping_tier", ""))
        trace_id, _ = telemetry.current_ids()
        done = bookkeeping().execute("SELECT status FROM orders WHERE order_id = %s",
                                     (order_id,)).fetchone()
        if done and done[0] == "confirmed":
            log.info("order %s skipped (already started)", order_id)
            return
        for attempt in range(1, config.ORDER_ATTEMPTS + 1):
            try:
                with pool.connection() as c:
                    c.execute(
                        "INSERT INTO orders (order_id, status, shipping_tier, source, trace_id, attempts)"
                        " VALUES (%s,'confirmed',%s,%s,%s,%s) ON CONFLICT (order_id) DO UPDATE"
                        " SET status='confirmed', attempts=orders.attempts+EXCLUDED.attempts,"
                        " updated_at=now()",
                        (order_id, event.value.get("shipping_tier"), event.position, trace_id, attempt))
                log.info("order %s started (%s, attempt %s)", order_id, event.position, attempt)
                return
            except PoolTimeout:
                telemetry.error(f"connection pool exhausted: no connection after "
                                f"{config.POOL_TIMEOUT_S}s for order {order_id} "
                                f"(attempt {attempt} of {config.ORDER_ATTEMPTS})", order_id=order_id)
        span.set_status(Status(StatusCode.ERROR, "moved to dead-letter topic"))
        span.set_attribute("error.type", "PoolTimeout")
        producer.produce(config.DLQ_TOPIC, key=order_id, value=msg.value(),
                         headers=list(msg.headers() or []) + [("failed.reason", b"pool_timeout")])
        producer.flush(5)
        bookkeeping().execute(
            "INSERT INTO orders (order_id, status, shipping_tier, source, trace_id, attempts)"
            " VALUES (%s,'failed',%s,%s,%s,%s) ON CONFLICT (order_id) DO UPDATE"
            " SET status='failed', attempts=orders.attempts+EXCLUDED.attempts, updated_at=now()",
            (order_id, event.value.get("shipping_tier"), event.position, trace_id,
             config.ORDER_ATTEMPTS))
        telemetry.error(f"order {order_id} moved to {config.DLQ_TOPIC} after "
                        f"{config.ORDER_ATTEMPTS} attempts", order_id=order_id)


def consume():
    c = bus.consumer("orders", [config.ORDERS_TOPIC])
    while True:
        msg = c.poll(1.0)
        if msg is None or msg.error():
            continue
        try:
            start_order(msg)
        except Exception as exc:
            log.exception("consumer error: %s", exc)
        c.commit(message=msg, asynchronous=False)


producer = bus.producer()

if __name__ == "__main__":
    threading.Thread(target=consume, daemon=True).start()
    serve(8080, {("GET", "/orders/"): get_order, ("GET", "/health"): health,
                 ("POST", "/admin/hold"): hold})
