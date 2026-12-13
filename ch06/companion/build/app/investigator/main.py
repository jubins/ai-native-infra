"""The investigation agent (listings 6.1 and 6.3, section 6.5).

It reads alerts.firing in its own consumer group. A burn-rate page starts
an investigation; the page itself never waits for it. The agent groups
error lines, asks read-only tools what it needs, and writes an incident
candidate. Code sets the severity floor, names owners from the registry,
checks every team it notifies and every order it asks to reprocess. The
only action it takes is publishing a request to orders.reprocess_requested.
"""
import json
import re
import time

from opentelemetry.trace import SpanKind, Status, StatusCode

from common import bus, config, db, telemetry
from common.model import ask_model
from investigator import correlate, tools
from investigator.rules import SEV_ORDER, confirmed_links, more_severe, severity_floor

tracer = telemetry.setup("investigation-agent")
log = telemetry.log

STEP_PROMPT = """You are the investigation agent for an e-commerce platform. An alert paged
the owning team. Find out what is failing, where it started, how urgent it is and who
needs to know, by calling read-only tools. You cannot page, silence, restart, retry
or change anything. Grouping shows what happened together, not what caused what:
test a cause against more data before you name it.

Platform context:
{context}

Tools:
{tools}

Evidence so far (oldest first):
{evidence}

Step {step} of at most {max_steps}.{last_step} Keep the hypothesis to one sentence. Either call one tool:
{{"done": false, "hypothesis": "...", "tool": "<name>", "args": {{...}}}}
or finish:
{{"done": true, "summary": "<three sentences: what is failing, where it started, what customers see>",
  "cause_service": "<service>", "severity": "SEV1|SEV2|SEV3|SEV4",
  "notify_services": ["<other services whose teams should know>"],
  "next_step": "<one sentence for the on-call engineer>",
  "reprocess_order_ids": ["<orders that failed only because of this cause>"]}}
Answer with JSON only."""


def _next_step_ok(v):
    if not isinstance(v, dict) or "done" not in v:
        return "no_done_field"
    if v["done"]:
        return None if v.get("summary") and v.get("severity") in SEV_ORDER else "incomplete_finish"
    return None if isinstance(v.get("tool"), str) and isinstance(v.get("args", {}), dict) else "no_tool"


def _lines(since):
    """Error lines of this episode: from a few minutes before the alert started."""
    return db.query("SELECT service, signature, trace_id, span_id, order_id, at FROM error_logs"
                    " WHERE at > greatest(%s::timestamptz - interval '5 minutes',"
                    " now() - %s::interval) ORDER BY at", (since, f"{config.WINDOW_MIN} minutes"))


def _short(x, n=2500):
    s = json.dumps(x, default=str)
    return s if len(s) <= n else s[:n] + "...(truncated)"


def investigate(alert):
    started = time.monotonic()
    deadline = started + config.DEADLINE_S
    service = alert["labels"].get("service", "unknown")
    with tracer.start_as_current_span("invoke_agent investigation-agent", kind=SpanKind.INTERNAL) as span:
        span.set_attribute("gen_ai.operation.name", "invoke_agent")
        span.set_attribute("gen_ai.agent.name", "investigation-agent")
        span.set_attribute("app.alertname", alert["labels"].get("alertname", ""))
        context = tools.platform_context(service)                                 # A
        evidence = [{"alert": {"labels": alert["labels"], "startsAt": alert.get("startsAt"),
                               "summary": alert.get("annotations", {}).get("summary")}}]
        tool_calls, final, last_raw, reason = [], None, None, None
        groups = None
        steps = 0
        for step in range(1, config.MAX_STEPS + 1):
            plan = ask_model(STEP_PROMPT.format(context=context["text"], tools=tools.TOOL_HELP,
                                                evidence="\n".join(_short(e) for e in evidence),
                                                step=step, max_steps=config.MAX_STEPS,
                                                last_step=(" This is the last step: finish now."
                                                           if step == config.MAX_STEPS else "")),
                             schema=_next_step_ok, fallback={"done": True, "stop": True},
                             timeout=config.STEP_TIMEOUT_S, max_tokens=1500, step=f"step_{step}")
            steps = step
            last_raw = plan.raw or last_raw
            if plan.source == "fallback":
                reason = plan.reason
                break
            if groups is None:                     # group once the model has answered
                groups = correlate.correlate(_lines(alert.get("startsAt")), use_embeddings=True, use_model=True)
                evidence.append({"error_groups": [g.as_dict() for g in groups[:6]]})
            if plan.value["done"]:
                final = plan.value
                break
            if time.monotonic() > deadline:
                reason = "deadline"
                break
            name, args = plan.value["tool"], plan.value.get("args") or {}
            with tracer.start_as_current_span(f"execute_tool {name}", kind=SpanKind.INTERNAL) as ts:
                ts.set_attribute("gen_ai.operation.name", "execute_tool")
                ts.set_attribute("gen_ai.tool.name", name)
                t0 = time.perf_counter()
                try:
                    result = tools.READ_ONLY_TOOLS[name](**args)                       # B
                except KeyError:
                    result = {"error": f"no such tool: {name}"}
                    ts.set_status(Status(StatusCode.ERROR, "unknown tool"))
                except TypeError as exc:
                    result = {"error": f"bad arguments: {exc}"}
                except Exception as exc:
                    result = {"error": f"{type(exc).__name__}: {exc}"[:300]}
                tool_calls.append({"step": step, "tool": name, "args": args,
                                   "hypothesis": plan.value.get("hypothesis"),
                                   "ms": round((time.perf_counter() - t0) * 1000, 1)})
            evidence.append({"step": step, "tool": name, "args": args, "result": result})
        if groups is None:                         # model never answered: traces and signatures only
            groups = correlate.correlate(_lines(alert.get("startsAt")), use_embeddings=False, use_model=False)
        if final is None and reason is None:
            reason = "max_steps"
        return build_candidate(alert, context, groups, final, tool_calls, steps, last_raw,
                               final is not None, reason,
                               (time.monotonic() - started) * 1000)                      # C


