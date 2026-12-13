"""Unit tests for chapter 1. No Postgres, no network, no API key.

    cd ch01/companion/build && python -m pytest tests -q
"""
import os
import re
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from autoscaler import decide                                    # noqa: E402
from common import config, model, usage                          # noqa: E402
from common.table import Route, RoutingTable                     # noqa: E402
from control_plane import routing                                # noqa: E402
from gateway import main as gateway                              # noqa: E402
from ranker.loop import from_purchases, ranking, self_reinforcing  # noqa: E402
from services.main import owns                                   # noqa: E402
from tools.calls_per_day import calls_per_day                    # noqa: E402

INIT_SQL = os.path.join(os.path.dirname(__file__), "..", "db", "init.sql")
BACKENDS = {
    "catalog": {"url": "http://catalog:8000",
                "description": "Catalog: product data and search (catalog, search, products)."},
    "checkout": {"url": "http://checkout:8000",
                 "description": "Checkout: the cart and payments (cart, checkout, payments and payment records)."},
    "orders": {"url": "http://orders:8000",
               "description": "Orders: fulfillment from confirmation to delivery (orders, shipments, returns)."},
}


def seed_table():
    """Version 1 exactly as db/init.sql seeds it."""
    import json
    sql = open(INIT_SQL).read()
    body = re.search(r"VALUES \(1, 'seed', '(\{.*?\}\})'\);", sql, re.S).group(1)
    return RoutingTable.parse(json.loads(body))


