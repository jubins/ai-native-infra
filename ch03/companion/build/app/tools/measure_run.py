"""Report the measured cost of a run.

    python -m tools.measure_run            # everything recorded so far
    python -m tools.measure_run --reset    # clear before a new measured run

Two sources:
- model_usage: every ask_model and embed call, with tokens and latency
  (contract_job, agent_fix, index_catalog, catalog_search)
- the gateway's /internal/stats: time spent on the contract check (bundle
  lookup, validation, mapping) and the gateway's own time per request
  excluding the upstream wait. These are the numbers to put beside the
  chapter's "roughly 4 milliseconds" in section 3.2.1.
"""
import argparse

import httpx

from common import config, db


def _f(v, w, d=0):
    return f"{'-':>{w}}" if v is None else f"{float(v):>{w}.{d}f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    if args.reset:
        db.execute("DELETE FROM model_usage")
        try:
            httpx.get(f"{config.GATEWAY_URL}/internal/stats", params={"reset": "true"}, timeout=5)
        except httpx.HTTPError:
            pass
        print("model_usage and gateway stats cleared")
        return

    rows = db.query("""
        SELECT job, kind, provider, model,
               count(*) FILTER (WHERE ok)                       AS ok_calls,
               count(*) FILTER (WHERE NOT ok)                   AS failed_calls,
               sum(input_tokens)  FILTER (WHERE ok)             AS input_tokens,
               sum(output_tokens) FILTER (WHERE ok)             AS output_tokens,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms)
                   FILTER (WHERE ok)                            AS p50_ms,
               max(latency_ms) FILTER (WHERE ok)                AS max_ms
        FROM model_usage GROUP BY job, kind, provider, model ORDER BY job, kind""")
    print("Model calls (model_usage)")
    if not rows:
        print("  none recorded yet")
    else:
        head = (f"{'job':<15} {'kind':<10} {'provider':<10} {'model':<20} {'ok':>4} {'fail':>4} {'in_tok':>8}"
                f" {'out_tok':>8} {'p50_ms':>9} {'max_ms':>9}")
        print(head)
        print("-" * len(head))
        for r in rows:
            print(f"{r['job']:<15} {r['kind']:<10} {(r['provider'] or '')[:10]:<10}"
                  f" {(r['model'] or '')[:20]:<20}"
                  f" {r['ok_calls']:>4} {r['failed_calls']:>4} {_f(r['input_tokens'], 8)}"
                  f" {_f(r['output_tokens'], 8)} {_f(r['p50_ms'], 9, 1)} {_f(r['max_ms'], 9, 1)}")
        for r in db.query("SELECT job, kind, detail, count(*) AS n FROM model_usage"
                          " WHERE NOT ok GROUP BY job, kind, detail ORDER BY job"):
            print(f"  failed: {r['job']} {r['kind']} {r['detail']} x{r['n']}")

    print("\nGateway (/internal/stats)")
    try:
        s = httpx.get(f"{config.GATEWAY_URL}/internal/stats", timeout=5).json()
    except (httpx.HTTPError, ValueError) as exc:
        print(f"  gateway not reachable: {type(exc).__name__}")
        return
    print(f"  bundle served: {s['bundle']}   requests checked: {s['checked']}"
          f"   rejected: {s['rejected']}   forwarded: {s['forwarded']}")
    c, g = s["check_ms"], s["gateway_ms"]
    print(f"  contract check (lookup + validate + mapping): p50 {c['p50']} ms,"
          f" p95 {c['p95']} ms over {c['n']} requests")
    print(f"  gateway own time, excluding upstream:        p50 {g['p50']} ms,"
          f" p95 {g['p95']} ms over {g['n']} forwarded requests")


if __name__ == "__main__":
    main()