def build_candidate(alert, context, groups, final, tool_calls, steps, raw, from_model, reason,
                    duration_ms):
    service = alert["labels"].get("service", "unknown")
    floor = severity_floor(alert, config.WINDOW_MIN)
    owners = [context["owners"].get(service, service)]
    alerts = db.query("SELECT DISTINCT fingerprint, alertname FROM alert_history WHERE status = 'firing'"
                      " AND at > %s::timestamptz - interval '1 minute'", (alert.get("startsAt"),))
    decisions = [r["id"] for r in db.query("SELECT id FROM triage_decisions WHERE at > now() -"
                                           " %s::interval", (f"{config.WINDOW_MIN} minutes",))]
    trace_ids = sorted({t for g in groups[:6] for t in g.trace_ids[:5]})
    notify, requests, next_step = [], [], None
    if from_model:
        severity = more_severe(floor, final["severity"])          # never below the floor
        named = [s for s in final.get("notify_services") or [] if s in context["owners"]]
        notify = sorted({context["owners"][s] for s in confirmed_links(service, named, groups)}
                        - set(owners))
        summary, next_step = final["summary"], final.get("next_step")
        failed = tools.dlq_order_ids()
        for oid in dict.fromkeys(str(o) for o in final.get("reprocess_order_ids") or []):
            row = db.one("SELECT status FROM orders WHERE order_id = %s", (oid,))
            if row and row["status"] == "failed" and oid in failed:
                requests.append(oid)
        source = "model"
    else:
        severity = floor
        summary = " ".join(g.summary for g in groups[:3]) or "No error lines in the window."
        source = "fallback"
    cand = db.one(
        "INSERT INTO incident_candidates (service, severity, severity_floor, owners, notify, summary,"
        " next_step, groups, alert_fingerprints, triage_decision_ids, trace_ids, tool_calls, requests,"
        " model, prompt_version, raw_response, source, reason, steps, duration_ms)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (service, severity, floor, owners, notify, summary, next_step,
         db.jsonb([g.as_dict() for g in groups[:8]]), [a["fingerprint"] for a in alerts],
         decisions, trace_ids, db.jsonb(tool_calls), db.jsonb(requests), config.MODEL_NAME,
         config.PROMPT_VERSION, raw, source, reason, steps, round(duration_ms, 1)))
    cid = cand["id"]
    p = bus.producer()
    for oid in requests:                                            # one request per order
        bus.send(p, config.REPROCESS_TOPIC, oid,
                 {"order_id": oid, "candidate_id": cid, "reason": summary[:300]},
                 headers=telemetry.inject_headers())
    bus.send(p, config.INCIDENTS_TOPIC, service,
             {"candidate_id": cid, "service": service, "severity": severity, "owners": owners,
              "notify": notify, "summary": summary, "source": source})
    p.flush(10)
    names = ", ".join(sorted({a["alertname"] for a in alerts}))
    db.execute("UPDATE pages SET note = %s WHERE note IS NULL AND at > %s::timestamptz - interval '1 minute'",
               (f"incident candidate {cid} ({severity}): {summary[:200]} Related alerts: {names}",
                alert.get("startsAt")))
    log.info("candidate %s: %s %s owners=%s notify=%s requests=%s source=%s steps=%s",
             cid, service, severity, owners, notify, requests, source, steps)
    return cid


def run():
    c = bus.consumer("investigation-agent", [config.ALERTS_TOPIC])
    seen = set()
    while True:
        m = c.poll(1.0)
        if m is None or m.error():
            continue
        a = json.loads(m.value())
        labels = a.get("labels", {})
        key = (labels.get("alertname"), labels.get("service"), a.get("startsAt"))
        if (a.get("status") == "firing" and labels.get("kind") == "burn_rate"
                and labels.get("severity") == "page" and key not in seen):
            seen.add(key)
            # Alerts that share an episode start one investigation.
            busy = db.one("SELECT id FROM incident_candidates WHERE service = %s AND at >"
                          " %s::timestamptz", (labels.get("service"), a.get("startsAt")))
            if busy is None:
                try:
                    investigate(a)
                except Exception as exc:
                    log.exception("investigation failed: %s", exc)
        c.commit(message=m, asynchronous=False)


if __name__ == "__main__":
    run()
