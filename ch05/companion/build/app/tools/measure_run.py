"""Report the measured cost of a run from the model_usage table.

    python -m tools.measure_run            # everything recorded so far
    python -m tools.measure_run --reset    # clear the table before a new run

These are the numbers the chapter's run section asks for: tokens per
ask_model call, tokens per embedding call and embedding latency.
"""
import argparse

from common import db


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    if args.reset:
        db.execute("DELETE FROM model_usage")
        print("model_usage cleared")
        return

    rows = db.query("""
        SELECT job, kind, model,
               count(*) FILTER (WHERE ok)                       AS ok_calls,
               count(*) FILTER (WHERE NOT ok)                   AS failed_calls,
               sum(input_tokens)  FILTER (WHERE ok)             AS input_tokens,
               sum(output_tokens) FILTER (WHERE ok)             AS output_tokens,
               round(avg(input_tokens) FILTER (WHERE ok), 1)    AS avg_input_tokens,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms)
                   FILTER (WHERE ok)                            AS p50_ms,
               max(latency_ms) FILTER (WHERE ok)                AS max_ms
        FROM model_usage GROUP BY job, kind, model ORDER BY job, kind""")
    if not rows:
        print("no model calls recorded yet")
        return
    head = f"{'job':<12} {'kind':<10} {'model':<20} {'ok':>4} {'fail':>4} {'in_tok':>7}" \
           f" {'out_tok':>7} {'avg_in':>7} {'p50_ms':>8} {'max_ms':>8}"
    print(head)
    print("-" * len(head))
    for r in rows:
        def f(v, w, d=0):
            return f"{'-':>{w}}" if v is None else f"{float(v):>{w}.{d}f}"
        print(f"{r['job']:<12} {r['kind']:<10} {r['model'][:20]:<20} {r['ok_calls']:>4}"
              f" {r['failed_calls']:>4} {f(r['input_tokens'], 7)} {f(r['output_tokens'], 7)}"
              f" {f(r['avg_input_tokens'], 7, 1)} {f(r['p50_ms'], 8, 1)} {f(r['max_ms'], 8, 1)}")
    fails = db.query("SELECT job, kind, detail, count(*) AS n FROM model_usage WHERE NOT ok"
                     " GROUP BY job, kind, detail")
    for r in fails:
        print(f"failed: {r['job']} {r['kind']} {r['detail']} x{r['n']}")


if __name__ == "__main__":
    main()
