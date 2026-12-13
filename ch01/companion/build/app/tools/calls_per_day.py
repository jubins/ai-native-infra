"""The call counts of section 1.4, as arithmetic.

    python -m tools.calls_per_day                       # 4,000 requests/s, every 5 minutes
    python -m tools.calls_per_day --rps 24000           # a sale at six times the traffic

Listing 1.1 makes one model call per request; Listing 1.2 makes one per
control-plane run, however much the traffic grows.
"""
import argparse

DAY_S = 86_400


def calls_per_day(rps, interval_s):
    return rps * DAY_S, DAY_S // interval_s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rps", type=int, default=4000)
    ap.add_argument("--interval-s", type=int, default=300)
    args = ap.parse_args()
    in_path, control_plane = calls_per_day(args.rps, args.interval_s)
    print(f"at {args.rps:,} requests/s:")
    print(f"  Listing 1.1 (model in the request path): {in_path:>13,} model calls a day")
    print(f"  Listing 1.2 (every {args.interval_s // 60} min, control plane):  "
          f"{control_plane:>13,} model calls a day")


if __name__ == "__main__":
    main()
