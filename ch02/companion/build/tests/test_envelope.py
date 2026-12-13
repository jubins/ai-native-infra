"""Table 2.1, row by row, through ask_model (Listing 2.5)."""
import json
import time

import pytest

from envelope import ask_model
from providers import FakeProvider, ModelResponse, ProviderError, Timeout
from schema import TriageDecision

GOOD = {"severity": "SEV2", "service": "orders", "category": "db_pool_exhausted",
        "summary": "Orders pool full.", "confidence": 0.8, "similar_incidents": [1]}
FALLBACK = {"severity": "SEV2", "service": "orders", "category": "db_pool_exhausted",
            "summary": "Matched the db_pool rule.", "confidence": None, "similar_incidents": []}


class Scripted:
    """Returns or raises the scripted items in order."""
    name = "fake"

    def __init__(self, *items, delay=0):
        self.items, self.calls, self.delay = list(items), 0, delay

    def generate(self, **kw):
        self.calls += 1
        if self.delay:
            time.sleep(min(self.delay, kw["timeout_s"]))
            if self.delay >= kw["timeout_s"]:
                raise Timeout()
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, ModelResponse):
            return item
        return ModelResponse(json.dumps(item), "end_turn", [], 10, 5, "scripted")


def ask(provider, **kw):
    args = dict(prompt="Log line: x", schema=TriageDecision, timeout=1, fallback=FALLBACK,
                min_confidence=0.6, provider=provider,
                domain_check=lambda d: d["service"] == "orders")
    args.update(kw)
    return ask_model(**args)


def test_valid_answer_is_used():
    r = ask(Scripted(GOOD))
    assert (r.source, r.reason, r.value["summary"]) == ("model", None, "Orders pool full.")
    assert r.usage["model_calls"] == 1 and r.usage["input_tokens"] == 10


def test_slow_response_times_out_then_falls_back():
    r = ask(Scripted(GOOD, delay=0.3), timeout=0.2)
    assert r.source == "fallback" and r.reason.startswith("Timeout")


@pytest.mark.parametrize("status", [429, 500, 503])
def test_retryable_error_gets_one_retry(status):
    p = Scripted(ProviderError(f"{status} x", status=status, retryable=True), GOOD)
    r = ask(p)
    assert r.source == "model" and p.calls == 2


def test_connection_reset_is_retried_once_then_falls_back():
    p = Scripted(ProviderError("connection: reset", retryable=True),
                 ProviderError("connection: reset", retryable=True), GOOD)
    r = ask(p)
    assert r.source == "fallback" and p.calls == 2 and "connection" in r.reason


def test_other_4xx_skips_the_retry():
    p = Scripted(ProviderError("401 authentication_error: invalid x-api-key", status=401), GOOD)
    r = ask(p)
    assert r.source == "fallback" and p.calls == 1
    assert r.reason == "ProviderError: 401 authentication_error: invalid x-api-key"
    assert r.value == FALLBACK


def test_truncated_answer_is_invalid():
    r = ask(Scripted(ModelResponse('{"severity": "SEV2", "serv', "max_tokens", [], 10, 150)))
    assert (r.source, r.reason) == ("fallback", "invalid")


@pytest.mark.parametrize("bad", [
    dict(GOOD, severity="SEV9"),                 # outside the allowed list
    {k: v for k, v in GOOD.items() if k != "category"},   # missing field
    dict(GOOD, confidence=1.7),
    dict(GOOD, similar_incidents=[1, 2, 3, 4]),
])
def test_malformed_answer_fails_validation(bad):
    assert ask(Scripted(bad)).reason == "invalid"


def test_free_text_answer_is_invalid():
    r = ask(Scripted(ModelResponse("Looks like the pool is full.", "end_turn", [], 5, 5)))
    assert r.reason == "invalid"


def test_uncertain_answer_falls_back():
    assert ask(Scripted(dict(GOOD, confidence=0.59))).reason == "low_confidence"


def test_domain_check_overrules_the_model():
    assert ask(Scripted(dict(GOOD, service="payments"))).reason == "domain_check"


def test_missing_key_is_a_fallback_not_a_crash(monkeypatch):
    import config
    from providers import AnthropicProvider
    monkeypatch.setattr(config, "MODEL_API_KEY", "")
    r = ask(AnthropicProvider())
    assert r.source == "fallback" and "no MODEL_API_KEY" in r.reason


def test_fake_provider_behaviors_map_to_table_rows():
    from agent import Agent
    agent = Agent("t", "triage", output=TriageDecision)
    line = ("Log line: <ts> orders-pod-<pod> ERROR timeout acquiring a connection from the pool "
            "trace=<id> waiting=143 idle=0")
    for behavior, reason in [("malformed", "invalid"), ("truncated", "invalid"),
                             ("low_confidence", "low_confidence"),
                             ("wrong_service", "domain_check")]:
        r = ask_model(agent=agent, task=line, timeout=2, fallback=FALLBACK, min_confidence=0.6,
                      provider=FakeProvider(behavior),
                      domain_check=lambda d: d["service"] == "orders")
        assert r.reason == reason, behavior
