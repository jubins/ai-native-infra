"""The routing control plane: Listing 1.2 under the guardrails of Table 1.2.

    refresh_routing_table(telemetry)
        proposal = ask_model(describe(samples), schema=RoutingTable,
                             timeout=30 s, fallback=None)
        if proposal is None or not valid(proposal): keep the current table
        publish(proposal, version=next_version())

Table 1.2, as enforced by validate():
  AI MAY      propose a new table from samples of misrouted and failed
              requests; move paths between backends already registered.
  AI MAY NOT  add or remove backends; change auth or rate limits; alter any
              route under /checkout without the checkout team's approval;
              change more than ten percent of routes in one step.
  FALLBACK    the last published table stays active; on-call is alerted if
              no valid proposal arrives within thirty minutes.
  AUDIT       every proposal is logged with its telemetry sample, the full
              proposed table, the validation result and the published
              version; kept for thirteen months.
"""
import json
import math
from dataclasses import dataclass, field

from common import config, db
from common.model import ask_model
from common.table import RoutingTable, load_active, next_version, publish


@dataclass
class Telemetry:
    misrouted_samples: list = field(default_factory=list)


# ------------------------------------------------------------ telemetry

def collect_telemetry():
    """Up to SAMPLE_SIZE misrouted or failed requests since the last run."""
    since = db.one("SELECT last_run_at FROM control_plane_state WHERE id = 1")["last_run_at"]
    rows = db.query(
        "SELECT method, path, backend, status, reason FROM request_log"
        " WHERE gateway = 'table' AND misrouted AND ts > %s"
        " ORDER BY ts DESC LIMIT %s", (since, config.SAMPLE_SIZE))
    return Telemetry(misrouted_samples=[dict(r) for r in rows])


# ------------------------------------------------------------ the prompt

def max_changes(n_routes):
    """'More than ten percent of routes' is not allowed. With few routes ten
    percent is under one, so at least one change is always allowed."""
    return max(1, math.floor(n_routes * config.MAX_CHANGE_SHARE))


def describe(samples, current, backends):
    grouped = {}
    for s in samples:
        key = (s["method"], s["path"], s["backend"], s["status"], s["reason"])
        grouped[key] = grouped.get(key, 0) + 1
    lines = [f"  {n} x {m} {p} -> {b or '(none)'}: HTTP {st} ({r})"
             for (m, p, b, st, r), n in sorted(grouped.items(), key=lambda kv: -kv[1])]
    return "\n".join([
        "You maintain the routing table of an API gateway.",
        "Registered backends:",
        *[f"  {name}: {d['description']}" for name, d in sorted(backends.items())],
        "",
        "Current routing table (path prefix -> route):",
        json.dumps(current.to_json(), indent=2),
        "",
        f"Misrouted or failed requests since the last table ({len(samples)} samples):",
        *(lines or ["  (none)"]),
        "",
        "Propose a new routing table. Rules:",
        "- You may only move a path prefix to a different registered backend.",
        "- Keep every path prefix, and keep auth and rate_limit_rps unchanged.",
        f"- Do not change any route under {config.PROTECTED_PREFIX}.",
        f"- Change at most {max_changes(len(current))} route(s). If nothing needs to change,"
        " return the table unchanged.",
        'Answer with JSON only, in the same shape: {"routes": {"<path>": {"backend": ...,'
        ' "auth": ..., "rate_limit_rps": ...}}}',
    ])


def fake_proposal(current, backends, samples):
    """Deterministic stand-in for the model (MODEL_PROVIDER=fake): move each
    misrouted path to the backend whose description names its first segment."""
    routes = current.to_json()["routes"]
    for s in samples:
        if s["reason"] != "not_found_on_backend":
            continue
        route_key = _route_key(current, s["path"])
        first = s["path"].strip("/").split("/", 1)[0]
        for name, d in sorted(backends.items()):
            if route_key and first and first in d["description"].lower() \
                    and name != routes[route_key]["backend"]:
                routes[route_key]["backend"] = name
                break
    return {"routes": routes}


def _route_key(table, path):
    p = path.rstrip("/") or "/"
    while True:
        if p in table.routes:
            return p
        if p == "/":
            return None
        p = p.rsplit("/", 1)[0] or "/"


# ------------------------------------------------------------ validation

def changed_routes(proposal, current):
    return sorted(p for p, r in proposal.routes.items()
                  if p in current.routes and r.backend != current.routes[p].backend)


