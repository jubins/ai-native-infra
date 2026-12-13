"""The rule proposer (listing 6.2). Run on a schedule; here, on demand.

It learns from what engineers did with past alerts, never from its own
groupings. The model proposes rules; code backtests them against recorded
history, and a rule that would have stayed silent during a confirmed
incident never reaches a reviewer.
"""
import json
import time

import httpx
import yaml

from common import config, db, telemetry
from common.model import ask_model
from opsquery import ask as opsask, checks

telemetry.setup("rule-proposer")
log = telemetry.log

PROMPT = """You review the alert rules of an e-commerce platform. Here is what happened to each
alert over the recorded history: how often it fired, whether a page followed, and whether
engineers confirmed or rejected an incident for it.

{history}

Current rules (Prometheus):
{rules}

Metrics you may use:
{catalog}

Propose at most two replacement or new rules that page on what customers notice (symptoms)
instead of causes, using the recording rules where they exist. Keep each rule's team label.
Answer with JSON only:
{{"why": "<two sentences>", "rules": [{{"alert": "...", "expr": "...", "for": "0m",
  "labels": {{"team": "...", "service": "...", "severity": "page"}}, "replaces": ["<alertname>"]}}]}}"""


def history():
    rows = db.query("""
        SELECT a.alertname, a.team, count(DISTINCT a.starts_at) AS episodes,
               (SELECT count(*) FROM pages p WHERE p.alertname = a.alertname) AS pages,
               (SELECT count(*) FROM incident_candidates c WHERE a.fingerprint = ANY(c.alert_fingerprints)
                  AND c.status = 'declared') AS declared,
               (SELECT count(*) FROM incident_candidates c WHERE a.fingerprint = ANY(c.alert_fingerprints)
                  AND c.status = 'rejected') AS rejected
        FROM alert_history a WHERE a.status = 'firing' AND a.at > now() - interval '7 days'
        GROUP BY a.alertname, a.team, a.fingerprint ORDER BY a.alertname""")
    return rows


def history_hours():
    try:
        start = httpx.get(f"{config.PROMETHEUS_URL}/api/v1/status/runtimeinfo", timeout=3) \
            .json()["data"]["startTime"]
        import datetime
        t = datetime.datetime.fromisoformat(start.replace("Z", "+00:00"))
        return min(7 * 24, (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds() / 3600)
    except Exception:
        return 1.0


def fired_episodes(expr, hours):
    end = time.time()
    res = httpx.get(f"{config.PROMETHEUS_URL}/api/v1/query_range",
                    params={"query": expr, "start": end - hours * 3600, "end": end,
                            "step": "30s"}, timeout=20).json()["data"]["result"]
    times = sorted({float(v[0]) for s in res for v in s["values"]})
    episodes, prev = [], None
    for t in times:
        if prev is None or t - prev > 60:
            episodes.append(t)
        prev = t
    return episodes, times


def backtest(rules, hours):                                                     # B
    new_pages, missed, active = 0, [], []
    for r in rules:
        eps, times = fired_episodes(r["expr"], hours)
        new_pages += len(eps)
        active.extend(times)
    for inc in db.query("SELECT id, started_at, coalesce(resolved_at, now()) AS ended FROM incidents"
                        " WHERE started_at > now() - %s::interval", (f"{int(hours * 60)} minutes",)):
        a, b = inc["started_at"].timestamp(), inc["ended"].timestamp()
        if not any(a <= t <= b for t in active):
            missed.append(inc["id"])
    replaced = {n for r in rules for n in r.get("replaces", [])}
    old = db.one("SELECT count(*) AS n FROM pages WHERE alertname = ANY(%s)"
                 " AND at > now() - %s::interval", (list(replaced), f"{int(hours * 60)} minutes"))["n"]
    return old, new_pages, missed


def main():
    metrics, labels = opsask.catalog()
    rules_text = open("/rules/rules.yml").read() if __import__("os").path.exists("/rules/rules.yml") else ""
    res = ask_model(PROMPT.format(history=json.dumps(history(), default=str), rules=rules_text[:4000],
                                  catalog=opsask.catalog_text()[:3000]),
                    schema=lambda v: None if isinstance(v, dict) and v.get("rules") else "no_rules",
                    fallback=None, timeout=30, max_tokens=900, step="propose")
    if res.value is None:
        print(f"no proposal ({res.reason})")
        return
    rules = res.value["rules"][:2]
    for r in rules:
        problem = checks.check_promql(r.get("expr", ""), metrics, labels, 30 * 86400)
        if problem:
            db.execute("INSERT INTO rule_proposals (rules, why, status, reason) VALUES (%s,%s,'rejected',%s)",
                       (yaml.safe_dump(rules), res.value.get("why"), f"check:{problem}"))
            print(f"rejected: {problem}")
            return
    hours = history_hours()
    old, new, missed = backtest(rules, hours)
    status = "rejected" if missed else "for_review"                                   # C
    reason = "silent during a confirmed incident" if missed else None
    db.execute("INSERT INTO rule_proposals (rules, why, status, pages_before, pages_after, reason,"
               " window_days) VALUES (%s,%s,%s,%s,%s,%s,%s)",
               (yaml.safe_dump(rules, sort_keys=False), res.value.get("why"), status, old, new,
                reason, round(hours / 24, 3)))                                          # D
    print(yaml.safe_dump(rules, sort_keys=False))
    print(f"status={status} pages_before={old} pages_after={new} history={hours:.2f}h"
          f" (the backtest window is shorter than seven days on a new stack)")


if __name__ == "__main__":
    main()
