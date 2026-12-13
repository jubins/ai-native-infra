"""Listing 5.2 An agent that consumes a derived event.

The runnable version is ../build/app/agent/main.py.
"""
from build_helpers import (agent, consumer, handled, kafka, mcp, producer)  # noqa: F401


def run_fulfillment_agent():
    for event in kafka.consumer(topic="orders.address_correction_requested",
                                group="fulfillment-agent"):
        if handled.contains(event.order_id, event.source):                #A
            consumer.commit(event); continue
        order = mcp.call("orders", "get_order", event.order_id)          #B
        result = agent.check_address(order, event.delivery_note)
        topic = "fulfillment.results" if result.ok else "fulfillment.failed"
        producer.send(topic, key=event.order_id, value=result)           #C
        handled.add(event.order_id, event.source)
        consumer.commit(event)

# #A Kafka delivers at least once. Without this check, a restart could repeat the
#    agent's work.
# #B The orders MCP server is the standard adapter the gateway uses to call Orders.
#    The derived event is a pointer, and the order may have changed since.
# #C A result is an event that anyone can read. A failure goes to a topic that a
#    person reviews.
