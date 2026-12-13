"""Roll the gateway back to an earlier routing table (#C in Listing 1.2).

    python -m tools.rollback            # to the version before the active one
    python -m tools.rollback 1          # to version 1

A rollback moves the active pointer; no table is rebuilt and no version is
created. The gateway picks it up on its next reload (TABLE_RELOAD_S).
"""
import argparse

from common import db, table


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("version", nargs="?", type=int)
    args = ap.parse_args()
    current = db.one("SELECT version FROM active_table WHERE id = 1")["version"]
    target = args.version
    if target is None:
        row = db.one("SELECT max(version) AS v FROM routing_tables WHERE version < %s", (current,))
        target = row["v"]
        if target is None:
            raise SystemExit(f"v{current} is the first version; nothing to roll back to")
    table.rollback(target)
    print(f"active routing table: v{current} -> v{target}")


if __name__ == "__main__":
    main()
