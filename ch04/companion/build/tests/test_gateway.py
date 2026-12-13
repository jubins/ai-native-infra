"""Unit tests for the chapter 4 build. No Postgres, no MCP servers, no API key.

    cd ch04/companion/build && EMBEDDING_PROVIDER=fake MODEL_PROVIDER=fake python -m pytest tests -q
"""
import os
import sys
from datetime import timedelta

import pytest

os.environ.setdefault("EMBEDDING_PROVIDER", "fake")
os.environ.setdefault("MODEL_PROVIDER", "fake")
os.environ.setdefault("DEV_TOKEN", "dev_test")
os.environ.setdefault("STOREFRONT_TOKEN", "store_test")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from fastapi.testclient import TestClient                 # noqa: E402

from common import config, model                          # noqa: E402
from gateway import main as gw                            # noqa: E402
from gateway import mcp, policy, routing                  # noqa: E402
from mcp_servers import catalog as catalog_server         # noqa: E402
from mcp_servers import checkout as checkout_server       # noqa: E402
from mcp_servers import orders as orders_server           # noqa: E402
from refresher import main as refresher                   # noqa: E402

REGISTRY = os.path.join(os.path.dirname(__file__), "..", "registry")
EMPTY = {"new_examples": [], "new_entries": []}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(model, "_record", lambda *a, **k: None)
    monkeypatch.setattr(config, "EMBEDDING_PROVIDER", "fake")
    monkeypatch.setattr(config, "MODEL_PROVIDER", "fake")
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "fake-bow-1024")
    routing.decision_cache._items.clear()
    routing.breaker.__init__()


def registry():
    return refresher.load_registry(REGISTRY)


def table(version=1):
    entries = [routing.Entry(e["id"], e["kind"], e["targets"], e["description"],
                             model.embed_entry(e["description"], e["examples"], job="test"))
               for e in registry()]
    return routing.RouteTable(version, entries, "fake-bow-1024", 0.60, 0.05)


def query_vector(text):
    return model.fake_vectors([text])[0][0]


# ---------------------------------------------------------------- registry and validate

def test_registry_is_valid_and_has_ten_entries():
    reg = registry()
    assert refresher.validate(EMPTY, reg) == []
    assert len(reg) == 10
    assert {e["kind"] for e in reg} == {"service", "tool", "skill"}
    joint = next(e for e in reg if e["id"] == "service:double-charge")
    assert joint["targets"] == ["orders.get_order", "checkout.list_charges"]


def test_reviewed_tool_descriptions_match_the_servers_docstrings():
    reviewed = {e["targets"][0]: e["description"] for e in registry() if e["kind"] == "tool"}
    served = {f"{s.server.name}.{n}": t["definition"]["description"]
              for s in (orders_server, catalog_server, checkout_server)
              for n, t in s.server.tools.items()}
    assert served == reviewed


def test_validate_rejects_a_checkout_path_target():
    proposal = {"new_examples": [], "new_entries": [{
        "id": "service:pay", "targets": ["/checkout/pay"], "description": "pay",
        "does_not": "Does NOT refund.", "examples": [], "why": "x"}]}
    assert any("/checkout" in e for e in refresher.validate(proposal, registry()))


def test_validate_rejects_an_unknown_target():
    proposal = {"new_examples": [], "new_entries": [{
        "id": "service:x", "targets": ["orders.cancel_order"], "description": "x",
        "does_not": "Does NOT y.", "examples": [], "why": "x"}]}
    assert any("not in the registry" in e for e in refresher.validate(proposal, registry()))


def test_validate_allows_one_change_in_ten_and_rejects_two():
    one = {"new_examples": [{"entry_id": "service:orders", "example": "is 1234 shipped",
                             "why": "x"}], "new_entries": []}
    assert refresher.validate(one, registry()) == []
    two = {"new_examples": one["new_examples"] + [
        {"entry_id": "service:catalog", "example": "any tents", "why": "x"}], "new_entries": []}
    assert any("at most 1" in e for e in refresher.validate(two, registry()))


