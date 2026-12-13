"""The event router: Listing 5.5.

One consumer loop in its own group on orders.confirmed. It publishes derived
events and never writes to orders.confirmed. It writes the audit row before it
publishes anything and saves the offset only after publishing.
"""
import logging
import signal
import sys
import time

import redis

from common import bus, config, db
from common.table import CurrentTable
from router.routing import Retry, enrich, route_event, set_priority

log = logging.getLogger("event-router")


class ModelWork:
    """Section 5.5.1: model work switches off while router lag is above L1."""

    def __init__(self, consumer, check_every_s=2):
        self.enabled = True
        self._c, self._every, self._checked = consumer, check_every_s, 0.0

    def refresh(self):
        if time.monotonic() - self._checked < self._every:
            return
        self._checked = time.monotonic()
        row = db.one("SELECT l1 FROM load_policies WHERE group_id = 'event-router'"
                     " ORDER BY version DESC LIMIT 1")
        l1 = row["l1"] if row else 5000
        lag = bus.lag(self._c)
        was, self.enabled = self.enabled, lag < l1
        if was != self.enabled:
            log.warning("model work %s (lag=%s, L1=%s)",
                        "resumed" if self.enabled else "shed", lag, l1)


class PriorOrders:
    """One Redis lookup with a 5 ms timeout; a timeout leaves the field null."""

    def __init__(self):
        self._r = redis.Redis.from_url(config.REDIS_URL,
                                       socket_timeout=config.REDIS_TIMEOUT_MS / 1000,
                                       socket_connect_timeout=0.5)

    def lookup_and_count(self, customer_id):
        if not customer_id:
            return None
        key = f"prior_orders:{customer_id}"
        try:
            prior = int(self._r.get(key) or 0)
        except redis.RedisError:
            prior = None
        try:
            self._r.incr(key)
        except redis.RedisError:
            pass
        return prior


def audit_write(event, decision, level, why, version):
    db.execute(
        "INSERT INTO routing_audit (order_id, source, kind, topics, category, score,"
        " margin, priority, why, reason, candidates, table_version)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            event.value.get("order_id"), event.position, decision.kind,
            list(decision.topics) + ([decision.topic] if decision.kind == "retry" else []),
            getattr(decision, "category", None), getattr(decision, "score", None),
            getattr(decision, "margin", None), level, why,
            getattr(decision, "reason", None), db.jsonb(getattr(decision, "candidates", [])),
            version,
        ),
    )


def run():
    consumer = bus.consumer("event-router", [config.SOURCE_TOPIC])
    signal.signal(signal.SIGTERM, lambda *_: (consumer.close(), sys.exit(0)))  # leave the group cleanly
    producer = bus.producer()
    tables, model_work, prior = CurrentTable(), None, PriorOrders()
    log.info("event-router consuming %s", config.SOURCE_TOPIC)
    while True:
        msg = consumer.poll(1.0)
        if model_work is None and consumer.assignment():
            model_work = ModelWork(consumer)
        if model_work:
            model_work.refresh()
        if msg is None:
            continue
        if msg.error():
            log.error("kafka: %s", msg.error())
            continue
        event = bus.to_event(msg)
        table = tables.current()
        if table is None:
            decision = Retry(reason="no_route_table")
        elif model_work is None or model_work.enabled:
            decision = route_event(event, table)
        else:
            decision = Retry(reason="shed")                                   # 5.5 #A
        level, why = set_priority(event, decision)
        notice = enrich(event, decision, level, why, table and table.version,
                        prior.lookup_and_count(event.value.get("customer_id")))  # 5.4.2
        audit_write(event, decision, level, why, table and table.version)     # 5.5 #B
        if getattr(decision, "reason", None) == "below_threshold":
            db.execute("INSERT INTO unrouted_notes (note, source) VALUES (%s,%s)",
                       (event.value.get("delivery_note"), event.position))  # refresher input
        if level == "urgent":                                                 # 5.3 #C
            bus.send(producer, config.URGENT_TOPIC, event.value["order_id"], event.value,
                     headers={"source": event.position})
        for topic in decision.topics:
            bus.send(producer, topic, event.value["order_id"], notice)
        if decision.kind == "retry":
            bus.send(producer, config.RETRY_TOPIC, event.value["order_id"],
                     {"source": event.position, "reason": decision.reason})   # 5.1 #C
        producer.flush(5)
        consumer.commit(message=msg, asynchronous=False)                      # 5.5 #C
        log.info("order %s -> %s %s level=%s (%s)", event.value.get("order_id"),
                 decision.kind, decision.topics, level, why)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    run()
