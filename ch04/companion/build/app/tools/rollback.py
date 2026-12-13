"""Move the current route-table pointer back to an earlier version.

    python -m tools.rollback 1

A bad publish is undone by moving one pointer (Listing 4.2, #D). The gateway
picks up the change on its next reload, within TABLE_RELOAD_EVERY_S seconds.
"""
import sys

from common import db


def main():
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        raise SystemExit("usage: python -m tools.rollback <version>")
    version = int(sys.argv[1])
    if not db.one("SELECT 1 AS ok FROM route_tables WHERE version = %s", (version,)):
        raise SystemExit(f"no route table version {version}")
    before = db.one("SELECT version FROM route_table_pointer WHERE name = 'current'")
    db.execute("UPDATE route_table_pointer SET version = %s, moved_at = now()"
               " WHERE name = 'current'", (version,))
    print(f"current route table: {before['version'] if before else None} -> {version}")


if __name__ == "__main__":
    main()
