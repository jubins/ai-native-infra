"""Listing 2.4 and Listing 2.12: the agent loop, the subagent and the worker."""
import json

from agent import Agent, Skill, StepLimitReached, Tool, run_main_agent, skills_dir
from hooks import MemoryCache
from providers import FakeProvider, ModelResponse, ToolRequest
from schema import IncidentSearchResult, TriageDecision
from worker import TriageWorker

LINE = ("2026-11-05T10:15:01Z orders-pod-a12 ERROR timeout acquiring a connection from the pool "
        "route=/orders/{id} db=orders trace=4bf92f3577b34da6a3ce929d0e0e4736 waiting=143 idle=0")
CHECKOUT = LINE.replace("orders-pod", "checkout-pod")
SKILL = Skill.load(f"{skills_dir()}/pool-exhaustion/SKILL.md")


def make_agent(calls):
    def pool(args, deadline):
        calls.append(("pool_metrics", args))
        return {"service": args["service"], "size": 20, "in_use": 20, "idle": 0, "waiting": 143,
                "long_running": [{"pid": 1, "seconds": 4.0, "query": "SELECT pg_sleep($1)"}]}

    def deploys(args, deadline):
        calls.append(("recent_deploys", args))
        return {"hours": 2, "deploys": []}

    def search(args, deadline):
        calls.append(("search_incidents", args))
        return [{"id": 7, "summary": "report query held connections", "similarity": 0.8},
                {"id": 3, "summary": "spike", "similarity": 0.7}]

    sub = Agent("incident-search", "search",
                tools={"search_incidents": Tool("search_incidents", "", {}, search)},
                max_steps=3, output=IncidentSearchResult)
    return Agent("triage", "triage",
                 tools={"pool_metrics": Tool("pool_metrics", "", {}, pool),
                        "recent_deploys": Tool("recent_deploys", "", {}, deploys)},
                 skills=[SKILL], subagents={"incident-search": (sub, "search")},
                 max_steps=4, output=TriageDecision)


def test_skill_front_matter_is_parsed():
    assert SKILL.name == "pool-exhaustion"
    assert SKILL.description.startswith("Triage database connection pool errors")
    assert len(SKILL.version) == 12


def test_agent_uses_tools_skill_and_subagent():
    calls, trace = [], {}
    import time
    run = run_main_agent(make_agent(calls), LINE, deadline=time.monotonic() + 5,
                         provider=FakeProvider("normal"), trace=trace)
    answer = TriageDecision.try_validate_json(run.text)
    assert answer["severity"] == "SEV2" and answer["similar_incidents"] == [7, 3]
    assert [c[0] for c in calls] == ["pool_metrics", "recent_deploys", "search_incidents"]
    assert trace["skills_loaded"] == {"pool-exhaustion": SKILL.version}
    assert {c["tool"] for c in trace["tool_calls"]} >= {"incident-search", "search_incidents"}
    ids = [i for c in trace["tool_calls"] for i in c.get("result_ids", [])]
    assert ids == [7, 3]


class Looping:
    name = "fake"

    def generate(self, **kw):
        return ModelResponse("", "tool_use", [ToolRequest("x", "pool_metrics", {"service": "orders"})])


def test_step_limit_ends_the_run():
    import time
    import pytest
    with pytest.raises(StepLimitReached):
        run_main_agent(make_agent([]), LINE, deadline=time.monotonic() + 5,
                       provider=Looping(), trace={})


class AsksForStateChange:
    name = "fake"

    def __init__(self):
        self.n = 0

    def generate(self, **kw):
        self.n += 1
        if self.n == 1:
            return ModelResponse("", "tool_use", [ToolRequest("x", "restart_pod", {"pod": "a12"})])
        results = [m for m in kw["messages"] if m["role"] == "tool_results"]
        assert "refused" in results[-1]["results"][0]["content"]
        return ModelResponse(json.dumps({"severity": "SEV2", "service": "orders",
                                         "category": "db_pool_exhausted", "summary": "s",
                                         "confidence": 0.9}), "end_turn")


def test_unlisted_tool_is_refused_and_recorded():
    import time
    trace = {}
    run_main_agent(make_agent([]), LINE, deadline=time.monotonic() + 5,
                   provider=AsksForStateChange(), trace=trace)
    assert trace["tool_calls"][0]["refused"]


class Sink:
    def __init__(self):
        self.sent, self.rows = [], []

    def send(self, topic, key, value):
        self.sent.append((topic, key, value))

    def insert(self, table, row):
        self.rows.append((table, row))


def test_worker_writes_one_decision_per_signature():
    sink, cache = Sink(), MemoryCache()
    w = TriageWorker(cache=cache, send=sink.send, insert=sink.insert,
                     provider=FakeProvider("normal"), agent=make_agent([]))
    for waiting in (143, 151, 160, 171):
        w.handle(LINE.replace("waiting=143", f"waiting={waiting}"))
    assert len(sink.sent) == 1 and len(sink.rows) == 1
    topic, key, record = sink.sent[0]
    assert topic == "triage.decisions" and "waiting=<n>" in key
    assert record["source"] == "model" and record["service"] == "orders"
    audit = sink.rows[0][1]
    assert audit["retrieved_incident_ids"] == [3, 7]
    assert audit["skill_versions"] == {"pool-exhaustion": SKILL.version}
    assert audit["prompt_version"] and audit["raw_response"] and audit["model_calls"] >= 3


def test_fallback_decisions_are_not_cached():
    sink = Sink()
    w = TriageWorker(cache=MemoryCache(), send=sink.send, insert=sink.insert,
                     provider=FakeProvider("error_401"), agent=make_agent([]))
    w.handle(LINE)
    w.handle(LINE)
    assert len(sink.sent) == 2
    record = sink.sent[0][2]
    assert record["source"] == "fallback" and "401" in record["reason"]
    assert record["category"] == "db_pool_exhausted"      # from the rules


def test_sev1_floor_on_checkout():
    sink = Sink()
    w = TriageWorker(cache=MemoryCache(), send=sink.send, insert=sink.insert,
                     provider=FakeProvider("normal"), agent=make_agent([]))
    record = w.handle(CHECKOUT)
    assert record["severity"] == "SEV1" and record["sev1_floor_applied"]
    assert sink.rows[0][1]["sev1_floor_applied"]
