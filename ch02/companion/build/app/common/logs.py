"""JSON logs to stdout, and every ERROR line to the logs.errors topic.

Section 2.7.2: each service writes JSON logs to stdout and publishes every
ERROR line to logs.errors. The line on the topic is the plain text form the
chapter shows:

  2026-11-05T10:15:01Z orders-pod-a12 ERROR <message> trace=<id> waiting=143

Publishing is fire-and-forget: logging never blocks or breaks a request.
"""
import json
import os
import random
import string
import uuid
from datetime import datetime, timezone

SERVICE = os.getenv("SERVICE_NAME", "service")
POD = f"{SERVICE}-pod-" + (os.getenv("POD_SUFFIX") or (
    random.choice(string.ascii_lowercase) + "".join(random.choices(string.digits, k=2))))
TOPIC = "logs.errors"

_producer = None


def _get_producer():
    global _producer
    if _producer is None:
        try:
            from confluent_kafka import Producer
            _producer = Producer({"bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP", "kafka:9092"),
                                  "linger.ms": 5, "queue.buffering.max.messages": 100000})
        except Exception as exc:
            print(json.dumps({"level": "WARN", "msg": f"no kafka producer: {exc}"}), flush=True)
            _producer = False
    return _producer or None


def new_trace():
    return uuid.uuid4().hex                 # 32 hexadecimal characters


def log(level, msg, **fields):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(json.dumps({"ts": ts, "level": level, "service": SERVICE, "pod": POD,
                      "msg": msg, **fields}), flush=True)
    if level != "ERROR":
        return
    line = f"{ts} {POD} ERROR {msg}" + "".join(f" {k}={v}" for k, v in fields.items())
    producer = _get_producer()
    if producer is None:
        return
    try:
        producer.produce(TOPIC, key=SERVICE.encode(), value=line.encode())
        producer.poll(0)
    except Exception:
        pass


def flush():
    producer = _get_producer()
    if producer is not None:
        producer.flush(5)
