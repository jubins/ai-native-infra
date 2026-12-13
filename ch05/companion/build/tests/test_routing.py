"""Unit tests for the per-event decisions. No Kafka, Postgres or API key needed.

    cd ch05/companion/build && EMBEDDING_PROVIDER=fake python -m pytest tests -q
"""
import os
import sys
import time

import pytest

os.environ.setdefault("EMBEDDING_PROVIDER", "fake")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from common import config, model                       # noqa: E402
from common.bus import Event                           # noqa: E402
from common.table import Entry, RouteTable             # noqa: E402
from refresher.main import validate                  # noqa: E402
from router import routing                             # noqa: E402

REGISTRY = os.path.join(os.path.dirname(__file__), "..", "registry")


@pytest.fixture(autouse=True)
def no_db(monkeypatch):
    monkeypatch.setattr(model, "_record", lambda *a, **k: None)
    monkeypatch.setattr(config, "EMBEDDING_PROVIDER", "fake")
    routing.decision_cache._items.clear()
    routing.urgent_share._seen.clear()


def table():
    entries = load_registry_from(REGISTRY)
    built = []
    for e in entries:
        vectors = model.embed([e["description"]] + e["examples"], job="test")
        built.append(Entry(e["id"], e["kind"], e["targets"], e["topics"], e["priority"],
                           e["category"], vectors))
    return RouteTable(7, built, "fake")


def load_registry_from(path):
    import refresher.main as r
    r.REGISTRY = path
    return r.load_registry()


def event(note, tier="standard", order_id="5521"):
    return Event("orders.confirmed", 1, 120412, order_id,
                 {"order_id": order_id, "customer_id": "c_8841", "total_cents": 12900,
                  "shipping_tier": tier, "ship_region": "us-west", "delivery_note": note},
                 time.monotonic())


def test_registry_is_valid():
    entries = load_registry_from(REGISTRY)
    assert validate(entries) == []
    assert {e["kind"] for e in entries} >= {"event_type", "tool", "service"}


def test_validation_rejects_event_type_writing_to_the_source_topic():
    bad = [{"id": "event:x", "kind": "event_type", "topics": ["orders.confirmed"],
            "priority": "normal", "does_not": "Does NOT x"}]
    assert any("derived topic" in e for e in validate(bad))


def test_no_note_needs_no_embedding(monkeypatch):
    t = table()
    monkeypatch.setattr(model, "embed", lambda *a, **k: pytest.fail("embedded"))
    assert routing.route_event(event(""), t).reason == "no_note"


def test_address_note_derives_a_correction_event_and_raises_priority():
    d = routing.route_event(event("Wrong flat number on my account, it is 12B."), table())
    assert d.kind == "route"
    assert d.topics == ["orders.address_correction_requested"]
    assert d.score >= config.THRESHOLD and d.margin >= config.MARGIN
    level, why = routing.set_priority(event("x"), d)
    assert (level, why) == ("urgent", "hint:address_correction")


def test_billing_note_derives_a_billing_event():
    d = routing.route_event(event("I was charged twice for this order"), table())
    assert d.kind == "route" and d.topics == ["orders.billing_issue_reported"]


def test_unrelated_note_routes_nowhere():
    d = routing.route_event(event("Thanks!"), table())
    assert d.kind == "no_route" and d.reason == "below_threshold"


def test_close_matches_go_to_review_with_both_candidates(monkeypatch):
    monkeypatch.setattr(config, "MARGIN", 1.0)       # every match is within the margin
    d = routing.route_event(event("Wrong flat number on my account, it is 12B."), table())
    assert d.topics == ["orders.note_needs_review"] and len(d.candidates) == 2


def test_embedding_failure_becomes_retry(monkeypatch):
    monkeypatch.setattr(config, "EMBEDDING_PROVIDER", "voyage")
    monkeypatch.setattr(config, "EMBEDDING_API_KEY", "")
    d = routing.route_event(event("Wrong flat number, it is 12B"), table_fake_safe())
    assert d.kind == "retry" and d.reason == "embedding_unavailable"


def table_fake_safe():
    return RouteTable(7, [Entry("event:a", "event_type", [], ["orders.address_correction_requested"], "urgent",
                                "a", [[1.0, 0.0]])])


def test_deadline_stops_retries(monkeypatch):
    calls = []
    def slow(texts, input_type, timeout_s):
        calls.append(timeout_s)
        raise TimeoutError
    monkeypatch.setattr(model, "_call_provider", slow)
    with pytest.raises(model.EmbeddingUnavailable):
        model.embed(["x"], job="t", timeout_ms=250, retries=1, deadline=time.monotonic() - 1)
    assert calls == []


def test_rule_floor_is_never_lowered():
    d = routing.NoRoute(reason="below_threshold")
    assert routing.set_priority(event("x", tier="express"), d)[0] == "urgent"


def test_hints_stop_counting_above_cap():
    hint = routing.Route(topics=["orders.address_correction_requested"], score=0.9, margin=0.3,
                         priority="urgent", category="address_correction")
    for _ in range(config.HINT_CAP_MIN_EVENTS):
        routing.urgent_share.add(True)
    level, why = routing.set_priority(event("x"), hint)
    assert level == "normal" and "capped" in why


def test_enrichment_points_back_and_leaves_event_unchanged():
    e = event("Wrong flat number on my account, it is 12B.")
    before = dict(e.value)
    d = routing.route_event(e, table())
    notice = routing.enrich(e, d, "urgent", "hint:address_correction", 7, prior_orders=3)
    assert notice["source"] == "orders.confirmed/1/120412"
    assert notice["table_version"] == 7 and notice["prior_orders"] == 3
    assert e.value == before


def test_cached_decision_skips_embedding(monkeypatch):
    t = table()
    routing.route_event(event("please use my new postcode SW1"), t)
    monkeypatch.setattr(model, "embed", lambda *a, **k: pytest.fail("embedded twice"))
    routing.route_event(event("Please use my new postcode  SW1"), t)


def test_hint_cap_ignores_small_samples():
    hint = routing.Route(topics=["orders.address_correction_requested"], score=0.9, margin=0.3,
                         priority="urgent", category="address_correction")
    routing.urgent_share.add(True)
    assert routing.set_priority(event("x"), hint) == ("urgent", "hint:address_correction")


def test_no_route_keeps_top_two_candidates():
    d = routing.route_event(event("Thanks for the quick delivery last time"), table())
    assert d.kind == "no_route" and len(d.candidates) == 2
