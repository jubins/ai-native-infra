"""The refresher job (Listing 4.2): proposes, validates, embeds and publishes
the route table. It runs in the control plane and never blocks a request.

    python -m refresher.main              # one run (scripts/refresh_route_table.sh)
    python -m refresher.main --every 600  # every ten minutes

Order of steps, as in Listing 4.2:
  1. ask_model for a proposal from the registry and up to 200 unrouted requests
     (60 s timeout, fallback None). None -> keep the current table.
  2. validate: every target exists in the registry, no target is a /checkout
     path, no more than 10 percent of entries change in one step.
     Errors -> log proposal_rejected, keep the current table.
  3. embed each entry once (one embedding call per entry).
  4. publish a new version and move the current pointer to it.

One exception, for the very first run: with no table published yet there is
nothing to keep, so the reviewed registry is published without the proposal
when the model gives none or its proposal is rejected.

Cost of one run: one ask_model call plus one embedding call per entry.
"""
import argparse
import glob
import json
import logging
import math
import os
import time

import httpx
import yaml

from common import config, db, model

log = logging.getLogger("refresher")
REGISTRY = os.getenv("REGISTRY_DIR", "/registry")
KINDS = {"service", "tool", "skill"}

RouteTableProposal = {
    "type": "object",
    "properties": {
        "new_examples": {
            "type": "array",
            "description": "New example requests for existing entries.",
            "items": {"type": "object",
                      "properties": {"entry_id": {"type": "string"},
                                     "example": {"type": "string"},
                                     "why": {"type": "string"}},
                      "required": ["entry_id", "example", "why"]}},
        "new_entries": {
            "type": "array",
            "description": "New joint entries that name more than one existing target.",
            "items": {"type": "object",
                      "properties": {"id": {"type": "string"},
                                     "targets": {"type": "array", "items": {"type": "string"}},
                                     "description": {"type": "string"},
                                     "does_not": {"type": "string"},
                                     "examples": {"type": "array", "items": {"type": "string"}},
                                     "why": {"type": "string"}},
                      "required": ["id", "targets", "description", "does_not", "examples",
                                   "why"]}},
    },
    "required": ["new_examples", "new_entries"],
}

PROMPT = """You maintain the route table of an API gateway. Text requests are matched
by meaning against the entries below; each entry names the targets (server.tool)
that answer it. Entries of kind "service" receive text requests.

Entries:
{entries}

Text requests from the last refresh window that matched no entry, or matched
two entries too closely:
{unrouted}

Propose changes that would route these requests correctly next time:
- new_examples: a new example request for an existing entry, only where an
  unrouted request clearly belongs to it and is not excluded by its Does NOT
  sentence.
- new_entries: a joint entry (kind service) when a request needs two existing
  targets together. Use only targets that appear above. The id starts with
  "service:" and does_not starts with "Does NOT".
Change at most one entry in total. Return empty lists when nothing fits."""


# ---------------------------------------------------------------- the registry

def load_registry(path=None):
    path = path or REGISTRY
    entries = []
    for f in sorted(glob.glob(f"{path}/**/*.yaml", recursive=True)):
        with open(f) as fh:
            doc = yaml.safe_load(fh)
        entries.append({
            "id": doc["id"],
            "kind": doc["kind"],
            "targets": list(doc.get("targets") or []),
            "description": " ".join(str(doc["description"]).split()),
            "does_not": " ".join(str(doc.get("does_not", "")).split()),
            "examples": list(doc.get("examples") or []),
            "owner": doc.get("owner", ""),
            "source": "registry",
        })
    return entries


def known_targets(registry):
    """Targets that exist: every reviewed tool, and every reviewed agent skill."""
    return {t for e in registry if e["kind"] in ("tool", "skill") for t in e["targets"]}


def base_entries(registry, current):
    """The reviewed registry plus what earlier accepted proposals added to it."""
    entries = {e["id"]: dict(e, examples=list(e["examples"])) for e in registry}
    if current:
        for e in current["entries"]:
            if e.get("source") == "model" and e["id"] not in entries:
                entries[e["id"]] = {k: v for k, v in e.items() if k != "vector"}
            elif e["id"] in entries:
                extra = [x for x in e.get("proposed_examples", [])
                         if x not in entries[e["id"]]["examples"]]
                entries[e["id"]]["examples"] += extra
                entries[e["id"]]["proposed_examples"] = extra
    return list(entries.values())


# ---------------------------------------------------------------- Listing 4.2, #B

