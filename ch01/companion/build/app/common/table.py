"""The routing table: the schema the model must answer in, the fast-path
lookup, and the versioned table store.

A table maps a path prefix to a route: the backend plus the route's
authentication and rate-limiting settings. The model may move a path to a
different backend; it may not touch auth or rate limits (Table 1.2).
"""
from dataclasses import asdict, dataclass

from . import db


@dataclass(frozen=True)
class Route:
    backend: str
    auth: str
    rate_limit_rps: int


class RoutingTable:
    """schema=RoutingTable in Listing 1.2. parse() raises ValueError on any
    answer that does not have exactly this shape."""

    ROUTE_FIELDS = {"backend", "auth", "rate_limit_rps"}

    def __init__(self, routes):
        self.routes = dict(routes)        # path prefix -> Route

    @classmethod
    def parse(cls, obj):
        if not isinstance(obj, dict) or not isinstance(obj.get("routes"), dict):
            raise ValueError("answer must be an object with a 'routes' object")
        extra = set(obj) - {"routes"}
        if extra:
            raise ValueError(f"unexpected top-level fields: {sorted(extra)}")
        routes = {}
        for path, r in obj["routes"].items():
            if not isinstance(path, str) or not path.startswith("/"):
                raise ValueError(f"route key must be a path starting with '/': {path!r}")
            if not isinstance(r, dict) or set(r) != cls.ROUTE_FIELDS:
                raise ValueError(f"route {path} must have exactly {sorted(cls.ROUTE_FIELDS)}")
            if not isinstance(r["backend"], str) or not isinstance(r["auth"], str):
                raise ValueError(f"route {path}: backend and auth must be strings")
            if not isinstance(r["rate_limit_rps"], int) or isinstance(r["rate_limit_rps"], bool):
                raise ValueError(f"route {path}: rate_limit_rps must be an integer")
            routes[path] = Route(r["backend"], r["auth"], r["rate_limit_rps"])
        if not routes:
            raise ValueError("empty routing table")
        return cls(routes)

    def to_json(self):
        return {"routes": {p: asdict(r) for p, r in sorted(self.routes.items())}}

    def lookup(self, path):
        """Fast path: a dict lookup per path prefix, longest first.
        '/payments/1234/refund' tries '/payments/1234/refund', '/payments/1234',
        '/payments', then '/'. Returns a Route or None."""
        p = path.split("?", 1)[0].rstrip("/") or "/"
        while True:
            route = self.routes.get(p)
            if route is not None:
                return route
            if p == "/":
                return None
            p = p.rsplit("/", 1)[0] or "/"

    def __len__(self):
        return len(self.routes)


# ------------------------------------------------------------ table store

def load_active():
    """(version, RoutingTable) for the version the pointer names."""
    row = db.one("SELECT t.version, t.routes FROM active_table a"
                 " JOIN routing_tables t ON t.version = a.version WHERE a.id = 1")
    if row is None:
        raise LookupError("no active routing table")
    return row["version"], RoutingTable.parse(row["routes"])


def next_version():
    return db.one("SELECT coalesce(max(version), 0) + 1 AS v FROM routing_tables")["v"]


def publish(table, version, source="control_plane"):
    """Store the table under a new version and point the gateway at it."""
    with db.conn().transaction():
        db.execute("INSERT INTO routing_tables (version, routes, source) VALUES (%s, %s, %s)",
                   (version, db.jsonb(table.to_json()), source))
        db.execute("UPDATE active_table SET version = %s, changed_at = now() WHERE id = 1",
                   (version,))
    return version


def rollback(to_version):
    """A rollback is a pointer change: no rebuild, no new version."""
    if db.one("SELECT 1 AS x FROM routing_tables WHERE version = %s", (to_version,)) is None:
        raise LookupError(f"version {to_version} does not exist")
    db.execute("UPDATE active_table SET version = %s, changed_at = now() WHERE id = 1",
               (to_version,))
