"""The Orders consumer with lanes (Listing 5.4, simplified for the build).

It reads orders.confirmed.urgent first and takes one normal batch for every
four urgent ones. An order starts once: the second copy of an order already
started is skipped. When urgent lag passes L2 the normal lane pauses, for at
most the policy's pause cap; a paused partition stays assigned.
"""
import logging
import signal
import sys
import time

from common import bus, config, db

log = logging.getLogger("orders")


def policy():
    row = db.one("SELECT l2, max_pause_s, drain_ratio, batch_normal FROM load_policies"
                 " WHERE group_id = 'orders' ORDER BY version DESC LIMIT 1")
    return row or {"l2": 200, "max_pause_s": 30, "drain_ratio": 4, "batch_normal": 500}


def start_order(event, lane):
    """Process one confirmation. Returns False when the order already started."""
    row = db.one(
        "INSERT INTO processed_orders (order_id, lane, source) VALUES (%s,%s,%s)"
        " ON CONFLICT (order_id) DO NOTHING RETURNING order_id",
        (str(event.value["order_id"]), lane, event.position),
    )
    if row is None:
        log.info("order %s skipped on %s lane (already started)", event.value["order_id"], lane)
        return False
    log.info("order %s started from %s lane (%s)", event.value["order_id"], lane, event.position)
    return True


def drain(consumer, lane, max_records):
    msgs = consumer.consume(num_messages=max_records, timeout=0.5)
    for msg in msgs:
        if msg.error():
            continue
        start_order(bus.to_event(msg), lane)
    if msgs:
        consumer.commit(asynchronous=False)
    return len(msgs)


def run():
    urgent = bus.consumer("orders-urgent", [config.URGENT_TOPIC])
    normal = bus.consumer("orders", [config.SOURCE_TOPIC])     # the group Orders always had
    signal.signal(signal.SIGTERM, lambda *_: (urgent.close(), normal.close(), sys.exit(0)))
    paused_since = None
    urgent_batches = 0
    while True:
        p = policy()
        urgent_lag = bus.lag(urgent) if urgent.assignment() else 0
        if urgent_lag > p["l2"] and (paused_since is None
                                     or time.monotonic() - paused_since < p["max_pause_s"]):
            if paused_since is None and normal.assignment():
                normal.pause(normal.assignment())
                paused_since = time.monotonic()
                log.warning("normal lane paused (urgent lag %s > L2 %s)", urgent_lag, p["l2"])
        elif paused_since is not None:
            normal.resume(normal.assignment())
            paused_since = None
            log.info("normal lane resumed")
        got = drain(urgent, "urgent", 100)
        urgent_batches += 1 if got else 0
        if not got or urgent_batches >= p["drain_ratio"]:
            urgent_batches = 0
            if paused_since is None:
                drain(normal, "normal", p["batch_normal"])
            else:
                normal.poll(0)     # keep the group membership alive while paused


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    run()