def apply(proposal, base):
    """The table the proposal would produce, and the ids it touches."""
    entries = {e["id"]: dict(e, examples=list(e["examples"]),
                             proposed_examples=list(e.get("proposed_examples", [])))
               for e in base}
    touched = set()
    for p in proposal.get("new_examples", []):
        e = entries.get(p.get("entry_id"))
        if e is None:
            touched.add(f"unknown:{p.get('entry_id')}")
            continue
        if p.get("example") and p["example"] not in e["examples"]:
            e["examples"].append(p["example"])
            e["proposed_examples"].append(p["example"])
            touched.add(e["id"])
    for p in proposal.get("new_entries", []):
        entries[p["id"]] = {"id": p["id"], "kind": "service", "targets": list(p["targets"]),
                            "description": p["description"], "does_not": p["does_not"],
                            "examples": list(p["examples"]), "owner": "refresher",
                            "source": "model", "proposed_examples": []}
        touched.add(p["id"])
    return list(entries.values()), touched


def validate(proposal, registry, base=None):
    """Deterministic checks a reviewer can read. Returns a list of errors."""
    base = base if base is not None else registry
    candidate, touched = apply(proposal, base)
    errors = []
    targets = known_targets(registry)
    seen = set()
    for e in candidate:
        if e["id"] in seen:
            errors.append(f"{e['id']}: duplicate id")
        seen.add(e["id"])
        if e["kind"] not in KINDS:
            errors.append(f"{e['id']}: unknown kind {e['kind']}")
        if not e["targets"]:
            errors.append(f"{e['id']}: no targets")
        for t in e["targets"]:
            if t.startswith("/") or "/checkout" in t:
                errors.append(f"{e['id']}: target {t} is a path; nothing may route under /checkout")
            elif t not in targets:
                errors.append(f"{e['id']}: target {t} is not in the registry")
        if not e["does_not"].startswith("Does NOT"):
            errors.append(f"{e['id']}: missing Does NOT sentence")
    for t in sorted(x for x in touched if x.startswith("unknown:")):
        errors.append(f"{t[8:]}: proposal names an entry that does not exist")
    allowed = math.floor(config.MAX_CHANGE_SHARE * len(base) + 1e-9)
    if len(touched) > allowed:
        errors.append(f"proposal changes {len(touched)} entries; at most {allowed}"
                      f" ({int(config.MAX_CHANGE_SHARE * 100)} percent of {len(base)}) may change")
    return errors


# ---------------------------------------------------------------- tools/list drift

def check_tool_lists(registry):
    """Compare each MCP server's tools/list with the reviewed tool entries.

    The registry keeps the reviewed text; a difference is an alert, never an
    automatic update (section 4.5.5). Returns a list of alert strings.
    """
    reviewed = {e["targets"][0]: e["description"] for e in registry if e["kind"] == "tool"}
    alerts, served = [], set()
    for server, url in config.MCP_SERVERS.items():
        try:
            r = httpx.post(url, timeout=5, json={"jsonrpc": "2.0", "id": 1,
                                                 "method": "tools/list", "params": {}},
                           headers={"MCP-Protocol-Version": config.MCP_PROTOCOL_VERSION,
                                    "Mcp-Method": "tools/list"})
            tools = r.json()["result"]["tools"]
        except Exception as exc:
            alerts.append(f"{server}: tools/list unavailable ({type(exc).__name__})")
            continue
        for t in tools:
            key = f"{server}.{t['name']}"
            served.add(key)
            if key not in reviewed:
                alerts.append(f"{key}: served but not in the reviewed registry; not added")
            elif reviewed[key] != " ".join(t["description"].split()):
                alerts.append(f"{key}: description differs from the reviewed registry")
    for key in sorted(set(reviewed) - served):
        alerts.append(f"{key}: in the registry but not served")
    for a in alerts:
        log.error("ALERT %s", a)
    return alerts


# ---------------------------------------------------------------- publish

def current_table():
    return db.one("SELECT t.version, t.entries, t.published_at FROM route_table_pointer p"
                  " JOIN route_tables t ON t.version = p.version WHERE p.name = 'current'")


def unrouted_sample(since, n):
    rows = db.query("SELECT text, reason FROM unrouted_requests"
                    + (" WHERE at > %s" if since else "") + " ORDER BY random() LIMIT %s",
                    ((since, n) if since else (n,)))
    return rows


