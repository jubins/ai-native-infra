"""Rules, the domain check and the three hooks (ADR-007, AI MAY NOT)."""
from agent import Agent, Tool
from envelope import Result
from hooks import MemoryCache, pre_tool_use, sev1_rule_check, start_if_new_signature
from providers import ToolRequest
from rules import emitting_service, matches_emitting_service, rule_based_triage

ORDERS = ("2026-11-05T10:15:01Z orders-pod-a12 ERROR timeout acquiring a connection from the pool "
          "route=/orders/{id} db=orders trace=4bf92f3577b34da6a3ce929d0e0e4736 waiting=143 idle=0")
CHECKOUT = ORDERS.replace("orders-pod", "checkout-pod").replace("db=orders", "db=checkout")


def test_rules_classify_pool_exhaustion():
    r = rule_based_triage(ORDERS)
    assert (r["severity"], r["service"], r["category"]) == ("SEV2", "orders", "db_pool_exhausted")


def test_checkout_pool_exhaustion_is_sev1_by_rule():
    assert rule_based_triage(CHECKOUT)["severity"] == "SEV1"


def test_unknown_line_gets_default_rule():
    r = rule_based_triage("2026-11-05T10:15:01Z catalog-pod-c01 ERROR something odd")
    assert (r["category"], r["rule"], r["service"]) == ("other", "default", "catalog")


def test_domain_check_requires_the_emitter():
    assert emitting_service(ORDERS) == "orders"
    assert matches_emitting_service({"service": "orders"}, ORDERS)
    assert not matches_emitting_service({"service": "payments"}, ORDERS)


def test_sev1_hook_cannot_be_lowered():
    decision = Result({"severity": "SEV2", "service": "checkout"}, "model")
    out = sev1_rule_check(decision, rule_based_triage(CHECKOUT))
    assert out.value["severity"] == "SEV1" and out.trace["sev1_floor_applied"]
    assert decision.value["severity"] == "SEV2"          # original untouched


def test_sev1_hook_leaves_other_rules_alone():
    decision = Result({"severity": "SEV3", "service": "orders"}, "model")
    assert sev1_rule_check(decision, rule_based_triage(ORDERS)) is decision


def test_pre_tool_use_allows_only_read_only_tools():
    noop = Tool("pool_metrics", "", {}, lambda a, d: {})
    restart = Tool("restart_pod", "", {}, lambda a, d: {})
    agent = Agent("t", "", tools={"pool_metrics": noop, "restart_pod": restart})
    assert pre_tool_use(agent, ToolRequest("1", "pool_metrics", {}))[0]
    allowed, why = pre_tool_use(agent, ToolRequest("2", "restart_pod", {}))
    assert not allowed and "allowlist" in why        # even if a tool is wired in
    assert not pre_tool_use(agent, ToolRequest("3", "page_oncall", {}))[0]


def test_trigger_hook_skips_cached_signatures():
    cache = MemoryCache()
    assert start_if_new_signature(ORDERS, cache)
    from normalize import signature_of
    cache.set(signature_of(ORDERS), {"severity": "SEV2"})
    assert not start_if_new_signature(ORDERS.replace("waiting=143", "waiting=99"), cache)
