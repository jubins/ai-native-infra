"""Listing 6.6 The Orders replay job.

The chapter's listing as Python. The runnable version is
../build/app/replay/main.py. It contains no model.
"""
from build_helpers import kafka, orders_db, pool_healthy, replay_from_dlq, replays  # noqa: F401


def run():
    consumer = kafka.consumer(topic="orders.reprocess_requested", group="orders-replay")
    for request in consumer:
        order = orders_db.get(request.order_id)
        if order.status != "failed":                                     #A
            outcome = "skipped_not_failed"
        elif replays.count(order.id) >= 1:                               #B
            outcome = "skipped_already_replayed"
        elif replays.in_last_hour() >= 20 or not pool_healthy():         #C
            outcome = "skipped_limit_or_pool"
        else:
            replay_from_dlq("orders.confirmed.dlq", order.id)
            outcome = "replayed"
        replays.record(order.id, request.candidate_id, outcome)          #D
        consumer.commit(request)

# #A An order that finished while the agent was investigating needs nothing.
# #B One replay per order. A second failure goes to a person.
# #C At most 20 replays an hour, and none while the pool is still exhausted.
# #D The agent reads this table to record whether its request worked.
