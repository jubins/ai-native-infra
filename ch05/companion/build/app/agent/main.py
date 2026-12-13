"""The fulfillment agent (Listing 5.2).

Reads orders.address_correction_requested in its own consumer group, skips
work it already did, reads the current order, asks the model what the note
asks to change and publishes the result as an event. It changes nothing
itself: an address change still goes through the approved path.
"""
import logging
import signal
import sys

from common import bus, config, db, model

log = logging.getLogger("fulfillment-agent")
TOPIC = "orders.address_correction_requested"

PROMPT = """A customer left this delivery note on a confirmed order:
"{note}"

The order is still in the {lane} lane and has not been dispatched.
Say what delivery detail the customer wants changed. Answer with JSON only:
{{"field": "address_line" | "postcode" | "instructions" | "other",
  "new_value": "...", "confidence": "high" | "low"}}"""


def get_order(order_id, source):
    """Current state of the order. The full platform reads it through the orders
    MCP server; this build reads the source event and Orders' processing record."""
    event = bus.read_at(source)
    started = db.one("SELECT lane, started_at FROM processed_orders WHERE order_id = %s",
                     (str(order_id),))
    if event is None:
        return None
    return {**event.value, "lane": started["lane"] if started else "not started"}


def check_address(order, note):
    answer = model.ask_model(PROMPT.format(note=note, lane=order["lane"]),
                             job="fulfillment-agent", max_tokens=200, fallback=None)
    if not answer or answer.get("confidence") != "high":
        return {"ok": False, "reason": "needs_person", "proposal": answer}
    return {"ok": True, "proposal": answer}


def run():
    consumer = bus.consumer("fulfillment-agent", [TOPIC])
    producer = bus.producer()
    signal.signal(signal.SIGTERM, lambda *_: (consumer.close(), sys.exit(0)))
    log.info("fulfillment agent consuming %s", TOPIC)
    while True:
        msg = consumer.poll(1.0)
        if msg is None or msg.error():
            continue
        event = bus.to_event(msg)
        order_id, source = event.value["order_id"], event.value["source"]
        done = db.one("SELECT 1 FROM agent_handled WHERE order_id = %s AND source = %s",
                      (str(order_id), source))
        if done:                                                          # 5.2 #A
            consumer.commit(message=msg, asynchronous=False)
            continue
        order = get_order(order_id, source)                               # 5.2 #B
        result = (check_address(order, event.value["delivery_note"]) if order
                  else {"ok": False, "reason": "order_not_found"})
        result.update(order_id=order_id, source=source)
        topic = config.AGENT_RESULTS_TOPIC if result["ok"] else config.AGENT_FAILED_TOPIC
        bus.send(producer, topic, order_id, result)                       # 5.2 #C
        producer.flush(5)
        db.execute("INSERT INTO agent_handled (order_id, source) VALUES (%s,%s)"
                   " ON CONFLICT DO NOTHING", (str(order_id), source))
        consumer.commit(message=msg, asynchronous=False)
        log.info("order %s -> %s", order_id, topic)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    run()
