"""Report the measured numbers of a run from model_usage and route_timings.

    python -m tools.measure_run            # everything recorded so far
    python -m tools.measure_run --reset    # clear both tables before a new run

These are the numbers the chapter states for /agent/query and its build:
tokens per ask_model call, tokens and latency per embedding call, and the
time each step of the semantic route takes (Figure 4.4).
"""
import argparse

from common import db


def f(v, w, d=1):
    return f"{'-':>{w}}" if v is None else f"{float(v):>{w}.{d}f}"


def usage():
    rows = db.query("""
        SELECT job, kind, model,
               count(*) FILTER (WHERE ok)                       AS ok_calls,
               count(*) FILTER (WHERE NOT ok)                   AS failed_calls,
               sum(input_tokens)  FILTER (WHERE ok)             AS input_tokens,
               sum(output_tokens) FILTER (WHERE ok)             AS output_tokens,
               avg(input_tokens) FILTER (WHERE ok)              AS avg_input_tokens,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms)
                   FILTER (WHERE ok)                            AS p50_ms,
               max(latency_ms) FILTER (WHERE ok)                AS max_ms
        FROM model_usage GROUP BY job, kind, model ORDER BY job, kind""")
    print("Model and embedding calls (model_usage)")
    if not rows:
        print("  no model calls recorded yet\n")
        return
    head = f"  {'job':<10} {'kind':<10} {'model':<20} {'ok':>4} {'fail':>4} {'in_tok':>7}" \
           f" {'out_tok':>7} {'avg_in':>7} {'p50_ms':>8} {'max_ms':>8}"
    print(head)
    print("  " + "-" * (len(head) - 2))
    for r in rows:
        print(f"  {r['job']:<10} {r['kind']:<10} {r['model'][:20]:<20} {r['ok_calls']:>4}"
              f" {r['failed_calls']:>4} {f(r['input_tokens'], 7, 0)} {f(r['output_tokens'], 7, 0)}"
              f" {f(r['avg_input_tokens'], 7)} {f(r['p50_ms'], 8)} {f(r['max_ms'], 8)}")
    for r in db.query("SELECT job, kind, detail, count(*) AS n FROM model_usage WHERE NOT ok"
                      " GROUP BY job, kind, detail ORDER BY job"):
        print(f"  failed: {r['job']} {r['kind']} x{r['n']}: {r['detail']}")
    print()


def timings():
    rows = db.query("""
        SELECT cache_hit, count(*) AS n,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY normalize_ms) AS normalize_ms,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY cache_ms)     AS cache_ms,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY embed_ms)     AS embed_ms,
               max(embed_ms)                                             AS embed_max_ms,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY nearest_ms)   AS nearest_ms,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY check_ms)     AS check_ms,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY route_ms)     AS route_ms,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY total_ms)     AS total_ms
        FROM route_timings GROUP BY cache_hit ORDER BY cache_hit""")
    print("Steps on /agent/query, median ms (route_timings; Figure 4.4 budgets in brackets)")
    if not rows:
        print("  no text requests recorded yet\n")
        return
    head = f"  {'cache':<6} {'n':>3} {'normalize':>9} {'cache':>7} {'embed[40]':>9}" \
           f" {'embed_max':>9} {'nearest[3]':>10} {'check':>7} {'route[46]':>9} {'total':>8}"
    print(head)
    print("  " + "-" * (len(head) - 2))
    for r in rows:
        print(f"  {'hit' if r['cache_hit'] else 'miss':<6} {r['n']:>3} {f(r['normalize_ms'], 9, 3)}"
              f" {f(r['cache_ms'], 7, 3)} {f(r['embed_ms'], 9)} {f(r['embed_max_ms'], 9)}"
              f" {f(r['nearest_ms'], 10, 3)} {f(r['check_ms'], 7, 3)} {f(r['route_ms'], 9)}"
              f" {f(r['total_ms'], 8)}")
    print("  route = normalize + cache + embed + nearest + check;"
          " total adds the audit write and the MCP calls")
    for r in db.query("SELECT decision, count(*) AS n FROM route_timings GROUP BY decision"
                      " ORDER BY decision"):
        print(f"  decisions: {r['decision']} x{r['n']}")
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    if args.reset:
        db.execute("DELETE FROM model_usage")
        db.execute("DELETE FROM route_timings")
        print("model_usage and route_timings cleared")
        return
    usage()
    timings()


if __name__ == "__main__":
    main()
