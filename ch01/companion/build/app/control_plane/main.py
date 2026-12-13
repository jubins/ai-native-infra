"""The control-plane job: refresh_routing_table every REFRESH_INTERVAL_S
(five minutes), plus the stale-table alert and audit retention.

    python -m control_plane.main           # loop; first run after one interval
    python -m control_plane.main --once    # one run now (scripts/refresh_routing_table.sh)
"""
import argparse
import json
import time

from common import config, usage
from control_plane.routing import check_stale, collect_telemetry, purge_audit, refresh_routing_table


def run_once():
    purge_audit()
    result = refresh_routing_table(collect_telemetry())
    alert = check_stale()
    if alert:
        result["alert"] = alert
        print("ALERT " + alert, flush=True)
    usage.flush()
    print(json.dumps(result, default=str), flush=True)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    if args.once:
        run_once()
        return
    print(f"control plane: refresh every {config.REFRESH_INTERVAL_S}s", flush=True)
    while True:
        time.sleep(config.REFRESH_INTERVAL_S)
        try:
            run_once()
        except Exception as exc:     # the fast path never depends on this loop
            print(f"control plane run failed: {type(exc).__name__}: {exc}", flush=True)


if __name__ == "__main__":
    main()