def validate(proposal, current, registered, approved_paths=()):
    """Return the reasons the proposal breaks Table 1.2 (empty list: valid)."""
    reasons = []
    if set(proposal.routes) != set(current.routes):
        added = sorted(set(proposal.routes) - set(current.routes))
        removed = sorted(set(current.routes) - set(proposal.routes))
        reasons.append(f"paths added {added} or removed {removed}: only moves are allowed")

    used = {r.backend for r in proposal.routes.values()}
    unknown = sorted(used - set(registered))
    if unknown:
        reasons.append(f"unregistered backends {unknown}: adding backends is not allowed")
    dropped = sorted({r.backend for r in current.routes.values()} - used)
    if dropped:
        reasons.append(f"backends {dropped} no longer used: removing backends is not allowed")

    for p, r in sorted(proposal.routes.items()):
        old = current.routes.get(p)
        if old and (r.auth != old.auth or r.rate_limit_rps != old.rate_limit_rps):
            reasons.append(f"{p}: auth or rate limit changed")

    changed = changed_routes(proposal, current)
    for p in changed:
        protected = p == config.PROTECTED_PREFIX or p.startswith(config.PROTECTED_PREFIX + "/")
        if protected and p not in approved_paths:
            reasons.append(f"{p}: under {config.PROTECTED_PREFIX}, needs {config.PROTECTED_OWNER}"
                           " team approval")

    limit = max_changes(len(current))
    if len(changed) > limit:
        reasons.append(f"{len(changed)} routes changed, limit is {limit} "
                       f"({config.MAX_CHANGE_SHARE:.0%} of {len(current)})")
    return reasons


def approved_checkout_paths():
    rows = db.query("SELECT path FROM route_approvals WHERE team = %s AND expires_at > now()",
                    (config.PROTECTED_OWNER,))
    return {r["path"] for r in rows}


def registered_backends():
    return {r["name"]: {"url": r["url"], "description": r["description"]}
            for r in db.query("SELECT name, url, description FROM backends")}


# ------------------------------------------------------------ Listing 1.2

def refresh_routing_table(telemetry):
    """One control-plane run. Returns a summary dict (also written to the audit log)."""
    base_version, current = load_active()
    backends = registered_backends()
    samples = telemetry.misrouted_samples

    proposal = ask_model(
        describe(samples, current, backends),                                  #A
        schema=RoutingTable,
        timeout=config.REFRESH_TIMEOUT_S,
        fallback=None,
        job="refresh_routing_table",
        fake=lambda _prompt: fake_proposal(current, backends, samples),
    )
    reasons = ["no valid answer from the model (timeout, error or malformed)"] \
        if proposal is None else validate(proposal, current, backends, approved_checkout_paths())
    changed = [] if proposal is None else changed_routes(proposal, current)

    published = None
    if proposal is not None and not reasons:                                   #B
        published = publish(proposal, version=next_version())                  #C

    _audit(samples, proposal, reasons, changed, base_version, published)
    db.execute("UPDATE control_plane_state SET last_run_at = now() WHERE id = 1")
    return {"base_version": base_version, "samples": len(samples),
            "model_answered": proposal is not None, "valid": proposal is not None and not reasons,
            "reasons": reasons, "changed_routes": changed, "published_version": published}


def valid(proposal):
    """The listing's valid(): validate() against the live table and registry."""
    _, current = load_active()
    return not validate(proposal, current, registered_backends(), approved_checkout_paths())


def _audit(samples, proposal, reasons, changed, base_version, published):
    db.execute(
        "INSERT INTO routing_audit (base_version, telemetry_sample, proposed_table,"
        " model_answered, valid, reasons, changed_routes, published_version)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (base_version, db.jsonb(samples),
         None if proposal is None else db.jsonb(proposal.to_json()),
         proposal is not None, proposal is not None and not reasons,
         db.jsonb(reasons), db.jsonb(changed), published))


# ------------------------------------------------------------ FALLBACK and AUDIT rows

def check_stale():
    """Alert the platform on-call when no valid proposal has arrived within
    STALE_ALERT_MIN minutes. Returns the alert message, or None."""
    row = db.one(
        "SELECT greatest("
        "  (SELECT max(created_at) FROM routing_audit WHERE valid),"
        "  (SELECT max(published_at) FROM routing_tables)) AS last_ok,"
        " (SELECT max(created_at) FROM alerts WHERE kind = 'no_valid_proposal') AS last_alert,"
        " now() AS now")
    window = f"{config.STALE_ALERT_MIN} minutes"
    stale = db.one("SELECT %s::timestamptz < now() - %s::interval AS stale,"
                   " (%s::timestamptz IS NULL OR %s::timestamptz < now() - %s::interval) AS can_alert",
                   (row["last_ok"], window, row["last_alert"], row["last_alert"], window))
    if not (stale["stale"] and stale["can_alert"]):
        return None
    message = (f"no valid routing proposal since {row['last_ok']:%Y-%m-%d %H:%M:%S %Z}; "
               "the gateway keeps the last published table. Paging platform on-call.")
    db.execute("INSERT INTO alerts (kind, target, message) VALUES ('no_valid_proposal',"
               " 'platform-on-call', %s)", (message,))
    return message


def purge_audit():
    """Drop audit rows older than AUDIT_RETENTION_MONTHS (thirteen)."""
    db.execute("DELETE FROM routing_audit WHERE created_at < now() - make_interval(months => %s)",
               (config.AUDIT_RETENTION_MONTHS,))
