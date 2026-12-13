"""The investigation agent's read-only tools and its platform context.

Every tool reads; none writes. A tool name the model invents is not in
READ_ONLY_TOOLS and fails in code (listing 6.3, #B).
"""
import json
import time
from collections import Counter

import httpx
from confluent_kafka import Consumer, TopicPartition

from common import config, db
from opsquery.ask import ask_telemetry as _ask_telemetry


def _prom_range(expr, minutes=15, step="15s"):
    end = time.time()
    r = httpx.get(f"{config.PROMETHEUS_URL}/api/v1/query_range",
                  params={"query": expr, "start": end - minutes * 60, "end": end, "step": step},
                  timeout=5).json()
    return r.get("data", {}).get("result", [])


def _series_summary(result):
    out = []
    for s in result:
        vals = [float(v[1]) for v in s["values"] if v[1] not in ("NaN", "+Inf", "-Inf")]
        if vals:
            out.append({"labels": {k: v for k, v in s["metric"].items() if k not in ("job", "instance")},
                        "max": round(max(vals), 3), "last": round(vals[-1], 3),
                        "first": round(vals[0], 3)})
    return out


# ---------------------------------------------------------------- tools

def pool_metrics(service="orders", minutes=15):
    """Connection-pool usage and waiting requests over the last minutes."""
    return {"in_use": _series_summary(_prom_range("max(orders_pool_in_use)", minutes)),
            "waiting": _series_summary(_prom_range("max(orders_pool_waiting)", minutes)),
            "pool_size": config.POOL_SIZE}


def recent_deploys(service=None, hours=24):
    rows = db.query("SELECT service, version, change, at FROM deploys WHERE at > now() - %s::interval"
                    + (" AND service = %s" if service else "") + " ORDER BY at DESC LIMIT 10",
                    (f"{int(hours)} hours", service) if service else (f"{int(hours)} hours",))
    return {"deploys": rows, "hours": hours}


def get_order(order_id):
    row = db.one("SELECT order_id, status, attempts, source, trace_id, updated_at FROM orders"
                 " WHERE order_id = %s", (str(order_id),))
    return {"order": row, "in_dead_letter_topic": str(order_id) in dlq_order_ids()}


def search_errors(service=None, minutes=15, contains=None):
    """Error lines grouped by service and signature, with sample trace and order IDs."""
    sql = ("SELECT service, signature, count(*) AS n, min(at) AS first, max(at) AS last,"
           " (array_agg(trace_id) FILTER (WHERE trace_id IS NOT NULL))[1:3] AS traces,"
           " (array_agg(DISTINCT order_id) FILTER (WHERE order_id IS NOT NULL))[1:5] AS orders"
           " FROM error_logs WHERE at > now() - %s::interval")
    params = [f"{int(minutes)} minutes"]
    if service:
        sql += " AND service = %s"
        params.append(service)
    if contains:
        sql += " AND message ILIKE %s"
        params.append(f"%{contains}%")
    sql += " GROUP BY service, signature ORDER BY n DESC LIMIT 12"
    return {"groups": db.query(sql, params)}


def get_trace(trace_id):
    """Spans of one trace from Jaeger: service, name, error, duration and links."""
    data = httpx.get(f"{config.JAEGER_URL}/api/traces/{trace_id}", timeout=5).json().get("data", [])
    if not data:
        return {"trace_id": trace_id, "spans": []}
    t = data[0]
    procs = {k: v["serviceName"] for k, v in t["processes"].items()}
    spans = []
    for s in sorted(t["spans"], key=lambda s: s["startTime"]):
        tags = {x["key"]: x["value"] for x in s.get("tags", [])}
        spans.append({"span_id": s["spanID"], "service": procs.get(s["processID"]),
                      "name": s["operationName"], "error": bool(tags.get("error")),
                      "duration_ms": round(s["duration"] / 1000, 1),
                      "status": tags.get("otel.status_description"),
                      "order.id": tags.get("order.id")})
    return {"trace_id": trace_id, "spans": spans[:40]}


