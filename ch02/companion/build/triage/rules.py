"""The existing regular-expression rules (Listing 2.8 #C, Listing 2.12 #B).

They run on every line. Their answer is the fallback when the model path
fails, and their severity is the floor the SEV1 hook enforces.
"""
import re

# (name, pattern, category, severity, severity on checkout)
# Checkout pool exhaustion is SEV1 because checkout failures lose orders
# (Listing 2.11); this is the rule the SEV1 hook enforces.
RULES = [
    ("db_pool", re.compile(r"timeout acquiring a connection|remaining connection slots are reserved"
                           r"|connection pool exhausted", re.I),
     "db_pool_exhausted", "SEV2", "SEV1"),
    ("payment_timeout", re.compile(r"payment (?:provider )?timeout|payment .* timed out", re.I),
     "payment_timeout", "SEV2", "SEV1"),
    ("disk_full", re.compile(r"no space left on device|disk (?:is )?full", re.I),
     "disk_full", "SEV2", "SEV2"),
    ("auth", re.compile(r"invalid jwt|authentication failed|signature verification failed", re.I),
     "auth_failure", "SEV3", "SEV3"),
    ("upstream", re.compile(r"upstream .*timed out|connection refused|read timeout", re.I),
     "upstream_timeout", "SEV3", "SEV3"),
]

_EMITTER = re.compile(r"\b([a-z][a-z0-9]*)-pod-[a-z0-9<>]+")


def emitting_service(log_line):
    m = _EMITTER.search(log_line)
    return m.group(1) if m else "unknown"


def rule_based_triage(log_line):
    """Return the rules' decision for one line, in TriageDecision shape."""
    service = emitting_service(log_line)
    for name, pattern, category, severity, on_checkout in RULES:
        if pattern.search(log_line):
            sev = on_checkout if service == "checkout" else severity
            return {"severity": sev, "service": service, "category": category,
                    "summary": f"Matched the {name} rule.", "confidence": None,
                    "similar_incidents": [], "rule": name}
    return {"severity": "SEV3", "service": service, "category": "other",
            "summary": "No rule matched; default severity.", "confidence": None,
            "similar_incidents": [], "rule": "default"}


def matches_emitting_service(decision, log_line):
    """Domain check: the decision may not name a service other than the emitter."""
    return decision.get("service") == emitting_service(log_line)