def describe(entries, unrouted):
    lines = [f"- {e['id']} ({e['kind']}) -> {', '.join(e['targets'])}: {e['description']}"
             f" {e['does_not']} Examples: {json.dumps(e['examples'])}" for e in entries]
    misses = [f"- [{r['reason']}] {r['text']}" for r in unrouted] or ["(none yet)"]
    return PROMPT.format(entries="\n".join(lines), unrouted="\n".join(misses))


def log_proposal(status, proposal, errors, version=None):
    db.execute("INSERT INTO route_proposals (status, proposal, errors, version)"
               " VALUES (%s,%s,%s,%s)",
               (status, db.jsonb(proposal) if proposal is not None else None, errors, version))


def next_version():
    return db.one("SELECT coalesce(max(version), 0) + 1 AS v FROM route_tables")["v"]


def publish(entries, version):
    db.execute("INSERT INTO route_tables (version, embedding_model, threshold, margin, entries)"
               " VALUES (%s,%s,%s,%s,%s)",
               (version, config.EMBEDDING_MODEL, config.THRESHOLD, config.MARGIN,
                db.jsonb(entries)))
    for e in entries:
        db.execute(
            "INSERT INTO capabilities (id, kind, targets, description, does_not, examples,"
            " owner, embedding, embedding_model, table_version)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s::vector,%s,%s)"
            " ON CONFLICT (id) DO UPDATE SET kind = EXCLUDED.kind, targets = EXCLUDED.targets,"
            " description = EXCLUDED.description, does_not = EXCLUDED.does_not,"
            " examples = EXCLUDED.examples, owner = EXCLUDED.owner,"
            " embedding = EXCLUDED.embedding, embedding_model = EXCLUDED.embedding_model,"
            " table_version = EXCLUDED.table_version",
            (e["id"], e["kind"], e["targets"], e["description"], e["does_not"], e["examples"],
             e["owner"], db.vector_literal(e["vector"]), config.EMBEDDING_MODEL, version))
    db.execute("DELETE FROM capabilities WHERE table_version <> %s", (version,))
    db.execute("INSERT INTO route_table_pointer (name, version) VALUES ('current', %s)"
               " ON CONFLICT (name) DO UPDATE SET version = EXCLUDED.version, moved_at = now()",
               (version,))


def refresh_route_table():
    registry = load_registry()
    reg_errors = validate({"new_examples": [], "new_entries": []}, registry)
    if reg_errors:
        for err in reg_errors:
            log.error(err)
        raise SystemExit("reviewed registry is invalid; the current table stays")
    alerts = check_tool_lists(registry)
    current = current_table()
    base = base_entries(registry, current)

    accepted = False
    proposal = model.ask_model(                                                   # A
        describe(base, unrouted_sample(current["published_at"] if current else None,
                                       config.UNROUTED_SAMPLE)),
        schema=RouteTableProposal, job="refresher",
        timeout=config.PROPOSAL_TIMEOUT_S, fallback=None)
    if proposal is None:
        log_proposal("no_proposal", None, [])
        if current is not None:
            return {"published_version": None, "kept_version": current["version"],
                    "reason": "no proposal"}                    # keep the current table
        entries = base                                          # first run: nothing to keep
    else:
        errors = validate(proposal, registry, base)                                # B
        if errors:
            log_proposal("proposal_rejected", proposal, errors)
            for err in errors:
                log.warning("proposal_rejected: %s", err)
            if current is not None:
                return {"published_version": None, "kept_version": current["version"],
                        "reason": "proposal_rejected", "errors": errors}
            entries = base
        else:
            entries, _ = apply(proposal, base)
            accepted = True

    for entry in entries:                                                         # C
        entry["vector"] = model.embed_entry(entry["description"], entry["examples"],
                                            job="refresher")
    version = next_version()
    publish(entries, version)                                                     # D
    if accepted:
        log_proposal("accepted", proposal, [], version)
    return {"published_version": version, "entries": len(entries),
            "proposal": "none" if proposal is None else
            {"new_examples": len(proposal.get("new_examples", [])),
             "new_entries": len(proposal.get("new_entries", []))},
            "tool_list_alerts": alerts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=int, default=0, help="seconds between runs; 0 runs once")
    args = ap.parse_args()
    while True:
        try:
            print(json.dumps(refresh_route_table(), default=str), flush=True)
        except SystemExit:
            if not args.every:
                raise
        except Exception:
            log.exception("refresh failed; the gateway keeps the table it has")
            if not args.every:
                raise SystemExit(1)
        if not args.every:
            return
        time.sleep(args.every)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    main()
