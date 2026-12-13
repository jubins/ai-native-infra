"""ask_telemetry (listing 6.4): a question in plain language, answered with
evidence from telemetry, or a dashboard link with the reason.
"""
import json
import time
import urllib.parse

import httpx

from common import config, db
from common.model import ask_model
from . import checks

DESCRIPTIONS = {
    "http_requests_total": "Requests served, by service, route and HTTP status code (label code).",
    "log_errors_total": "ERROR lines written, by service.",
    "orders_pool_in_use": "Orders Postgres connections checked out of the pool of 20.",
    "orders_pool_waiting": "Requests waiting for an Orders database connection.",
    "gen_ai_calls_total": "Model calls by component, kind and source (model or fallback).",
    "burn_rate:orders_requests:5m": "Orders availability SLO burn rate over 5 minutes (1 = on budget).",
    "burn_rate:orders_requests:30m": "Orders SLO burn rate over 30 minutes.",
    "burn_rate:orders_requests:1h": "Orders SLO burn rate over 1 hour.",
    "burn_rate:orders_requests:6h": "Orders SLO burn rate over 6 hours.",
    "error_ratio:orders_requests:5m": "Share of /orders/* requests failing at the gateway, 5 minutes.",
    "ALERTS": "Alerts currently pending or firing, by alertname and labels.",
}
_catalog = {"at": 0, "value": None}


def catalog():
    """Metrics and labels the platform exposes, with one-line descriptions."""
    if _catalog["value"] and time.time() - _catalog["at"] < 60:
        return _catalog["value"]
    metrics, labels = dict(DESCRIPTIONS), {"service", "route", "code", "component", "kind",
                                           "source", "alertname", "alertstate", "team",
                                           "severity", "slo", "job", "instance"}
    try:
        names = httpx.get(f"{config.PROMETHEUS_URL}/api/v1/label/__name__/values", timeout=3).json()
        for n in names.get("data", []):
            metrics.setdefault(n, "")
        labels |= set(httpx.get(f"{config.PROMETHEUS_URL}/api/v1/labels", timeout=3).json()
                      .get("data", []))
    except Exception:
        pass
    labels.discard("__name__")
    _catalog.update(at=time.time(), value=(metrics, labels))
    return metrics, labels


def catalog_text():
    metrics, labels = catalog()
    lines = [f"- {m}: {d}" if d else f"- {m}" for m, d in sorted(metrics.items())
             if not m.startswith(("scrape_", "up", "target_info", "otelcol"))]
    return ("Metrics:\n" + "\n".join(lines) + "\nLabels: " + ", ".join(sorted(labels)) +
            "\nLog table error_logs(at timestamptz, service text, message text, signature text,"
            " trace_id text, span_id text, order_id text)")


def dashboard_link(question, reason, expr="burn_rate:orders_requests:5m"):
    link = (f"{config.PROMETHEUS_PUBLIC_URL}/graph?g0.expr={urllib.parse.quote(expr)}"
            f"&g0.range_input=1h&g0.tab=0")
    return {"answer": None, "dashboard": link, "reason": reason, "source": "fallback",
            "queries": [], "evidence": []}


def _queries_ok(v):
    if not isinstance(v, dict) or not isinstance(v.get("queries"), list) or not v["queries"]:
        return "no_queries"
    for q in v["queries"]:
        if q.get("type") not in ("promql", "sql") or not isinstance(q.get("query"), str):
            return "bad_query_item"
    return None


QUERY_PROMPT = """You turn an engineer's question about a running e-commerce platform into
read-only telemetry queries. Use only the metrics, labels and the error_logs table below.

{catalog}

Platform context:
{context}

Question: {question}

Answer with JSON only:
{{"queries": [{{"type": "promql", "query": "...", "range_minutes": 15}},
              {{"type": "sql", "query": "SELECT ... FROM error_logs WHERE at > now() - interval '15 minutes' ..."}}]}}
Use at most three queries. PromQL runs as a range query over range_minutes (at most 360)."""

EXPLAIN_PROMPT = """Question: {question}

Rows returned by the checked queries (each row has an id):
{rows}

Answer the question in at most four sentences using only these rows. Cite row ids
in square brackets, such as [r2]. If the rows cannot answer it, say so.
Answer with JSON only: {{"answer": "...", "cited": ["r1"]}}"""


def run_promql(expr, minutes):
    end = time.time()
    r = httpx.get(f"{config.PROMETHEUS_URL}/api/v1/query_range",
                  params={"query": expr, "start": end - minutes * 60, "end": end, "step": "15s",
                          "timeout": f"{int(config.QUERY_TIMEOUT_S)}s"},
                  timeout=config.QUERY_TIMEOUT_S + 1)
    data = r.json()
    if data.get("status") != "success":
        raise ValueError(data.get("error", "query failed"))
    return data["data"]["result"]


