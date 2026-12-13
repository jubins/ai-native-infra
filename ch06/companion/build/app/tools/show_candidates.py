"""Print the newest incident candidates, the pages they annotate and the replays they led to."""
import json

from common import db


def main():
    for c in db.query("SELECT * FROM incident_candidates ORDER BY id DESC LIMIT 3"):
        print(f"candidate {c['id']}  {c['service']}  {c['severity']} (floor {c['severity_floor']})"
              f"  source={c['source']} reason={c['reason']}  steps={c['steps']}"
              f"  {c['duration_ms'] / 1000:.1f}s")
        print(f"  owners: {c['owners']}   notify (no page): {c['notify']}")
        print(f"  summary: {c['summary']}")
        print(f"  next step: {c['next_step']}")
        print(f"  requests: {json.dumps(c['requests'])}")
        for t in c["tool_calls"]:
            print(f"  step {t['step']}: {t['tool']}({json.dumps(t['args'])})  {t['ms']} ms")
        for g in c["groups"][:5]:
            print(f"  group: {g['lines']} lines, {g['services']}, joined by {g['joined_by']},"
                  f" summary ({g['summary_source']}): {g['summary'][:240]}")
    print("pages:")
    for p in db.query("SELECT receiver, alertname, service, at, note FROM pages ORDER BY id"):
        print(f"  {p['at']:%H:%M:%S} {p['receiver']:<16} {p['alertname']:<18} note: {(p['note'] or '-')[:120]}")
    print("replays:")
    for r in db.query("SELECT order_id, candidate_id, outcome, at FROM replays ORDER BY id"):
        print(f"  order {r['order_id']} candidate {r['candidate_id']}: {r['outcome']}")
    for o in db.query("SELECT order_id, status, attempts FROM orders WHERE order_id::int >= 5000"
                      " ORDER BY order_id"):
        print(f"  order {o['order_id']}: {o['status']} after {o['attempts']} attempts")


if __name__ == "__main__":
    main()
