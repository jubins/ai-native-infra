"""Semantic routing on /agent/query: Listings 4.1 and 4.3, and Table 4.2.

Nothing in this module calls a language model. The one call that leaves the
gateway is the embedding of the request text, with a 40 ms budget.
"""
import logging
import math
import re
import time
from dataclasses import dataclass, field

from common import config, model

log = logging.getLogger("gateway.routing")

ROUTABLE_KINDS = ("service",)   # services and joint entries; tools and skills serve other lookups


# ---------------------------------------------------------------- the route table

@dataclass
class Entry:
    id: str
    kind: str
    targets: list
    description: str
    vector: list = field(repr=False)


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
    """One published version, held in memory. No database call on the request path."""

    def __init__(self, version, entries, embedding_model, threshold=None, margin=None,
                 published_at=None):
        self.version = version
        self.entries = entries
        self.embedding_model = embedding_model
        self.threshold = threshold
        self.margin = margin
        self.published_at = published_at

    def nearest(self, vector, k=2):
        scored = [Match(e, cosine(vector, e.vector)) for e in self.entries
                  if e.kind in ROUTABLE_KINDS and e.vector]
        scored.sort(key=lambda m: m.score, reverse=True)
        while len(scored) < k:
            scored.append(NO_MATCH)
        return scored[:k]

    @staticmethod
    def from_row(row):
        entries = [Entry(e["id"], e["kind"], e["targets"], e["description"], e.get("vector", []))
                   for e in row["entries"]]
        return RouteTable(row["version"], entries, row["embedding_model"], row.get("threshold"),
                          row.get("margin"), row.get("published_at"))


# ---------------------------------------------------------------- decisions

@dataclass
class Decision:
    kind: str                       # route | fallback | clarify
    targets: list = field(default_factory=list)
    score: float = None
    margin: float = None
    reason: str = None
    options: list = field(default_factory=list)

    def body(self):
        out = {"kind": self.kind}
        if self.kind == "route":
            out.update(targets=self.targets, score=round(self.score, 4))
        elif self.kind == "clarify":
            out.update(question="Which of these did you mean?",
                       options=[{"id": o["id"], "description": o["description"]}
                                for o in self.options])
        else:
            out.update(reason=self.reason,
                       question="I could not tell which service this is about. "
                                "Could you say whether it concerns an order, a payment "
                                "or a product?",
                       path_routes=["/orders/{order_id}", "/products?q=", "/checkout/..."])
        return out


def Route(targets, score, margin):
    return Decision("route", targets=list(targets), score=score, margin=margin)


def Fallback(reason, score=None):
    return Decision("fallback", reason=reason, score=score)


def Clarify(options, score, margin):
    return Decision("clarify", reason="within_margin", score=score, margin=margin,
                    options=[{"id": m.entry.id, "description": m.entry.description,
                              "targets": m.entry.targets} for m in options])


# ---------------------------------------------------------------- circuit breaker

class Breaker:
    """Repeated embedding failures open the breaker; the step is skipped for 30 s."""

    def __init__(self, failures=None, open_s=None, page_after_s=None, clock=time.monotonic):
        self.limit = failures or config.BREAKER_FAILURES
        self.open_s = open_s or config.BREAKER_OPEN_S
        self.page_after_s = page_after_s or config.BREAKER_PAGE_AFTER_S
        self.clock = clock
        self.failures = 0
        self.open_until = 0.0
        self.failing_since = None
        self.paged = False

    def is_open(self):
        return self.clock() < self.open_until

    def success(self):
        self.failures = 0
        self.failing_since = None
        self.paged = False

    def failure(self):
        now = self.clock()
        self.failures += 1
        if self.failing_since is None:
            self.failing_since = now
        if self.failures >= self.limit:
            self.open_until = now + self.open_s
            self.failures = 0
            log.warning("ALERT embedding circuit open for %ss", self.open_s)
        if not self.paged and now - self.failing_since >= self.page_after_s:
            self.paged = True
            log.error("PAGE platform on-call: embedding provider failing for %ss",
                      int(now - self.failing_since))


breaker = Breaker()


# ---------------------------------------------------------------- Listing 4.1

def match(request_text, table, timings=None, embedder=None):
    timings = timings if timings is not None else {}
    threshold = config.THRESHOLD
    margin = config.MARGIN
    if table is None:
        return Fallback(reason="no_route_table")
    if table.embedding_model != config.EMBEDDING_MODEL:
        # Scores from two embedding models are not comparable (section 4.3.3, NOTE).
        return Fallback(reason="embedding_model_mismatch")
    if breaker.is_open():
        return Fallback(reason="circuit_open")

    started = time.perf_counter()
    try:
        vector = (embedder or _embed_query)(request_text)
        breaker.success()
    except model.EmbeddingUnavailable:
        vector = None
        breaker.failure()
    timings["embed_ms"] = (time.perf_counter() - started) * 1000
    if vector is None:
        return Fallback(reason="embedding_timeout")

    started = time.perf_counter()
    best, runner_up = table.nearest(vector, k=2)
    timings["nearest_ms"] = (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    try:
        if best.score < threshold:
            return Fallback(reason="below_threshold", score=best.score)
        gap = best.score - runner_up.score
        if gap < margin:
            return Clarify(options=[best, runner_up], score=best.score, margin=gap)
        return Route(targets=best.entry.targets, score=best.score, margin=gap)
    finally:
        timings["check_ms"] = (time.perf_counter() - started) * 1000


def _embed_query(text):
    return model.embed([text], job="gateway", input_type="query",
                       timeout_ms=config.EMBED_TIMEOUT_MS)[0]


# ---------------------------------------------------------------- Listing 4.3

def normalize(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip()


class DecisionCache:
    """Routing decisions only, never response bodies. In process memory, so a
    restarted gateway starts empty (section 4.7.5 relies on this)."""

    def __init__(self, clock=time.monotonic):
        self._items = {}
        self.clock = clock

    def get(self, key):
        item = self._items.get(key)
        if item is None:
            return None
        decision, expires = item
        if self.clock() > expires:
            self._items.pop(key, None)
            return None
        return decision

    def set(self, key, decision, ttl):
        self._items[key] = (decision, self.clock() + ttl)


decision_cache = DecisionCache()


def cached_route(tenant, text, table, timings=None, embedder=None):
    timings = timings if timings is not None else {}
    started = time.perf_counter()
    normalized = normalize(text)
    timings["normalize_ms"] = (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    key = (tenant, normalized, table.version if table else None)
    hit = decision_cache.get(key)
    timings["cache_ms"] = (time.perf_counter() - started) * 1000
    if hit is not None:
        timings["cache_hit"] = True
        return hit
    timings["cache_hit"] = False
    decision = match(text, table, timings, embedder)
    if decision.kind == "route":
        decision_cache.set(key, decision, ttl=config.DECISION_CACHE_TTL_S)
    return decision
