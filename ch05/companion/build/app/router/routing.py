"""Per-event decisions on the event router: Listings 5.1 and 5.3 and section 5.4.2.

Nothing here can drop, hold past the deadline or reorder a source event.
Every function returns a decision; the loop in main.py acts on it.
"""
import collections
import re
import time
from dataclasses import dataclass, field

from common import config, model

RANK = {"normal": 0, "urgent": 1}


@dataclass
class Route:
    topics: list
    score: float
    margin: float
    priority: str = "normal"
    category: str = ""
    targets: list = field(default_factory=list)
    candidates: list = field(default_factory=list)
    kind: str = "route"


@dataclass
class NoRoute:
    reason: str
    score: float = 0.0
    margin: float = None
    candidates: list = field(default_factory=list)
    topics: list = field(default_factory=list)
    kind: str = "no_route"


@dataclass
class Retry:
    reason: str
    topic: str = config.RETRY_TOPIC
    topics: list = field(default_factory=list)
    kind: str = "retry"


def normalize(note):
    return re.sub(r"\s+", " ", note.strip().lower())


class DecisionCache:
    def __init__(self, ttl_s=config.CACHE_TTL_S):
        self._items, self._ttl = {}, ttl_s

    def get(self, key):
        hit = self._items.get(key)
        if hit and hit[1] > time.monotonic():
            return hit[0]
        return None

    def set(self, key, value):
        self._items[key] = (value, time.monotonic() + self._ttl)


decision_cache = DecisionCache()


def route_event(event, table, *, deadline=None, job="router"):
    """Listing 5.1: match a delivery note against the event types; derive, never redirect."""
    note = (event.value.get("delivery_note") or "").strip()
    if not note:
        return NoRoute(reason="no_note")
    key = (normalize(note), table.version)
    if (hit := decision_cache.get(key)) is not None:
        return hit
    if deadline is None:
        deadline = event.polled_at + config.MAX_HOLD_MS / 1000
    try:
        [vector] = model.embed([note], job=job, input_type="query",
                               timeout_ms=config.EMBED_TIMEOUT_MS,
                               retries=config.EMBED_RETRIES, deadline=deadline)
    except model.EmbeddingUnavailable:
        return Retry(reason="embedding_unavailable")
    best, runner_up = table.nearest(vector, k=2, kind="event_type")
    top_two = [{"id": m.entry.id, "score": round(m.score, 4)}
               for m in (best, runner_up) if m.entry is not None]
    if best.entry is None or best.score < config.THRESHOLD:
        decision = NoRoute(reason="below_threshold", score=round(best.score, 4),
                           margin=round(best.score - runner_up.score, 4), candidates=top_two)
    elif best.score - runner_up.score < config.MARGIN:
        decision = Route(
            topics=[config.REVIEW_TOPIC], score=round(best.score, 4),
            margin=round(best.score - runner_up.score, 4), category="needs_review",
            candidates=top_two,
        )
    else:
        decision = Route(
            topics=list(best.entry.topics), score=round(best.score, 4),
            margin=round(best.score - runner_up.score, 4),
            priority=best.entry.priority, category=best.entry.category,
            targets=list(best.entry.targets), candidates=top_two,
        )
    decision_cache.set(key, decision)
    return decision


class UrgentShare:
    """Share of urgent decisions over the last minute (the 10 percent cap)."""

    def __init__(self, window_s=config.HINT_WINDOW_S):
        self._window = window_s
        self._seen = collections.deque()

    def add(self, urgent):
        self._seen.append((time.monotonic(), urgent))

    def value(self):
        cutoff = time.monotonic() - self._window
        while self._seen and self._seen[0][0] < cutoff:
            self._seen.popleft()
        if len(self._seen) < config.HINT_CAP_MIN_EVENTS:
            return 0.0            # too few events in the window for a share to mean anything
        return sum(1 for _, u in self._seen if u) / len(self._seen)


urgent_share = UrgentShare()


def set_priority(event, decision):
    """Listing 5.3: the higher of a rule and a hint; hints are capped."""
    rule = "urgent" if event.value.get("shipping_tier") == "express" else "normal"
    hint = decision.priority if decision.kind == "route" else "normal"
    capped = hint == "urgent" and urgent_share.value() > config.HINT_CAP_SHARE
    if capped:
        hint = "normal"
    level = max(rule, hint, key=RANK.get)
    urgent_share.add(level == "urgent")
    if level == "urgent" and rule == "normal":
        why = f"hint:{decision.category}"
    elif level == "urgent":
        why = "rule:express"
    else:
        why = "rule:normal" + (" (hints capped)" if capped else "")
    return level, why


def enrich(event, decision, level, why, table_version, prior_orders=None):
    """Section 5.4.2: context goes on the derived event, never on the original."""
    return {
        "type": getattr(decision, "category", None),
        "source": event.position,
        "order_id": event.value.get("order_id"),
        "customer_id": event.value.get("customer_id"),
        "delivery_note": event.value.get("delivery_note"),
        "category": getattr(decision, "category", None),
        "targets": getattr(decision, "targets", []),
        "score": getattr(decision, "score", None),
        "margin": getattr(decision, "margin", None),
        "candidates": getattr(decision, "candidates", []),
        "priority": level,
        "reason": why,
        "prior_orders": prior_orders,
        "table_version": table_version,
        "embedding_model": config.EMBEDDING_MODEL,
    }
