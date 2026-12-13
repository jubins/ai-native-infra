"""Thin Kafka helpers over confluent-kafka. Values are JSON."""
import json
import time
from dataclasses import dataclass

from confluent_kafka import Consumer, Producer, TopicPartition

from . import config


@dataclass
class Event:
    topic: str
    partition: int
    offset: int
    key: str
    value: dict
    polled_at: float          # time.monotonic() when the event was polled

    @property
    def position(self):
        return f"{self.topic}/{self.partition}/{self.offset}"

    def __getattr__(self, name):           # event.delivery_note, event.order_id ...
        try:
            return self.__dict__["value"][name]
        except KeyError:
            raise AttributeError(name)


def producer():
    # Idempotence and acks=all are the producer defaults since Kafka 3.0.
    return Producer({"bootstrap.servers": config.KAFKA_BOOTSTRAP})


def send(prod, topic, key, value, headers=None):
    prod.produce(topic, key=str(key), value=json.dumps(value).encode(),
                 headers=[(k, str(v).encode()) for k, v in (headers or {}).items()])


def consumer(group, topics, **extra):
    conf = {
        "bootstrap.servers": config.KAFKA_BOOTSTRAP,
        "group.id": group,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
    }
    conf.update(extra)
    c = Consumer(conf)
    c.subscribe(list(topics))
    return c


def to_event(msg):
    return Event(
        topic=msg.topic(), partition=msg.partition(), offset=msg.offset(),
        key=(msg.key() or b"").decode(), value=json.loads(msg.value()),
        polled_at=time.monotonic(),
    )


def lag(c):
    """Total lag of a consumer over its assigned partitions."""
    total = 0
    for tp in c.assignment():
        low, high = c.get_watermark_offsets(tp, timeout=1, cached=False)
        committed = c.committed([tp], timeout=1)[0].offset
        start = committed if committed >= 0 else low
        total += max(0, high - start)
    return total


def read_at(position):
    """Read one record back by its topic/partition/offset position."""
    topic, partition, offset = position.rsplit("/", 2)
    c = Consumer({"bootstrap.servers": config.KAFKA_BOOTSTRAP, "group.id": "position-reader",
                  "enable.auto.commit": False})
    try:
        c.assign([TopicPartition(topic, int(partition), int(offset))])
        msg = c.poll(5)
        return to_event(msg) if msg is not None and not msg.error() else None
    finally:
        c.close()