def run_sql(sql):
    with db.conn().transaction():
        with db.conn().cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SET LOCAL ROLE ops_reader")
            cur.execute(f"SET LOCAL statement_timeout = {int(config.QUERY_TIMEOUT_S * 1000)}")
            cur.execute(f"SELECT * FROM ({sql.strip().rstrip(';')}) q LIMIT 200")
            return cur.fetchall()


def _rows(results):
    """Flatten query results into short rows with ids."""
    rows = []
    for qi, (q, res) in enumerate(results):
        if q["type"] == "promql":
            for s in res[:20]:
                vals = [float(v[1]) for v in s.get("values", []) if v[1] not in ("NaN", "+Inf", "-Inf")]
                if not vals:
                    continue
                rows.append({"id": f"r{len(rows) + 1}", "query": qi, "series": s["metric"],
                             "last": round(vals[-1], 4), "max": round(max(vals), 4),
                             "min": round(min(vals), 4), "points": len(vals)})
        else:
            for row in res[:30]:
                rows.append({"id": f"r{len(rows) + 1}", "query": qi,
                             **{k: (str(v)[:200] if v is not None else None) for k, v in row.items()}})
    return rows


def table_of(rows):
    return "; ".join(json.dumps({k: v for k, v in r.items() if k != "query"}, default=str)
                     for r in rows[:8])


def ask_telemetry(question, context="", component="ops-query"):
    metrics, labels = catalog()
    draft = ask_model(QUERY_PROMPT.format(catalog=catalog_text(), context=context or "(none)",
                                          question=question),
                      schema=_queries_ok, fallback=None, timeout=20, max_tokens=1000,
                      component=component, step="ops_query_draft")
    if draft.value is None:
        out = dashboard_link(question, draft.reason or "no_draft")
        _audit(question, [], out["reason"], 0, None, "fallback")
        return out
    queries = draft.value["queries"][:3]
    for q in queries:
        if q["type"] == "promql":
            problem = checks.check_promql(q["query"], metrics, labels, config.MAX_RANGE_S,
                                          int(q.get("range_minutes", 15)))
        else:
            problem = checks.check_sql(q["query"])
        if problem:
            out = dashboard_link(question, problem)
            _audit(question, queries, problem, 0, None, "fallback")
            return out
    try:
        results = []
        for q in queries:
            if q["type"] == "promql":
                res = run_promql(q["query"], int(q.get("range_minutes", 15)))
                if len(res) > config.MAX_SERIES:
                    out = dashboard_link(question, "too_many_series")
                    _audit(question, queries, "too_many_series", 0, None, "fallback")
                    return out
            else:
                res = run_sql(q["query"])
            results.append((q, res))
    except Exception as exc:
        out = dashboard_link(question, f"query_failed:{type(exc).__name__}")
        _audit(question, queries, out["reason"], 0, None, "fallback")
        return out
    rows = _rows(results)
    links = [f"{config.PROMETHEUS_PUBLIC_URL}/graph?g0.expr={urllib.parse.quote(q['query'])}"
             f"&g0.range_input={int(q.get('range_minutes', 15))}m"
             for q in queries if q["type"] == "promql"]
    if not rows:
        out = {"answer": "no data", "source": "model", "reason": "empty_result",
               "queries": queries, "evidence": [], "graphs": links}
        _audit(question, queries, "ok", 0, "no data", "model")
        return out
    expl = ask_model(EXPLAIN_PROMPT.format(question=question,
                                           rows=json.dumps(rows, default=str)[:6000]),
                     schema=lambda v: None if isinstance(v, dict) and v.get("answer") else "no_answer",
                     fallback={"answer": table_of(rows), "cited": []}, timeout=20, max_tokens=800,
                     component=component, step="ops_query_explain")
    out = {"answer": expl.value["answer"], "source": expl.source, "reason": expl.reason,
           "queries": queries, "evidence": rows, "graphs": links}
    _audit(question, queries, "ok", len(rows), out["answer"], expl.source)
    return out


def _audit(question, queries, check_result, n, answer, source):
    try:
        db.execute("INSERT INTO ops_queries (question, queries, check_result, rows_returned, answer,"
                   " source) VALUES (%s,%s,%s,%s,%s,%s)",
                   (question, db.jsonb(queries), check_result, n, answer, source))
    except Exception:
        pass
