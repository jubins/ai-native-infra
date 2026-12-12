"""Report what a run cost, from model_usage and triage_decisions.

  python -m measure_run           report
  python -m measure_run --reset   clear usage, decisions and line counts first

Every number here is measured from the run; nothing is estimated.
"""
import sys

import db


def table(rows, cols):
    if not rows:
        print("  (none)")
        return
    widths = [max(len(c), *(len(_fmt(r[c])) for r in rows)) for c in cols]
    print("  " + "  ".join(c.ljust(w) for c, w in zip(cols, widths)))
    for r in rows:
        print("  " + "  ".join(_fmt(r[c]).ljust(w) for c, w in zip(cols, widths)))


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.1f}" if abs(v) >= 1 else f"{v:.2f}"
    return str(v)


def report():
    print("\nModel and embedding calls (model_usage)")
    table(db.query("""
        SELECT job, kind, provider, model, count(*) AS calls,
               count(*) FILTER (WHERE ok) AS ok,
               round(avg(input_tokens))::int AS avg_in, round(avg(output_tokens))::int AS avg_out,
               sum(input_tokens) AS sum_in, sum(output_tokens) AS sum_out,
               round(avg(latency_ms)::numeric, 1)::float AS avg_ms,
               round(max(latency_ms)::numeric, 1)::float AS max_ms
        FROM model_usage GROUP BY job, kind, provider, model ORDER BY job, kind"""),
          ["job", "kind", "provider", "model", "calls", "ok", "avg_in", "avg_out",
           "sum_in", "sum_out", "avg_ms", "max_ms"])

    print("\nFailed calls")
    table(db.query("""SELECT job, kind, detail, count(*) AS calls FROM model_usage
                      WHERE NOT ok GROUP BY job, kind, detail ORDER BY calls DESC LIMIT 10"""),
          ["job", "kind", "detail", "calls"])

    print("\nDecisions (triage_decisions), one row per decision")
    table(db.query("""
        SELECT d.id, d.source, d.reason, d.severity, d.service, d.category, d.confidence,
               d.steps, d.model_calls, d.embedding_calls,
               d.input_tokens AS in_tok, d.output_tokens AS out_tok,
               d.latency_ms AS ask_model_ms,
               round(extract(epoch FROM d.decided_at - c.first_seen) * 1000)::int AS first_line_to_decision_ms,
               c.lines AS lines_for_signature
        FROM triage_decisions d LEFT JOIN triage_line_counts c USING (signature)
        ORDER BY d.id"""),
          ["id", "source", "reason", "severity", "service", "category", "confidence",
           "steps", "model_calls", "embedding_calls", "in_tok", "out_tok", "ask_model_ms",
           "first_line_to_decision_ms", "lines_for_signature"])

    print("\nLines and decisions per signature")
    table(db.query("""
        SELECT left(c.signature, 90) AS signature, c.lines,
               count(d.id) AS decisions,
               count(d.id) FILTER (WHERE d.source = 'model') AS model_decisions
        FROM triage_line_counts c LEFT JOIN triage_decisions d USING (signature)
        GROUP BY c.signature, c.lines ORDER BY c.lines DESC"""),
          ["signature", "lines", "decisions", "model_decisions"])

    print("\nPer model decision (averages over source = 'model')")
    table(db.query("""
        SELECT count(*) AS decisions,
               round(avg(input_tokens))::int AS avg_input_tokens,
               round(avg(output_tokens))::int AS avg_output_tokens,
               round(avg(model_calls), 1)::float AS avg_model_calls,
               round(avg(latency_ms)::numeric)::int AS avg_ms,
               round(avg(confidence)::numeric, 2)::float AS avg_confidence
        FROM triage_decisions WHERE source = 'model'"""),
          ["decisions", "avg_input_tokens", "avg_output_tokens", "avg_model_calls",
           "avg_ms", "avg_confidence"])


def reset():
    db.query("TRUNCATE model_usage, triage_decisions, triage_line_counts")
    print("usage, decisions and line counts cleared")


if __name__ == "__main__":
    reset() if "--reset" in sys.argv else report()
