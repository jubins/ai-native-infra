"""JSON logs to stdout.

Checkout and Orders run unchanged from chapter 2 and import log and new_trace
from here. Chapter 3 has no Kafka in its stack, so this version only prints.
"""
import json
import os
import uuid
from datetime import datetime, timezone

SERVICE = os.getenv("SERVICE_NAME", "service")


def new_trace():
    return uuid.uuid4().hex


def log(level, msg, **fields):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(json.dumps({"ts": ts, "level": level, "service": SERVICE, "msg": msg, **fields},
                     default=str), flush=True)