def test_validate_rejects_entry_without_does_not():
    proposal = {"new_examples": [], "new_entries": [{
        "id": "service:j", "targets": ["orders.get_order"], "description": "x",
        "does_not": "", "examples": [], "why": "x"}]}
    assert any("Does NOT" in e for e in refresher.validate(proposal, registry()))


def test_apply_adds_a_joint_entry_marked_as_model_proposed():
    proposal = {"new_examples": [], "new_entries": [{
        "id": "service:late-and-charged", "targets": ["orders.get_order", "checkout.list_charges"],
        "description": "x", "does_not": "Does NOT y.", "examples": ["a"], "why": "x"}]}
    entries, touched = refresher.apply(proposal, registry())
    assert touched == {"service:late-and-charged"}
    assert next(e for e in entries if e["id"] == "service:late-and-charged")["source"] == "model"


def test_fake_model_gives_an_empty_valid_proposal():
    answer = model.ask_model("x", schema=refresher.RouteTableProposal, job="test")
    assert answer == EMPTY
    assert refresher.validate(answer, registry()) == []


def test_no_model_returns_the_fallback(monkeypatch):
    monkeypatch.setattr(config, "MODEL_PROVIDER", "none")
    assert model.ask_model("x", schema=refresher.RouteTableProposal, job="t",
                           fallback=None) is None


# ---------------------------------------------------------------- Listing 4.1

def test_fake_vectors_are_deterministic_and_1024_wide():
    a, b = query_vector("charged twice"), query_vector("charged twice")
    assert a == b and len(a) == 1024


def test_double_charge_routes_to_orders_and_checkout():
    text = "Why was I charged twice for order 1234?"
    d = routing.match(text, table(), embedder=lambda t: query_vector(t))
    assert d.kind == "route"
    assert d.targets == ["orders.get_order", "checkout.list_charges"]
    assert d.score >= config.THRESHOLD and d.margin >= config.MARGIN


def test_unrelated_text_falls_back_below_threshold():
    d = routing.match("what is the weather in Paris", table(), embedder=query_vector)
    assert (d.kind, d.reason) == ("fallback", "below_threshold")


def test_close_scores_ask_the_caller_to_choose():
    d = routing.match("my order charges", table(), embedder=query_vector)
    assert d.kind == "clarify" and len(d.options) == 2


def test_embedding_failure_is_a_fallback_not_an_error():
    def down(_):
        raise model.EmbeddingUnavailable("timeout")
    d = routing.match("Why was I charged twice for order 1234?", table(), embedder=down)
    assert (d.kind, d.reason) == ("fallback", "embedding_timeout")


def test_table_from_another_embedding_model_is_not_used():
    t = table()
    t.embedding_model = "voyage-4-lite"
    d = routing.match("Why was I charged twice?", t, embedder=query_vector)
    assert d.reason == "embedding_model_mismatch"


def test_tools_and_skills_are_not_routed_by_the_gateway():
    t = table()
    best, runner_up = t.nearest(query_vector("ship order 1234"))
    assert best.entry.kind == "service" and runner_up.entry.kind == "service"


def test_breaker_opens_after_repeated_failures_and_closes_after_30_s():
    now = [0.0]
    b = routing.Breaker(failures=3, open_s=30, page_after_s=300, clock=lambda: now[0])
    for _ in range(3):
        b.failure()
    assert b.is_open()
    now[0] = 31
    assert not b.is_open()


def test_open_breaker_skips_the_embedding_step(monkeypatch):
    monkeypatch.setattr(routing.breaker, "open_until", float("inf"))
    called = []
    d = routing.match("anything", table(), embedder=lambda t: called.append(t))
    assert d.reason == "circuit_open" and called == []


# ---------------------------------------------------------------- Listing 4.3

