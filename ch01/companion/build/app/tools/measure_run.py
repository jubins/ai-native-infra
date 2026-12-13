"""Report a run's measured numbers from model_usage and request_log.

    python -m tools.measure_run            # report everything recorded so far
    python -m tools.measure_run --reset    # clear both tables before a new run

Model calls: tokens and latency per job (refresh_routing_table, should_scale_up,
gateway_in_path). Gateway: the gateway's own overhead per request (total time
minus the upstream call) and the upstream time, for the table-lookup gateway
and for the model-in-path gateway. The projections at the end are arithmetic
on the measured averages, labelled as such.
"""
import argparse

from common import config, db

DAY_S = 86_400


def _f(v, w, d=1):
    return f"{'-':>{w}}" if v is None else f"{float(v):>{w},.{d}f}"


def model_report():
    rows = db.query("""
        SELECT job, provider, model,
               count(*)                                             AS calls,
               count(*) FILTER (WHERE outcome = 'ok')               AS ok,
               string_agg(DISTINCT outcome, ',') FILTER (WHERE outcome <> 'ok') AS other,
               round(avg(input_tokens)  FILTER (WHERE outcome IN ('ok','low_confidence','malformed')), 1) AS avg_in,
               round(avg(output_tokens) FILTER (WHERE outcome IN ('ok','low_confidence','malformed')), 1) AS avg_out,
               percentile_cont(0.5)  WITHIN GROUP (ORDER BY latency_ms) FILTER (WHERE outcome = 'ok') AS p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) FILTER (WHERE outcome = 'ok') AS p95,
               max(latency_ms) FILTER (WHERE outcome = 'ok')         AS max_ms
        FROM model_usage GROUP BY job, provider, model ORDER BY job""")
    print("MODEL CALLS (model_usage)")
    if not rows:
        print("  no model calls recorded yet\n")
        return rows
    head = (f"  {'job':<22} {'provider/model':<30} {'calls':>5} {'ok':>4} {'avg_in':>8}"
            f" {'avg_out':>8} {'p50_ms':>9} {'p95_ms':>9} {'max_ms':>9}  other")
    print(head)
    print("  " + "-" * (len(head) - 2))
    for r in rows:
        pm = f"{r['provider']}/{r['model']}"[:30]
        print(f"  {r['job']:<22} {pm:<30} {r['calls']:>5} {r['ok']:>4} {_f(r['avg_in'], 8)}"
              f" {_f(r['avg_out'], 8)} {_f(r['p50'], 9)} {_f(r['p95'], 9)} {_f(r['max_ms'], 9)}"
              f"  {r['other'] or ''}")
    print()
    return rows


def gateway_report():
    rows = db.query("""
        SELECT gateway, count(*) AS requests,
               count(*) FILTER (WHERE misrouted) AS misrouted,
               percentile_cont(0.5)  WITHIN GROUP (ORDER BY overhead_ms) AS oh_p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY overhead_ms) AS oh_p95,
               percentile_cont(0.99) WITHIN GROUP (ORDER BY overhead_ms) AS oh_p99,
               percentile_cont(0.5)  WITHIN GROUP (ORDER BY upstream_ms) AS up_p50,
               percentile_cont(0.5)  WITHIN GROUP (ORDER BY total_ms)    AS tot_p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY total_ms)    AS tot_p95
        FROM request_log GROUP BY gateway ORDER BY gateway DESC""")
    print("GATEWAY (request_log; overhead = total time minus the upstream call, in ms)")
    if not rows:
        print("  no requests recorded yet\n")
        return rows
    head = (f"  {'gateway':<14} {'requests':>8} {'misrouted':>9} {'overhead_p50':>12}"
            f" {'overhead_p95':>12} {'overhead_p99':>12} {'upstream_p50':>12}"
            f" {'total_p50':>10} {'total_p95':>10}")
    print(head)
    print("  " + "-" * (len(head) - 2))
    for r in rows:
        print(f"  {r['gateway']:<14} {r['requests']:>8} {r['misrouted']:>9}"
              f" {_f(r['oh_p50'], 12, 2)} {_f(r['oh_p95'], 12, 2)} {_f(r['oh_p99'], 12, 2)}"
              f" {_f(r['up_p50'], 12, 2)} {_f(r['tot_p50'], 10, 2)} {_f(r['tot_p95'], 10, 2)}")
    print()
    return rows


def projections(rps):
    rows = db.query("""
        SELECT job, avg(coalesce(input_tokens, 0) + coalesce(output_tokens, 0)) AS avg_tokens
        FROM model_usage WHERE outcome = 'ok' GROUP BY job""")
    avg = {r["job"]: r["avg_tokens"] for r in rows}
    print(f"PROJECTED PER DAY (arithmetic on the measured averages, at {rps:,} requests/s)")
    for job, calls, label in (
            ("gateway_in_path", rps * DAY_S, "Listing 1.1, one call per request"),
            ("refresh_routing_table", DAY_S // config.REFRESH_INTERVAL_S,
             f"Listing 1.2, one call every {config.REFRESH_INTERVAL_S}s")):
        tok = avg.get(job)
        tok_text = "(no successful calls measured)" if tok is None else f"{calls * float(tok):,.0f}"
        print(f"  {job:<22} {calls:>14,} calls/day   tokens/day: {tok_text}   {label}")
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--rps", type=int, default=4000, help="traffic for the projection (section 1.7)")
    args = ap.parse_args()
    if args.reset:
        db.execute("TRUNCATE model_usage, request_log")
        print("model_usage and request_log cleared")
        return
    model_report()
    gateway_report()
    projections(args.rps)


if __name__ == "__main__":
    main()
