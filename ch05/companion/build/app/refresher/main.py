"""The refresher job (sections 5.3.2 and 5.6.2).

Reads the reviewed registry files, embeds each entry with one call, asks the
model once for proposed examples from unrouted notes, validates the result
and publishes a new route-table version. Proposals are stored for review and
never applied by this job.

Cost of one run: one ask_model call plus one embedding call per entry.
"""
import glob
import json
import logging
import os

import yaml

from common import config, db, model

log = logging.getLogger("refresher")
REGISTRY = os.getenv("REGISTRY_DIR", "/registry")
KINDS = {"event_type", "service", "tool", "skill"}
PRIORITIES = {"normal", "urgent"}

PROPOSAL_PROMPT = """You maintain a route table of event types. A router matches each
customer delivery note against them and, on a match, publishes a derived event. Each entry has a description, a
Does NOT sentence and example notes.

Entries:
{entries}

Notes from the last refresh window that matched no entry:
{unrouted}

Propose up to three new example notes for existing entries, only where a note
above clearly belongs to that entry and is not excluded by its Does NOT
sentence. Answer with JSON only, in this form:
{{"proposals": [{{"entry_id": "...", "example": "...", "why": "..."}}]}}
Use an empty list when nothing fits."""


def load_registry():
    entries = []
    for path in sorted(glob.glob(f"{REGISTRY}/**/*.yaml", recursive=True)):
        with open(path) as f:
            doc = yaml.safe_load(f)
        entries.append({
            "id": doc["id"],
            "kind": doc["kind"],
            "targets": doc.get("targets", []),
            "topics": [doc["topic"]] if doc.get("topic") else [],
            "priority": doc.get("priority", "normal"),
            "category": doc.get("category", doc["id"].split(":")[-1].replace("-", "_")),
            "description": " ".join(doc["description"].split()),
            "does_not": doc.get("does_not", ""),
            "examples": doc.get("examples", []),
            "owner": doc.get("owner"),
            "file": os.path.relpath(path, REGISTRY),
        })
    return entries


def validate(entries):
    errors = []
    ids = set()
    for e in entries:
        if e["id"] in ids:
            errors.append(f"{e['id']}: duplicate id")
        ids.add(e["id"])
        if e["kind"] not in KINDS:
            errors.append(f"{e['id']}: unknown kind {e['kind']}")
        if e["priority"] not in PRIORITIES:
            errors.append(f"{e['id']}: unknown priority {e['priority']}")
        if e["kind"] == "event_type":
            if not e["topics"] or any(t not in config.DERIVED_TOPICS for t in e["topics"]):
                errors.append(f"{e['id']}: event type must publish to a declared derived topic")
            if not e["does_not"].startswith("Does NOT"):
                errors.append(f"{e['id']}: missing Does NOT sentence")
    return errors


def run():
    entries = load_registry()
    errors = validate(entries)
    if errors:
        for err in errors:
            log.error(err)
        raise SystemExit("registry rejected; the last good route table stays current")

    for e in entries:                      # one embedding call per entry
        texts = [e["description"]] + e["examples"]
        e["vectors"] = model.embed(texts, job="refresher", input_type="document",
                                   timeout_ms=30000, retries=1, wait_on_rate_limit_s=300)

    unrouted = [r["note"] for r in db.query(
        "SELECT DISTINCT o.note FROM unrouted_notes o ORDER BY o.note LIMIT 200")]
    listing = "\n".join(f"- {e['id']}: {e['description']} {e['does_not']}"
                        f" Examples: {e['examples']}" for e in entries if e["kind"] == "event_type")
    proposal = model.ask_model(                                  # one ask_model call
        PROPOSAL_PROMPT.format(entries=listing,
                               unrouted="\n".join(f"- {n}" for n in unrouted) or "(none yet)"),
        job="refresher", max_tokens=800, fallback={"proposals": []})
    known = {e["id"] for e in entries}
    for p in (proposal or {}).get("proposals", [])[:3]:
        if p.get("entry_id") in known and p.get("example"):
            db.execute("INSERT INTO route_proposals (entry_id, example, why) VALUES (%s,%s,%s)",
                       (p["entry_id"], p["example"], p.get("why")))

    row = db.one(
        "INSERT INTO route_tables (entries, embedding_model) VALUES (%s,%s) RETURNING version",
        (db.jsonb(entries), config.EMBEDDING_MODEL))
    version = row["version"]
    for e in entries:
        db.execute(
            "INSERT INTO capabilities (id, kind, targets, calls, description, does_not,"
            " examples, owner, table_version) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            " ON CONFLICT (id) DO UPDATE SET kind = EXCLUDED.kind, targets = EXCLUDED.targets,"
            " calls = EXCLUDED.calls, description = EXCLUDED.description,"
            " does_not = EXCLUDED.does_not, examples = EXCLUDED.examples,"
            " owner = EXCLUDED.owner, table_version = EXCLUDED.table_version",
            (e["id"], e["kind"], e["targets"],
             db.jsonb({"topic": (e["topics"] or [None])[0], "priority": e["priority"]}),
             e["description"], e["does_not"], db.jsonb(e["examples"]), e["owner"], version))
    db.execute("DELETE FROM unrouted_notes")
    print(json.dumps({"published_version": version, "entries": len(entries),
                      "event_types": sum(e["kind"] == "event_type" for e in entries),
                      "proposals_for_review": len((proposal or {}).get("proposals", []))}))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    run()
