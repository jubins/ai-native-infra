"""One-shot job: embed the twelve confirmed incidents into the incidents table.

The chapter's init.sql ships the incidents with embeddings already computed.
Vectors depend on the embedding model and its key, so this build computes them
on first start instead: one embedding call for all twelve, recorded in
model_usage. It runs as the platform owner, because the triage role has no
write access to incidents (ADR-007). It is idempotent, and it exits 0 even
when the embedding provider is down, so the platform still starts and triage
runs without history.
"""
import json
import os
import sys

import db
import providers
import usage

SEED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed", "incidents.json")


def main():
    usage.set_sink(db.usage_sink)
    model = providers.embedding_model_name()
    have = db.query("SELECT count(*) AS n FROM incidents WHERE embedding_model = %s", (model,))
    incidents = json.load(open(SEED))
    if have[0]["n"] >= len(incidents):
        print(f"seed: {have[0]['n']} incidents already embedded with {model}")
        return 0
    try:
        vectors = providers.embed([i["summary"] for i in incidents], job="seed",
                                  input_type="document", timeout_s=30)
    except providers.ProviderError as exc:
        print(f"seed: embedding failed ({exc}); triage will run without history",
              file=sys.stderr)
        return 0
    db.query("DELETE FROM incidents WHERE embedding_model = %s", (model,))
    for inc, vec in zip(incidents, vectors):
        db.query("INSERT INTO incidents (summary, service, category, confirmed_by, embedding,"
                 " embedding_model) VALUES (%s, %s, %s, %s, %s::vector, %s)",
                 (inc["summary"], inc["service"], inc["category"], inc["confirmed_by"],
                  "[" + ",".join(f"{x:.6f}" for x in vec) + "]", model))
    print(f"seed: embedded {len(incidents)} incidents with {model}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
