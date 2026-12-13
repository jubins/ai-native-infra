"""Run one agent call through the gateway (Listing 3.8).

    python -m client.main search_catalog q=a --goal "warm wool jacket"

The client reads the catalog contract from the gateway, sends the call, and
on a validation_error asks fix() once to correct the field named in the error
(by model if a key is set, otherwise from --goal), then stops.
"""
import argparse
import json
import sys

from .agent_client import Client, model_fix


def main(argv=None):
    ap = argparse.ArgumentParser(prog="agent_call")
    ap.add_argument("operation")
    ap.add_argument("args", nargs="*", help="name=value")
    ap.add_argument("--goal", default="", help="what the agent is trying to do")
    ap.add_argument("--key", default=None, help="idempotency key for writes")
    a = ap.parse_args(argv)
    args = dict(kv.split("=", 1) for kv in a.args)
    client = Client(fix=model_fix(a.operation, a.goal))
    print(f"call {a.operation} {args}")
    result = client.call(a.operation, args, key=a.key)
    print(json.dumps(result, indent=2))
    return 1 if isinstance(result, dict) and result.get("escalated") else 0


if __name__ == "__main__":
    sys.exit(main())
