"""Publish one request to orders.reprocess_requested by hand, as the agent would.
Used by the smoke test to exercise the replay job without a model."""
import argparse

from common import bus, config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("order_id")
    ap.add_argument("--candidate-id", type=int, default=None)
    a = ap.parse_args()
    p = bus.producer()
    bus.send(p, config.REPROCESS_TOPIC, a.order_id,
             {"order_id": a.order_id, "candidate_id": a.candidate_id, "reason": "manual"})
    p.flush(10)
    print(f"requested reprocessing of order {a.order_id}")


if __name__ == "__main__":
    main()
