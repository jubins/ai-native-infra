"""The route table the router matches notes against (section 5.3.2).

The refresher job publishes a numbered version to Postgres. The router holds
the current version in memory and reloads it when a newer one appears.
"""
import math
import time
from dataclasses import dataclass, field

from . import db


@dataclass
class Entry:
    id: str
    kind: str
    targets: list
    topics: list
    priority: str
    category: str
    vectors: list = field(repr=False)


@dataclass
class Match:
    entry: Entry
    score: float


NO_MATCH = Match(entry=None, score=0.0)


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class RouteTable:
    def __init__(self, version, entries, embedding_model=None):
        self.version = version
        self.entries = entries
        self.embedding_model = embedding_model

    def nearest(self, vector, k=2, kind="event_type"):
        """Best k entries of one kind. An entry scores as its closest vector."""
        scored = []
        for e in self.entries:
            if e.kind != kind or not e.vectors:
                continue
            scored.append(Match(e, max(cosine(vector, v) for v in e.vectors)))
        scored.sort(key=lambda m: m.score, reverse=True)
        while len(scored) < k:
            scored.append(NO_MATCH)
        return scored[:k]

    @staticmethod
    def from_row(row):
        entries = [
            Entry(
                id=e["id"], kind=e["kind"], targets=e.get("targets", []),
                topics=e.get("topics", []), priority=e.get("priority", "normal"),
                category=e.get("category", e["id"]), vectors=e.get("vectors", []),
            )
            for e in row["entries"]
        ]
        return RouteTable(row["version"], entries, row.get("embedding_model"))


class CurrentTable:
    """Holds the newest published version, checking for a new one every few seconds."""

    def __init__(self, check_every_s=5):
        self._table = None
        self._checked = 0.0
        self._every = check_every_s

    def current(self):
        now = time.monotonic()
        if self._table is None or now - self._checked > self._every:
            self._checked = now
            row = db.one("SELECT version, entries, embedding_model FROM route_tables"
                         " ORDER BY version DESC LIMIT 1")
            if row and (self._table is None or row["version"] != self._table.version):
                self._table = RouteTable.from_row(row)
        return self._table