def test_decision_cache_hits_skip_the_embedding_call():
    calls = []

    def counting(text):
        calls.append(text)
        return query_vector(text)
    t = table()
    q = "Why was I charged twice for order 1234?"
    first = routing.cached_route("dev", q, t, embedder=counting)
    timings = {}
    second = routing.cached_route("dev", "why was I CHARGED twice for order 1234", t, timings,
                                  embedder=counting)
    assert first is second and len(calls) == 1 and timings["cache_hit"]


def test_new_table_version_makes_old_decisions_unreachable():
    calls = []
    q = "Why was I charged twice for order 1234?"
    routing.cached_route("dev", q, table(1), embedder=lambda t: calls.append(t) or query_vector(t))
    routing.cached_route("dev", q, table(2), embedder=lambda t: calls.append(t) or query_vector(t))
    assert len(calls) == 2


def test_only_routes_are_cached():
    calls = []
    for _ in range(2):
        routing.cached_route("dev", "weather in Paris", table(),
                             embedder=lambda t: calls.append(t) or query_vector(t))
    assert len(calls) == 2


def test_tenant_is_part_of_the_key():
    calls = []
    q = "Why was I charged twice for order 1234?"
    for tenant in ("a", "b"):
        routing.cached_route(tenant, q, table(), embedder=lambda t: calls.append(t) or query_vector(t))
    assert len(calls) == 2


# ---------------------------------------------------------------- MCP server (Listing 4.8)

def rpc(method, name=None, args=None, headers=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {}}
    if name:
        body["params"] = {"name": name, "arguments": args or {}}
    h = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": method}
    if name:
        h["Mcp-Name"] = name
    h.update(headers or {})
    return body, h


def test_tools_list_carries_cache_fields_and_read_only_flags():
    client = TestClient(orders_server.server.app)
    body, h = rpc("tools/list")
    result = client.post("/mcp", json=body, headers=h).json()["result"]
    assert result["ttlMs"] == 600000 and result["cacheScope"] == "public"
    assert {t["name"] for t in result["tools"]} == {"get_order", "list_orders"}
    assert all(t["annotations"]["readOnlyHint"] for t in result["tools"])
    get_order = next(t for t in result["tools"] if t["name"] == "get_order")
    assert get_order["inputSchema"]["required"] == ["order_id"]
    assert "Does NOT return payment details" in get_order["description"]


def test_header_that_differs_from_the_body_is_rejected():
    client = TestClient(orders_server.server.app)
    body, h = rpc("tools/call", "get_order", {"order_id": "1234"},
                  headers={"Mcp-Name": "list_orders"})
    r = client.post("/mcp", json=body, headers=h)
    assert r.status_code == 400 and "Mcp-Name" in r.json()["error"]["message"]


def test_request_without_protocol_version_is_rejected():
    client = TestClient(orders_server.server.app)
    body, h = rpc("tools/list")
    del h["MCP-Protocol-Version"]
    assert client.post("/mcp", json=body, headers=h).status_code == 400


def test_tool_call_returns_data_and_errors_as_data(monkeypatch):
    client = TestClient(orders_server.server.app)
    monkeypatch.setattr(orders_server.orders_api, "get",
                        lambda path, **kw: {"id": path.split("/")[-1], "status": "confirmed"})
    body, h = rpc("tools/call", "get_order", {"order_id": "1234"})
    result = client.post("/mcp", json=body, headers=h).json()["result"]
    assert result["isError"] is False and result["structuredContent"]["id"] == "1234"

    def boom(path, **kw):
        raise RuntimeError("orders unavailable")
    monkeypatch.setattr(orders_server.orders_api, "get", boom)
    result = client.post("/mcp", json=body, headers=h).json()["result"]
    assert result["isError"] is True and "orders unavailable" in result["content"][0]["text"]


def test_cache_tool_list_accepts_a_timedelta():
    s = orders_server.MCPServer("x")
    s.cache_tool_list(ttl=timedelta(minutes=10), scope="private")
    assert (s.ttl_ms, s.cache_scope) == (600000, "private")


