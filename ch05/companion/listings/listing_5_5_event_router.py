"""Listing 5.5 The event router.

The runnable version is ../build/app/router/main.py.
"""
from build_helpers import (Retry, audit, consumer, derive, enrich, kafka, model_work,  # noqa: F401
                           producer, route_tables, set_priority)


def run_event_router():
    for event in kafka.consumer(topic="orders.confirmed", group="event-router"):
        table   = route_tables.current()
        derived = derive(event, table) if model_work.enabled \
                  else Retry(topic="orders.notes.retry")                  #A
        level   = set_priority(event, derived)
        record  = enrich(event, derived, level)
        audit.write(event.position, derived, level, table.version)       #B
        if derived.topic:
            producer.send(derived.topic, key=event.order_id, value=record)
        consumer.commit(event)                                           #C

# #A Under load, model work is switched off first, as described under backpressure.
#    The rest of the loop runs as usual.
# #B The audit row is written before anything is published. If the write fails,
#    nothing is saved and the event is read again.
# #C The offset is saved after publishing. After a crash, the event is read again, and
#    readers skip duplicates.
