"""Listing 2.12: the triage worker.

Reads logs.errors in the `triage` consumer group. For every line the rules run
first; for a signature the cache does not hold, the agent runs inside
ask_model; the SEV1 hook applies the floor; the decision goes to
triage.decisions and the audit table; only then is the offset committed. A
model decision is cached for ten minutes; a fallback decision is not.
"""
import json
import signal
import sys
import time

import config
import usage
from envelope import ask_model
from hooks import DecisionCache, sev1_rule_check, start_if_new_signature
from normalize import build_triage_prompt, event_time, signature_of
from rules import matches_emitting_service, rule_based_triage
from triage_agent import TRIAGE_AGENT


def decision_record(decision):
    """What goes on triage.decisions: the decision fields, source and reason."""
    v = decision.value
    record = {k: v.get(k) for k in ("severity", "service", "category", "summary",
                                    "confidence")}
    record["source"] = decision.source
    record["similar_incidents"] = v.get("similar_incidents", [])
    if decision.reason:
        record["reason"] = decision.reason
    if decision.trace.get("sev1_floor_applied"):
        record["sev1_floor_applied"] = True
    return record


def audit_record(decision, *, log_line, signature, agent, rule):
    """ADR-007 AUDIT: signature, retrieved incident IDs, tool calls, prompt and
    skill versions, model, raw response, source and reason."""
    trace = decision.trace
    calls = trace.get("tool_calls", [])
    retrieved = sorted({i for c in calls for i in c.get("result_ids", [])})
    v = decision.value
    return {
        "signature": signature,
        "log_line": log_line,
        "event_ts": event_time(log_line),
        "severity": v.get("severity"), "service": v.get("service"),
        "category": v.get("category"), "summary": v.get("summary"),
        "confidence": v.get("confidence"),
        "similar_incidents": v.get("similar_incidents", []),
        "retrieved_incident_ids": retrieved,
        "tool_calls": calls,
        "prompt_version": agent.prompt_version,
        "skill_versions": {s.name: s.version for s in agent.skills},
        "skills_loaded": trace.get("skills_loaded", {}),
        "model": decision.model,
        "effort": config.TRIAGE_EFFORT or None,
        "raw_response": json.dumps(trace.get("raw_responses", []))[:20000],
        "source": decision.source,
        "reason": decision.reason,
        "rule": rule.get("rule"),
        "sev1_floor_applied": bool(trace.get("sev1_floor_applied")),
        "steps": trace.get("steps", 0),
        "model_calls": decision.usage.get("model_calls", 0),
        "embedding_calls": decision.usage.get("embedding_calls", 0),
        "input_tokens": decision.usage.get("input_tokens", 0),
        "output_tokens": decision.usage.get("output_tokens", 0),
        "latency_ms": trace.get("latency_ms"),
    }


class TriageWorker:
    """The body of the Listing 2.12 loop, with its dependencies passed in."""

    def __init__(self, *, cache, send, insert, count_line=None, provider=None,
                 agent=TRIAGE_AGENT):
        self.cache, self.send, self.insert = cache, send, insert
        self.count_line = count_line or (lambda signature, line: None)
        self.provider, self.agent = provider, agent

    def handle(self, log_line):
        rule = rule_based_triage(log_line)                               # #B
        signature = signature_of(log_line)
        self.count_line(signature, log_line)
        if not start_if_new_signature(log_line, self.cache):             # #C
            return None
        token = usage.current_signature.set(signature)
        started = time.perf_counter()
        try:
            decision = ask_model(
                agent=self.agent, task=build_triage_prompt(log_line, []),
                timeout=config.TRIAGE_TIMEOUT_S, min_confidence=config.MIN_CONFIDENCE,
                fallback=rule, retries=config.RETRIES, provider=self.provider,
                domain_check=lambda d: matches_emitting_service(d, log_line))
        finally:
            usage.current_signature.reset(token)
        decision.trace["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        decision = sev1_rule_check(decision, rule)                       # #D
        record = decision_record(decision)
        self.send(config.DECISIONS_TOPIC, signature, record)
        self.insert("triage_decisions", audit_record(
            decision, log_line=log_line, signature=signature, agent=self.agent, rule=rule))
        if decision.source == "model":            # fallback decisions are not cached
            self.cache.set(signature, record)
        return record


COUNT_LINE_SQL = """
INSERT INTO triage_line_counts (signature, lines, first_seen, last_seen)
VALUES (%s, 1, now(), now())
ON CONFLICT (signature) DO UPDATE
SET lines = triage_line_counts.lines + 1, last_seen = now()"""


def main():
    from confluent_kafka import Consumer, KafkaException, Producer

    import db
    usage.set_sink(db.usage_sink)
    db.conn()
    producer = Producer({"bootstrap.servers": config.KAFKA_BOOTSTRAP, "acks": "all"})

    def send(topic, key, value):
        producer.produce(topic, key=key.encode(), value=json.dumps(value).encode())
        if producer.flush(10) != 0:
            raise RuntimeError("decision not delivered")

    def count_line(signature, line):
        try:
            db.query(COUNT_LINE_SQL, (signature,))
        except Exception as exc:
            print(f"line count failed: {exc}", file=sys.stderr)

    worker = TriageWorker(cache=DecisionCache(config.REDIS_URL, config.CACHE_TTL_S),
                          send=send, insert=db.insert, count_line=count_line)
    consumer = Consumer({"bootstrap.servers": config.KAFKA_BOOTSTRAP,
                         "group.id": config.CONSUMER_GROUP,
                         "enable.auto.commit": False,
                         "auto.offset.reset": "earliest"})
    consumer.subscribe([config.SOURCE_TOPIC])
    running = True

    def stop(*_):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM, stop)
    print(f"triage worker: provider={config.MODEL_PROVIDER} model={config.TRIAGE_MODEL} "
          f"effort={config.TRIAGE_EFFORT} embeddings={config.EMBEDDING_PROVIDER}", flush=True)
    while running:
        message = consumer.poll(1.0)
        if message is None:
            continue
        if message.error():
            print(f"kafka: {message.error()}", file=sys.stderr)
            continue
        log_line = message.value().decode("utf-8", "replace")
        record = worker.handle(log_line)
        if record is not None:
            print(json.dumps({"decision": record}), flush=True)
        try:
            consumer.commit(message, asynchronous=False)                 # #E
        except KafkaException as exc:
            print(f"commit failed: {exc}", file=sys.stderr)
    consumer.close()


if __name__ == "__main__":
    main()