def _v3_search(service, minutes, limit=300):
    """Traces of one service from Jaeger's v3 API (OTLP JSON), as lists of spans."""
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    now = time.time()
    r = httpx.get(f"{config.JAEGER_URL}/api/v3/traces",
                  params={"query.service_name": service,
                          "query.start_time_min": time.strftime(fmt, time.gmtime(now - minutes * 60)),
                          "query.start_time_max": time.strftime(fmt, time.gmtime(now + 5)),
                          "query.num_traces": limit}, timeout=10)
    if r.status_code == 404:
        return []
    traces = {}
    for rs in (r.json().get("result") or {}).get("resourceSpans", []):
        res = {a["key"]: _otlp_value(a["value"]) for a in rs.get("resource", {}).get("attributes", [])}
        for ss in rs.get("scopeSpans", []):
            for sp in ss.get("spans", []):
                attrs = {a["key"]: _otlp_value(a["value"]) for a in sp.get("attributes", [])}
                code = (sp.get("status") or {}).get("code")
                traces.setdefault(sp["traceId"], []).append({
                    "service": res.get("service.name"), "name": sp.get("name"), "attrs": attrs,
                    "error": code in (2, "STATUS_CODE_ERROR")})
    return list(traces.values())


def _otlp_value(v):
    for k in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if k in v:
            return v[k]
    return None


def compare_dimensions(service="gateway", minutes=15):
    """Span attributes whose values differ most between failing and normal traces. No model."""
    fail, base = Counter(), Counter()
    nf = nb = 0
    for spans in _v3_search(service, minutes):
        dims, failed = set(), False
        for s in spans:
            failed |= s["error"]
            dims.add(f"service.name={s['service']}")
            dims.add(f"span={s['name']}")
            for k in ("http.response.status_code", "server.address", "error.type",
                      "messaging.destination.name", "shipping.tier"):
                if k in s["attrs"]:
                    dims.add(f"{k}={s['attrs'][k]}")
        if failed:
            nf += 1
            fail.update(dims)
        else:
            nb += 1
            base.update(dims)
    ranked = []
    for d in set(fail) | set(base):
        fs, bs = fail[d] / nf if nf else 0, base[d] / nb if nb else 0
        ranked.append({"dimension": d, "in_failing": round(fs, 2), "in_baseline": round(bs, 2),
                       "difference": round(fs - bs, 2)})
    ranked.sort(key=lambda r: abs(r["difference"]), reverse=True)
    return {"failing_traces": nf, "baseline_traces": nb, "top": ranked[:8]}


def recent_events(topic, limit=20):
    if topic not in (config.FULFILLMENT_FAILED_TOPIC, config.DLQ_TOPIC, config.TRIAGE_TOPIC,
                     config.PATTERNS_TOPIC):
        return {"error": "topic not readable by this tool"}
    return {"topic": topic, "events": _tail(topic, limit)}


def triage_decisions(minutes=60):
    return {"decisions": db.query("SELECT id, service, signature, severity, owner FROM"
                                  " triage_decisions WHERE at > now() - %s::interval ORDER BY id",
                                  (f"{int(minutes)} minutes",))}


def ask_telemetry(question):
    """A checked query through /ops/query's function. Two model calls."""
    out = _ask_telemetry(question, context=_context_cache.get("text", ""),
                         component="investigation-agent")
    return {k: out.get(k) for k in ("answer", "source", "reason", "queries", "dashboard")} | \
        {"evidence": (out.get("evidence") or [])[:12]}


