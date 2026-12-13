"""Decisions the investigation agent leaves to code (section 6.5.3)."""
from common import db

SEV_ORDER = ["SEV1", "SEV2", "SEV3", "SEV4"]


def severity_floor(alert, window_min):
    """Rules set the floor: a burn-rate page is SEV2; a SEV1 triage decision makes it SEV1."""
    floor = "SEV2" if alert["labels"].get("kind") == "burn_rate" else "SEV3"
    sev1 = db.one("SELECT count(*) AS n FROM triage_decisions WHERE severity = 'SEV1'"
                  " AND at > now() - %s::interval", (f"{window_min} minutes",))
    return "SEV1" if sev1 and sev1["n"] else floor


def more_severe(a, b):
    return a if SEV_ORDER.index(a) <= SEV_ORDER.index(b) else b


def confirmed_links(alert_service, named, groups):
    """A named service is notified only if a trace or a shared signature links it."""
    ok = []
    for svc in named:
        if svc == alert_service:
            continue
        for g in groups:
            by_trace = {}
            for l in g.lines:
                if l.get("trace_id"):
                    by_trace.setdefault(l["trace_id"], set()).add(l["service"])
            if any({alert_service, svc} <= s for s in by_trace.values()):
                ok.append(svc)
                break
            sigs = {}
            for (s, sig) in g.signatures:
                sigs.setdefault(sig, set()).add(s)
            if any({alert_service, svc} <= s for s in sigs.values()):
                ok.append(svc)
                break
    return ok