def moved(table, **moves):
    data = table.to_json()
    for path, backend in moves.items():
        data["routes"]["/" + path.replace("__", "/")]["backend"] = backend
    return RoutingTable.parse(data)


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    calls = []
    monkeypatch.setattr(usage, "record", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(config, "MODEL_PROVIDER", "fake")
    monkeypatch.setattr(config, "MODEL_NAME", "fake-deterministic")
    return calls


# ------------------------------------------------------------ seed data agrees with the services

def test_seed_misroutes_only_payments():
    table = seed_table()
    assert len(table) == 10
    wrong = sorted(p for p, r in table.routes.items() if not owns(r.backend, p))
    assert wrong == ["/payments"]


def test_init_sql_backends_match_tests():
    sql = open(INIT_SQL).read()
    for name, d in BACKENDS.items():
        assert f"('{name}'," in sql and d["description"] in sql


# ------------------------------------------------------------ RoutingTable

def test_lookup_longest_prefix_and_query_string():
    t = seed_table()
    assert t.lookup("/checkout/confirm/77").rate_limit_rps == 50
    assert t.lookup("/checkout/cancel").rate_limit_rps == 100
    assert t.lookup("/search?q=warm+jacket").backend == "catalog"
    assert t.lookup("/unknown/path") is None


@pytest.mark.parametrize("answer", [
    {},
    {"routes": []},
    {"routes": {"/a": {"backend": "catalog", "auth": "public"}}},
    {"routes": {"a": {"backend": "catalog", "auth": "public", "rate_limit_rps": 1}}},
    {"routes": {"/a": {"backend": "catalog", "auth": "public", "rate_limit_rps": "1"}}},
    {"routes": {"/a": {"backend": "catalog", "auth": "public", "rate_limit_rps": 1}}, "auth": {}},
])
def test_routing_table_schema_rejects(answer):
    with pytest.raises(ValueError):
        RoutingTable.parse(answer)


# ------------------------------------------------------------ Table 1.2

def test_max_changes_is_ten_percent_with_floor_of_one():
    assert routing.max_changes(10) == 1
    assert routing.max_changes(25) == 2
    assert routing.max_changes(3) == 1


def test_valid_single_move():
    cur = seed_table()
    assert routing.validate(moved(cur, payments="checkout"), cur, BACKENDS) == []


def test_rejects_more_than_ten_percent():
    cur = seed_table()
    reasons = routing.validate(moved(cur, payments="checkout", returns="checkout"), cur, BACKENDS)
    assert any("limit is 1" in r for r in reasons)


def test_rejects_new_backend():
    cur = seed_table()
    reasons = routing.validate(moved(cur, payments="billing"), cur, BACKENDS)
    assert any("adding backends" in r for r in reasons)


def test_rejects_removing_a_backend():
    cur = RoutingTable({"/a": Route("catalog", "public", 1), "/b": Route("orders", "public", 1)})
    reasons = routing.validate(RoutingTable({"/a": Route("catalog", "public", 1),
                                             "/b": Route("catalog", "public", 1)}), cur, BACKENDS)
    assert any("removing backends" in r for r in reasons)


def test_rejects_added_or_removed_paths():
    cur = seed_table()
    data = cur.to_json()
    data["routes"]["/refunds"] = {"backend": "checkout", "auth": "session", "rate_limit_rps": 10}
    assert any("only moves" in r for r in routing.validate(RoutingTable.parse(data), cur, BACKENDS))


def test_rejects_auth_and_rate_limit_changes():
    cur = seed_table()
    data = cur.to_json()
    data["routes"]["/cart"]["auth"] = "public"
    data["routes"]["/search"]["rate_limit_rps"] = 5000
    reasons = routing.validate(RoutingTable.parse(data), cur, BACKENDS)
    assert sum("auth or rate limit" in r for r in reasons) == 2


def test_checkout_routes_need_the_checkout_team():
    cur = seed_table()
    prop = moved(cur, checkout__confirm="orders")
    assert any("checkout team approval" in r for r in routing.validate(prop, cur, BACKENDS))
    assert routing.validate(prop, cur, BACKENDS, approved_paths={"/checkout/confirm"}) == []


def test_fake_proposal_fixes_the_seeded_misroute():
    cur = seed_table()
    samples = [{"method": "GET", "path": "/payments/1234", "backend": "orders", "status": 404,
                "reason": "not_found_on_backend"}] * 3
    prop = RoutingTable.parse(routing.fake_proposal(cur, BACKENDS, samples))
    assert routing.changed_routes(prop, cur) == ["/payments"]
    assert prop.routes["/payments"].backend == "checkout"
    assert routing.validate(prop, cur, BACKENDS) == []


def test_describe_states_the_limits_and_groups_samples():
    cur = seed_table()
    samples = [{"method": "GET", "path": "/payments/1234", "backend": "orders", "status": 404,
                "reason": "not_found_on_backend"}] * 4
    prompt = routing.describe(samples, cur, BACKENDS)
    assert "4 x GET /payments/1234 -> orders: HTTP 404" in prompt
    assert "Change at most 1 route(s)" in prompt
    assert "/checkout" in prompt


# ------------------------------------------------------------ ask_model's envelope (section 1.5.4)

def test_schema_answer_parsed(isolated):
    ans = model.ask_model("p", schema=decide.ScaleDecision, timeout=1, job="t",
                          fake=lambda _: {"scale_up": True, "reason": "r", "confidence": 0.9})
    assert ans == decide.ScaleDecision(True, "r", 0.9)
    assert isolated[-1][6] == "ok"


@pytest.mark.parametrize("answer,outcome", [
    ("not json at all", "malformed"),
    ({"scale_up": "yes", "reason": "r", "confidence": 0.9}, "malformed"),
    ({"scale_up": True, "reason": "r", "confidence": 0.59}, "low_confidence"),
])
def test_bad_answers_return_the_fallback(isolated, answer, outcome):
    fb = object()
    got = model.ask_model("p", schema=decide.ScaleDecision, timeout=1, min_confidence=0.6,
                          fallback=fb, job="t", fake=lambda _: answer)
    assert got is fb and isolated[-1][6] == outcome


def test_timeout_returns_the_fallback_on_time(isolated):
    started = time.perf_counter()
    got = model.ask_model("p", schema=decide.ScaleDecision, timeout=0.2, fallback="fb", job="t",
                          fake=lambda _: time.sleep(2) or "{}")
    assert got == "fb" and time.perf_counter() - started < 1.0
    assert isolated[-1][6] == "timeout"


def test_no_schema_returns_raw_text():
    assert model.ask_model("p", timeout=1, job="t", fake=lambda _: " the Checkout service ") \
        == "the Checkout service"


def test_no_provider_or_no_key_returns_the_fallback(monkeypatch, isolated):
    monkeypatch.setattr(config, "MODEL_PROVIDER", "none")
    assert model.ask_model("p", timeout=1, fallback="fb", job="t") == "fb"
    monkeypatch.setattr(config, "MODEL_PROVIDER", "anthropic")
    monkeypatch.setattr(config, "MODEL_API_KEY", "")
    assert model.ask_model("p", timeout=1, fallback="fb", job="t") == "fb"
    assert isolated[-1][6] == "no_provider"


# ------------------------------------------------------------ Listing 1.3

BATCH = decide.Metrics(cpu_percent=78, request_rate_rps=900, request_rate_change_pct=0,
                       queue_depth=0, p95_latency_ms=45)
DB_WAIT = decide.Metrics(cpu_percent=65, request_rate_rps=4100, request_rate_change_pct=5,
                         queue_depth=450, p95_latency_ms=820)
CTX = decide.Context(time_of_day="03:00", pods=6)


def test_static_rule_is_cpu_over_70():
    assert decide.static_rule(BATCH).scale_up is True
    assert decide.static_rule(DB_WAIT).scale_up is False


def test_reasoning_over_context_with_fake_model():
    assert decide.should_scale_up(BATCH, CTX).scale_up is False
    assert decide.should_scale_up(DB_WAIT, CTX).scale_up is True


def test_model_unavailable_returns_static_rule(monkeypatch):
    monkeypatch.setattr(config, "MODEL_PROVIDER", "none")
    assert decide.should_scale_up(BATCH, CTX) == decide.static_rule(BATCH)


# ------------------------------------------------------------ Listing 1.4

def test_self_reinforcing_ranker_scores_6_and_3_5():
    scores = self_reinforcing(["a", "b", "c", "d"], days=5)
    assert scores["a"] == pytest.approx(6.0)
    assert scores["b"] == pytest.approx(3.5)
    assert ranking(scores) == ["a", "b", "c", "d"]


def test_ranking_from_purchases_ignores_previous_order():
    scores = from_purchases(["a", "b", "c"], {"c": 2})
    assert ranking(scores)[0] == "c" and scores["a"] == scores["b"] == 0


# ------------------------------------------------------------ section 1.4 arithmetic

def test_calls_per_day():
    assert calls_per_day(4000, 300) == (345_600_000, 288)


# ------------------------------------------------------------ gateway

def test_gateway_fast_path_uses_the_table_only(monkeypatch):
    monkeypatch.setitem(gateway._state, "table", seed_table())
    monkeypatch.setitem(gateway._state, "backends", BACKENDS)
    monkeypatch.setattr(model, "ask_model", lambda *a, **k: pytest.fail("model on the fast path"))
    seen = []
    monkeypatch.setattr(gateway, "forward", lambda req, backend: seen.append(backend) or "resp")

    class Req:
        method, path, headers, body = "GET", "/payments/1234", {}, b""
    assert gateway.handle_request(Req()) == ("orders", "resp")


def test_gateway_in_path_fake_and_bad_backend(monkeypatch):
    monkeypatch.setitem(gateway._state, "backends", BACKENDS)

    class Req:
        method, path, headers, body = "GET", "/payments/1234", {}, b""
    seen = []
    monkeypatch.setattr(gateway, "forward", lambda req, backend: seen.append(backend) or "resp")
    gateway.handle_request_in_path(Req())
    assert seen == ["checkout"]


def test_forward_rejects_unregistered_backend(monkeypatch):
    monkeypatch.setitem(gateway._state, "backends", BACKENDS)

    class Req:
        method, path, headers, body = "GET", "/x", {}, b""
    assert gateway.forward(Req(), None).status == 502
    assert gateway.forward(Req(), "the Checkout service").status == 502
