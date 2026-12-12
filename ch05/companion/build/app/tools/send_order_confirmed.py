"""Publish one order confirmation to orders.confirmed, exactly as Checkout would.

    python -m tools.send_order_confirmed 5521 --shipping-tier standard \
        --note "Wrong flat number on my account, it is 12B."

Prints the partition and offset the record landed on.
"""
import argparse
import datetime
import json

from common import bus, config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("order_id")
    ap.add_argument("--shipping-tier", default="standard", choices=["standard", "express"])
    ap.add_argument("--note", default="")
    ap.add_argument("--customer-id", default="c_8841")
    ap.add_argument("--total-cents", type=int, default=12900)
    ap.add_argument("--ship-region", default="us-west")
    args = ap.parse_args()

    value = {
        "order_id": args.order_id,
        "customer_id": args.customer_id,
        "total_cents": args.total_cents,
        "shipping_tier": args.shipping_tier,
        "ship_region": args.ship_region,
        "delivery_note": args.note,
        "confirmed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    result = {}

    def delivered(err, msg):
        result.update(error=str(err) if err else None,
                      partition=msg.partition(), offset=msg.offset())

    p = bus.producer()
    p.produce(config.SOURCE_TOPIC, key=args.order_id, value=json.dumps(value).encode(),
              on_delivery=delivered)
    p.flush(10)
    if result.get("error"):
        raise SystemExit(f"publish failed: {result['error']}")
    print(f"published order {args.order_id} to {config.SOURCE_TOPIC}"
          f" partition {result['partition']} offset {result['offset']}")


if __name__ == "__main__":
    main()
