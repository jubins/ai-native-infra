"""Open long transactions against the Orders pool (listing 6.7, #A)."""
import argparse

import httpx

from common import config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--transactions", type=int, default=25)
    ap.add_argument("--seconds", type=float, default=75)
    a = ap.parse_args()
    r = httpx.post(f"{config.ORDERS_URL}/admin/hold",
                   params={"n": a.transactions, "seconds": a.seconds}, timeout=30).json()
    print(f"opened {a.transactions} transactions of {a.seconds:.0f}s against a pool of"
          f" {config.POOL_SIZE}: {r['held']} hold a connection, {r['timed_out']} timed out waiting")


if __name__ == "__main__":
    main()
