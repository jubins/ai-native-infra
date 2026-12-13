"""Send test requests through a gateway and summarize what came back.

    python -m tools.send_requests                          # one pass over the default paths
    python -m tools.send_requests --count 200              # 200 requests, cycling the paths
    python -m tools.send_requests --path /payments/1234    # one path
    python -m tools.send_requests --gateway http://gateway-in-path:8081 --count 20

The default paths cover every route in the seed table. /payments/1234 is the
seeded misroute: version 1 of the table sends it to Orders, which returns 404.
"""
import argparse
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

DEFAULT_PATHS = [
    "/catalog/123", "/search?q=warm+jacket", "/products/42", "/cart", "/checkout",
    "/checkout/confirm", "/payments/1234", "/orders/1234", "/shipments/1234", "/returns/1234",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway", default=os.getenv("GATEWAY_URL", "http://gateway:8080"))
    ap.add_argument("--count", type=int, default=0, help="total requests (default: one pass)")
    ap.add_argument("--path", action="append", help="repeatable; default: the seed table's paths")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    paths = args.path or DEFAULT_PATHS
    count = args.count or len(paths)
    todo = [paths[i % len(paths)] for i in range(count)]
    client = httpx.Client(base_url=args.gateway, timeout=10)

    def one(path):
        t = time.perf_counter()
        try:
            r = client.get(path)
            return path, r.status_code, r.headers.get("x-backend", ""), \
                r.headers.get("x-table-version", ""), (time.perf_counter() - t) * 1000
        except httpx.HTTPError as exc:
            return path, type(exc).__name__, "", "", (time.perf_counter() - t) * 1000

    with ThreadPoolExecutor(args.concurrency) as pool:
        results = list(pool.map(one, todo))

    if count <= len(paths) and not args.quiet:
        for path, status, backend, version, ms in results:
            print(f"  {path:<24} -> {backend or '-':<9} HTTP {status}  table v{version or '-'}"
                  f"  {ms:7.1f} ms")
    summary = Counter((p.split("?")[0], s, b) for p, s, b, _v, _ms in results)
    lat = sorted(ms for *_x, ms in results)
    print(f"sent {count} requests to {args.gateway}; client-side p50 "
          f"{lat[len(lat) // 2]:.1f} ms")
    if count > len(paths):
        for (p, s, b), n in sorted(summary.items()):
            print(f"  {n:>5} x {p:<22} -> {b or '-':<9} HTTP {s}")


if __name__ == "__main__":
    main()
