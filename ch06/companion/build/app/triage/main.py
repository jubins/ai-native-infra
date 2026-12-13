"""The triage worker, rules only in this build: one decision per new error
signature, naming the emitting service's owner (ADR-007). Its decisions are
evidence for the investigation agent and stay as they are.
"""
import json
import re

from common import bus, config, db, telemetry

telemetry.setup("triage-worker")
SEV1 = re.compile(r"payment|charge|data loss", re.I)
SEV2 = re.compile(r"pool|connection|timeout|dead-letter|dlq|moved to", re.I)


def owner_of(service):
    row = db.one("SELECT owner FROM capabilities WHERE id = %s", (service,))
    return row["owner"] if row else service


if __name__ == "__main__":
    c = bus.consumer("triage-worker", [config.LOGS_TOPIC])
    p = bus.producer()
    while True:
        msgs = c.consume(num_messages=200, timeout=1.0)
        for m in msgs:
            if m.error():
                continue
            r = json.loads(m.value())
            sig = telemetry.signature_of(r["message"])
            sev = "SEV1" if SEV1.search(sig) else "SEV2" if SEV2.search(sig) else "SEV3"
            row = db.one("INSERT INTO triage_decisions (service, signature, severity, owner, source)"
                         " VALUES (%s,%s,%s,%s,'rules') ON CONFLICT DO NOTHING RETURNING id",
                         (r["service"], sig, sev, owner_of(r["service"])))
            if row:
                bus.send(p, config.TRIAGE_TOPIC, r["service"],
                         {"id": row["id"], "service": r["service"], "signature": sig,
                          "severity": sev, "owner": owner_of(r["service"])})
        if msgs:
            p.flush(5)
            c.commit(asynchronous=False)