READ_ONLY_TOOLS = {
    "pool_metrics": pool_metrics, "recent_deploys": recent_deploys, "get_order": get_order,
    "search_errors": search_errors, "get_trace": get_trace,
    "compare_dimensions": compare_dimensions, "recent_events": recent_events,
    "triage_decisions": triage_decisions, "ask_telemetry": ask_telemetry,
}
TOOL_HELP = """- search_errors(service?, minutes=15, contains?): error lines grouped by signature, with trace and order IDs
- get_trace(trace_id): the spans of one trace, in order, with errors
- compare_dimensions(service="gateway", minutes=15): span attributes that differ most between failing and normal traces
- pool_metrics(service="orders", minutes=15): Orders connection-pool usage and waiting requests
- recent_deploys(service?, hours=24): deploys in the window
- get_order(order_id): an order's status and whether it sits in orders.confirmed.dlq
- recent_events(topic, limit=20): topic is fulfillment.failed, orders.confirmed.dlq or triage.decisions
- triage_decisions(minutes=60): the triage worker's per-signature decisions
- ask_telemetry(question): a plain-language question answered from Prometheus and error_logs (costs two model calls)"""


# ---------------------------------------------------------------- Kafka reads

def _tail(topic, limit):
    c = Consumer({"bootstrap.servers": config.KAFKA_BOOTSTRAP, "group.id": "investigator-reader",
                  "enable.auto.commit": False})
    try:
        md = c.list_topics(topic, timeout=5).topics[topic]
        out = []
        for p in md.partitions:
            low, high = c.get_watermark_offsets(TopicPartition(topic, p), timeout=5)
            start = max(low, high - limit)
            if high <= start:
                continue
            c.assign([TopicPartition(topic, p, start)])
            while True:
                m = c.poll(2)
                if m is None or m.error():
                    break
                try:
                    v = json.loads(m.value())
                except Exception:
                    v = m.value().decode(errors="replace")[:200]
                out.append({"key": (m.key() or b"").decode(), "value": v, "offset": m.offset()})
                if m.offset() >= high - 1:
                    break
        return out[-limit:]
    finally:
        c.close()


def dlq_order_ids():
    return {e["key"] for e in _tail(config.DLQ_TOPIC, 500)}


# ---------------------------------------------------------------- platform context

_context_cache = {}


def topology():
    """Which service calls which, from Jaeger's dependency view, else the registry."""
    try:
        deps = httpx.get(f"{config.JAEGER_URL}/api/dependencies",
                         params={"endTs": int(time.time() * 1000), "lookback": 3600 * 1000},
                         timeout=5).json().get("data") or []
        edges = [f"{d['parent']} -> {d['child']}" for d in deps if d["parent"] != d["child"]]
        if edges:
            return edges, "traces"
    except Exception:
        pass
    rows = db.query("SELECT id, calls FROM capabilities")
    return [f"{r['id']} -> {c}" for r in rows for c in r["calls"]], "registry"


def platform_context(service):
    caps = db.query("SELECT id, kind, owner, description, does_not FROM capabilities ORDER BY id")
    edges, edge_source = topology()
    deploys = db.query("SELECT service, version, change, at FROM deploys"
                       " WHERE at > now() - interval '24 hours' ORDER BY at DESC LIMIT 5")
    incidents = db.query("SELECT title, service, cause, started_at FROM incidents"
                         " ORDER BY started_at DESC LIMIT 3")
    lines = ["Services (registry):"]
    for c in caps:
        lines.append(f"- {c['id']} ({c['kind']}, owner {c['owner']}): {c['description'].strip()}"
                     f" Does NOT: {(c['does_not'] or '').strip()}")
    lines.append(f"Calls ({edge_source}): " + (", ".join(edges) or "none recorded"))
    lines.append("Deploys in the last 24 hours: " +
                 (", ".join(f"{d['service']} {d['version']}" for d in deploys) or "none"))
    lines.append("Confirmed incidents: " +
                 ("; ".join(f"{i['title']} ({i['service']})" for i in incidents) or "none recorded"))
    text = "\n".join(lines)
    _context_cache["text"] = text
    return {"text": text, "owners": {c["id"]: c["owner"] for c in caps}, "edges": edges}
