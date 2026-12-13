"""Listing 5.3 A priority that a derived event can raise and never lower.

The runnable version is ../build/app/router/routing.py.
"""
from datetime import timedelta

from build_helpers import (producer, urgent_share)  # noqa: F401


def set_priority(event, derived):
    rule = "urgent" if event.shipping_tier == "express" else "normal"
    hint = derived.priority if derived else "normal"
    if urgent_share(last=timedelta(minutes=1), min_events=20) > 0.10:  #A
        hint = "normal"
    level = max(rule, hint)                                           #B
    if level == "urgent":
        producer.send("orders.confirmed.urgent", key=event.order_id,
                      value=event)                                    #C
    return level

# #A If more than one order in ten is being raised, hints stop counting. A badly
#    written event type cannot fill the urgent lane.
# #B The rule sets the floor. A hint can only lift a normal order.
# #C The original stays on its topic and in its place. Orders reads this copy first.