# ---------------------------------------------------------------- gateway policy

def test_allowlist_and_read_only_flag():
    support = policy.callers()["dev_test"]
    store = policy.callers()["store_test"]
    ro = {"annotations": {"readOnlyHint": True}}
    assert policy.allowed(support, "list_charges", ro) == (True, None)
    assert policy.allowed(store, "get_order", ro) == (False, "not_on_allowlist")
    assert policy.allowed(support, "get_order", {"annotations": {}}) == (False, "not_read_only")


def test_rate_limit_per_caller_and_tool():
    now = [0.0]
    limiter = policy.RateLimiter({"search_catalog": 2}, clock=lambda: now[0])
    assert limiter.allow("c", "search_catalog") and limiter.allow("c", "search_catalog")
    assert not limiter.allow("c", "search_catalog")
    assert limiter.allow("other", "search_catalog")
    now[0] = 30
    assert limiter.allow("c", "search_catalog")


def test_arguments_come_from_the_text_and_the_caller():
    support = policy.callers()["dev_test"]
    get_order = {"inputSchema": {"required": ["order_id"]}}
    assert mcp.arguments_for(get_order, support, "Why was I charged twice for order 1234?") \
        == ({"order_id": "1234"}, [])
    assert mcp.arguments_for(get_order, support, "why was I charged twice") == ({}, ["order_id"])
    list_orders = {"inputSchema": {"required": ["customer_id"]}}
    assert mcp.arguments_for(list_orders, support, "my orders") == ({"customer_id": "c_1001"}, [])


# ---------------------------------------------------------------- Listing 4.7

@pytest.fixture
def gateway(monkeypatch):
    t = table()
    monkeypatch.setattr(gw.route_tables, "current", lambda: t)
    monkeypatch.setattr(routing, "_embed_query", query_vector)
    events = []
    monkeypatch.setattr(gw, "audit_write", lambda *a: events.append("audit"))
    monkeypatch.setattr(gw, "record_unrouted", lambda *a: events.append("unrouted"))
    monkeypatch.setattr(gw, "record_timings", lambda *a: None)

    def call_target(caller, target, text):
        events.append(target)
        return target, {"target": target}
    monkeypatch.setattr(mcp, "call_target", call_target)
    return TestClient(gw.app), events


def test_agent_query_routes_double_charge_to_both_servers(gateway):
    client, events = gateway
    # Listing 4.9 sends JSON with curl -d, so no JSON content-type header.
    r = client.post("/agent/query", content=b'{"text": "Why was I charged twice for order 1234?"}',
                    headers={"Authorization": "Bearer dev_test",
                             "content-type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200
    assert r.headers["x-routed-to"] == "orders, checkout"
    body = r.json()
    assert body["kind"] == "route" and body["table_version"] == 1
    assert set(body["results"]) == {"orders.get_order", "checkout.list_charges"}
    assert events[0] == "audit"                      # the audit write comes before any call


def test_agent_query_needs_a_token(gateway):
    client, _ = gateway
    assert client.post("/agent/query", json={"text": "hi"}).status_code == 401


def test_agent_query_fails_when_the_audit_write_fails(gateway, monkeypatch):
    client, events = gateway

    def broken(*a):
        raise RuntimeError("db down")
    monkeypatch.setattr(gw, "audit_write", broken)
    r = client.post("/agent/query", json={"text": "Why was I charged twice for order 1234?"},
                    headers={"Authorization": "Bearer dev_test"})
    assert r.status_code == 503 and events == []     # no service was called


def test_fallback_has_the_same_shape_with_a_kind_field(gateway):
    client, events = gateway
    r = client.post("/agent/query", json={"text": "what is the weather in Paris"},
                    headers={"Authorization": "Bearer dev_test"})
    body = r.json()
    assert body["kind"] == "fallback" and body["reason"] == "below_threshold"
    assert "question" in body and "x-routed-to" not in r.headers
    assert events == ["audit", "unrouted"]
