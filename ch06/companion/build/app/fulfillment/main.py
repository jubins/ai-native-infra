"""A stand-in for the fulfillment agent: reads each confirmation and calls
get_order on Orders. When the call fails it publishes fulfillment.failed.
It uses no model in this build; only its tool call matters here.
"""
import json
import time

import httpx
from opentelemetry import propagate
from opentelemetry.trace import SpanKind, Status, StatusCode

from common import bus, config, telemetry

tracer = telemetry.setup("fulfillment-agent")


def handle(msg, client, producer):
    event = bus.to_event(msg)
    order_id = str(event.value["order_id"])
    ctx = telemetry.context_from_kafka(msg)
    with tracer.start_as_current_span(f"process {config.ORDERS_TOPIC}", context=ctx,
                                      kind=SpanKind.CONSUMER,
                                      links=telemetry.link_from_kafka(msg)) as span:
        span.set_attribute("messaging.destination.name", msg.topic())
        span.set_attribute("order.id", order_id)
        time.sleep(1.0)       # Orders usually starts the order first
        with tracer.start_as_current_span("execute_tool get_order", kind=SpanKind.CLIENT) as tool:
            tool.set_attribute("gen_ai.operation.name", "execute_tool")
            tool.set_attribute("gen_ai.tool.name", "get_order")
            tool.set_attribute("order.id", order_id)
            headers = {}
            propagate.inject(headers)
            try:
                r = client.get(f"{config.ORDERS_URL}/orders/{order_id}", headers=headers, timeout=5.0)
                code = r.status_code
            except httpx.HTTPError:
                code = 504
            tool.set_attribute("http.response.status_code", code)
            if code == 200:
                return
            tool.set_status(Status(StatusCode.ERROR, f"get_order {code}"))
            tool.set_attribute("error.type", f"http_{code}")
        span.set_status(Status(StatusCode.ERROR, "get_order failed"))
        telemetry.error(f"get_order failed for order {order_id}: Orders returned {code}",
                        order_id=order_id)
        producer.produce(config.FULFILLMENT_FAILED_TOPIC, key=order_id,
                         value=json.dumps({"order_id": order_id, "reason": f"get_order_{code}",
                                           "source": event.position}).encode(),
                         headers=list(telemetry.inject_headers().items()))
        producer.flush(5)


if __name__ == "__main__":
    c = bus.consumer("fulfillment-agent", [config.ORDERS_TOPIC])
    client, producer = httpx.Client(), bus.producer()
    while True:
        m = c.poll(1.0)
        if m is None or m.error():
            continue
        try:
            handle(m, client, producer)
        except Exception as exc:
            telemetry.log.exception("handle failed: %s", exc)
        c.commit(message=m, asynchronous=False)
