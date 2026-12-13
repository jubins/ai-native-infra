"""Publish one confirmation to orders.confirmed exactly as Checkout would,
with a traceparent header so the trace follows the order (listing 6.7, #B)."""
import argparse
import datetime
import json

from opentelemetry import trace
from opentelemetry.trace import SpanKind

from common import bus, config, telemetry


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("order_id")
    ap.add_argument("--shipping-tier", default="standard", choices=["standard", "express"])
    ap.add_argument("--note", default="")
    args = ap.parse_args()
    tracer = telemetry.setup("checkout")
    value = {"order_id": args.order_id, "customer_id": "c_8841", "total_cents": 12900,
             "shipping_tier": args.shipping_tier, "delivery_note": args.note,
             "confirmed_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    result = {}
    with tracer.start_as_current_span(f"send {config.ORDERS_TOPIC}", kind=SpanKind.PRODUCER) as span:
        span.set_attribute("messaging.system", "kafka")
        span.set_attribute("messaging.destination.name", config.ORDERS_TOPIC)
        span.set_attribute("order.id", args.order_id)
        p = bus.producer()
        p.produce(config.ORDERS_TOPIC, key=args.order_id, value=json.dumps(value).encode(),
                  headers=list(telemetry.inject_headers().items()),
                  on_delivery=lambda err, msg: result.update(err=err, p=msg.partition(), o=msg.offset()))
        p.flush(10)
        trace_id, _ = telemetry.current_ids()
    trace.get_tracer_provider().shutdown()
    if result.get("err"):
        raise SystemExit(f"publish failed: {result['err']}")
    print(f"published order {args.order_id} to {config.ORDERS_TOPIC} partition {result['p']}"
          f" offset {result['o']} trace {trace_id}")


if __name__ == "__main__":
    main()
