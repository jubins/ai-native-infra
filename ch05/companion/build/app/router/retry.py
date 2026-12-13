"""Second pass over route.retry (section 5.3.1 and Listing 5.7, #D).

A retry message carries only the source position. This worker reads the note
back from orders.confirmed, matches it again with a longer timeout and, on a
match, publishes the notification. Priority is not raised on this pass: by now
Orders has already processed the event in offset order.
"""
import logging
import signal
import sys
import time

from common import bus, config
from common.table import CurrentTable
from router.main import audit_write
from router.routing import enrich, route_event

log = logging.getLogger("route-retry")
RETRY_DELAY_S = 30
RETRY_TIMEOUT_MS = 2000


def run():
    consumer = bus.consumer("route-retry", [config.RETRY_TOPIC])
    signal.signal(signal.SIGTERM, lambda *_: (consumer.close(), sys.exit(0)))  # leave the group cleanly
    producer = bus.producer()
    tables = CurrentTable()
    while True:
        msg = consumer.poll(1.0)
        if msg is None or msg.error():
            continue
        item = bus.to_event(msg)
        wait = RETRY_DELAY_S - (time.time() - msg.timestamp()[1] / 1000)
        if wait > 0:
            time.sleep(min(wait, RETRY_DELAY_S))
        event = bus.read_at(item.value["source"])
        table = tables.current()
        if event is None or table is None:
            consumer.commit(message=msg, asynchronous=False)
            continue
        config.EMBED_TIMEOUT_MS = RETRY_TIMEOUT_MS
        decision = route_event(event, table, deadline=time.monotonic() + 10, job="route-retry")
        if decision.kind == "route":
            notice = enrich(event, decision, "normal", "retry", table.version)
            audit_write(event, decision, "normal", "retry", table.version)
            for topic in decision.topics:
                bus.send(producer, topic, event.value["order_id"], notice)
            producer.flush(5)
        elif decision.kind == "no_route":
            audit_write(event, decision, "normal", "retry", table.version)
        # A second failure leaves the audit row from the first pass as the record.
        consumer.commit(message=msg, asynchronous=False)
        log.info("retry %s -> %s", item.value["source"], decision.kind)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    run()
