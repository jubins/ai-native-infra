"""The Orders replay job (listing 6.6). It contains no model.

It reads orders.reprocess_requested and decides by the Orders team's rules:
only a failed order, at most one replay per order, at most 20 replays an
hour, and none while the pool is still exhausted. A replay publishes the
order's original confirmation from orders.confirmed.dlq back to orders.confirmed.
"""
import json

import httpx
from confluent_kafka import Consumer, TopicPartition
from opentelemetry.trace import SpanKind

from common import bus, config, db, telemetry

tracer = telemetry.setup("orders-replay")
log = telemetry.log


def pool_healthy():
    try:
        h = httpx.get(f"{config.ORDERS_URL}/health", timeout=3).json()
        return h["waiting"] == 0 and h["available"] >= 2
    except Exception:
        return False


def replays_for(order_id):
    return db.one("SELECT count(*) AS n FROM replays WHERE order_id = %s AND outcome = 'replayed'",
                  (order_id,))["n"]


def replays_in_last_hour():
    return db.one("SELECT count(*) AS n FROM replays WHERE outcome = 'replayed'"
                  " AND at > now() - interval '1 hour'")["n"]


def replay_from_dlq(topic, order_id, producer):
    """Publish the newest dead-lettered confirmation of the order back to orders.confirmed."""
    c = Consumer({"bootstrap.servers": config.KAFKA_BOOTSTRAP, "group.id": "orders-replay-reader",
                  "enable.auto.commit": False})
    found = None
    try:
        for p in c.list_topics(topic, timeout=5).topics[topic].partitions:
            low, high = c.get_watermark_offsets(TopicPartition(topic, p), timeout=5)
            if high <= low:
                continue
            c.assign([TopicPartition(topic, p, low)])
            while True:
                m = c.poll(2)
                if m is None or m.error():
                    break
                if (m.key() or b"").decode() == order_id:
                    found = m
                if m.offset() >= high - 1:
                    break
    finally:
        c.close()
    if found is None:
        return False
    headers = [(k, v) for k, v in (found.headers() or []) if k != "failed.reason"]
    producer.produce(config.ORDERS_TOPIC, key=order_id, value=found.value(),
                     headers=headers + [("replay.of", f"{topic}/{found.partition()}/{found.offset()}".encode())])
    producer.flush(5)
    return True


def handle(request, producer):
    order = db.one("SELECT order_id, status FROM orders WHERE order_id = %s", (request["order_id"],))
    if order is None or order["status"] != "failed":                       # A
        outcome = "skipped_not_failed"
    elif replays_for(order["order_id"]) >= 1:                               # B
        outcome = "skipped_already_replayed"
    elif replays_in_last_hour() >= config.REPLAYS_PER_HOUR or not pool_healthy():   # C
        outcome = "skipped_limit_or_pool"
    else:
        outcome = "replayed" if replay_from_dlq(config.DLQ_TOPIC, order["order_id"], producer) \
            else "skipped_not_in_dlq"
    db.execute("INSERT INTO replays (order_id, candidate_id, outcome) VALUES (%s,%s,%s)",   # D
               (request["order_id"], request.get("candidate_id"), outcome))
    log.info("reprocess request for order %s from candidate %s: %s",
             request["order_id"], request.get("candidate_id"), outcome)
    return outcome


if __name__ == "__main__":
    c = bus.consumer("orders-replay", [config.REPROCESS_TOPIC])
    p = bus.producer()
    while True:
        m = c.poll(1.0)
        if m is None or m.error():
            continue
        with tracer.start_as_current_span(f"process {config.REPROCESS_TOPIC}", kind=SpanKind.CONSUMER,
                                          context=telemetry.context_from_kafka(m)):
            try:
                handle(json.loads(m.value()), p)
            except Exception as exc:
                log.exception("replay failed: %s", exc)
        c.commit(message=m, asynchronous=False)
