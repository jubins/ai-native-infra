"""Tokens and latency of every model call in the run, from model_usage (listing 6.7, #C).

    python -m tools.measure_run            # report
    python -m tools.measure_run --reset    # clear before a measured run
"""
import argparse

from common import db


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    if ap.parse_args().reset:
        db.execute("DELETE FROM model_usage")
        print("model_usage cleared")
        return
    rows = db.query("SELECT component, step, kind, source, reason, input_tokens, output_tokens,"
                    " latency_ms FROM model_usage ORDER BY id")
    if not rows:
        print("no model calls recorded yet")
        return
    print(f"{'component':<20} {'step':<20} {'kind':<10} {'source':<8} {'in':>6} {'out':>5} {'ms':>8}  reason")
    for r in rows:
        print(f"{r['component']:<20} {(r['step'] or '-'):<20} {r['kind']:<10} {r['source']:<8}"
              f" {r['input_tokens'] or '-':>6} {r['output_tokens'] or '-':>5}"
              f" {r['latency_ms'] or 0:>8.0f}  {r['reason'] or ''}")
    print()
    for s in db.query("""SELECT component, kind, count(*) AS calls,
                           count(*) FILTER (WHERE source = 'fallback') AS fallbacks,
                           sum(input_tokens) AS input, sum(output_tokens) AS output,
                           round(avg(latency_ms) FILTER (WHERE source = 'model'))::int AS avg_ms,
                           round(max(latency_ms) FILTER (WHERE source = 'model'))::int AS max_ms
                         FROM model_usage GROUP BY component, kind ORDER BY component, kind"""):
        print(f"total {s['component']:<20} {s['kind']:<10} calls={s['calls']} fallbacks={s['fallbacks']}"
              f" input={s['input']} output={s['output']} avg_ms={s['avg_ms']} max_ms={s['max_ms']}")


if __name__ == "__main__":
    main()
