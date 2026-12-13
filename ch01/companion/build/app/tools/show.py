"""Read-only views of the control plane's state.

    python -m tools.show table      # active version, the routes, and every version
    python -m tools.show audit      # newest routing_audit rows (Table 1.2, AUDIT)
    python -m tools.show alerts     # on-call alerts (Table 1.2, FALLBACK)
"""
import argparse
import json

from common import db
from common.table import load_active


def show_table():
    version, table = load_active()
    print(f"active routing table: v{version}")
    for path, r in sorted(table.routes.items()):
        print(f"  {path:<20} -> {r.backend:<9} auth={r.auth:<8} rate_limit_rps={r.rate_limit_rps}")
    print("versions:")
    for r in db.query("SELECT version, source, published_at FROM routing_tables ORDER BY version"):
        mark = "  <- active" if r["version"] == version else ""
        print(f"  v{r['version']:<4} {r['source']:<14} {r['published_at']:%Y-%m-%d %H:%M:%S}{mark}")


def show_audit(limit):
    rows = db.query("SELECT * FROM routing_audit ORDER BY id DESC LIMIT %s", (limit,))
    if not rows:
        print("no routing_audit rows yet")
    for r in rows:
        status = (f"published v{r['published_version']}" if r["published_version"]
                  else "rejected" if r["model_answered"] else "no answer")
        print(f"#{r['id']} {r['created_at']:%Y-%m-%d %H:%M:%S} base v{r['base_version']}"
              f"  samples={len(r['telemetry_sample'])}  {status}")
        if r["changed_routes"]:
            print(f"    changed: {', '.join(r['changed_routes'])}")
        for reason in r["reasons"]:
            print(f"    reason: {reason}")
        if r["telemetry_sample"]:
            paths = sorted({s['path'] for s in r["telemetry_sample"]})
            print(f"    sample paths: {json.dumps(paths)}")


def show_alerts():
    rows = db.query("SELECT * FROM alerts ORDER BY id DESC LIMIT 20")
    if not rows:
        print("no alerts")
    for r in rows:
        print(f"#{r['id']} {r['created_at']:%Y-%m-%d %H:%M:%S} {r['kind']} -> {r['target']}: "
              f"{r['message']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["table", "audit", "alerts"])
    ap.add_argument("--limit", type=int, default=10)
    args = ap.parse_args()
    {"table": show_table, "audit": lambda: show_audit(args.limit), "alerts": show_alerts}[args.what]()


if __name__ == "__main__":
    main()
