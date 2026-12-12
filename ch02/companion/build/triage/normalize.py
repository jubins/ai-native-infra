"""Listing 2.6: normalizing the log line and fitting the prompt to a token budget.

normalize() is what the model sees: timestamps, pod suffixes and hexadecimal
identifiers become placeholders, and counters such as waiting=143 stay.
signature_of() is the cache key: it also replaces counters, so two lines for
the same failure with different counts share one cache entry (section 2.4.2).
"""
import hashlib
import math
import re

from config import INPUT_BUDGET

TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")
POD_SUFFIX = re.compile(r"(?<=-pod-)[a-z0-9]+\b")
# At least one digit and one letter, four or more hex characters: matches
# trace=ab12 and 32-character trace IDs, leaves words such as "add" or "dead"
# and plain counters such as 143 alone.
HEX_ID = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{4,}\b")
COUNTER = re.compile(r"(?<==)\d+(?:\.\d+)?\b")
TIMESTAMP_ONLY = re.compile(r"^\s*" + TIMESTAMP.pattern)


def normalize(line):
    for pattern, placeholder in [
        (TIMESTAMP, "<ts>"),
        (POD_SUFFIX, "<pod>"),
        (HEX_ID, "<id>"),
    ]:
        line = pattern.sub(placeholder, line)
    return " ".join(line.split())


def signature_of(line):
    """The cache key: the normalized line with counters replaced as well."""
    return COUNTER.sub("<n>", normalize(line))


def signature_hash(signature):
    return hashlib.sha1(signature.encode()).hexdigest()[:16]


def event_time(line):
    """The original timestamp, passed to the agent as metadata (section 2.4.2)."""
    m = TIMESTAMP_ONLY.match(line)
    return m.group(0).strip() if m else None


def count_tokens(parts):
    """An estimate, not a tokenizer: about 3.5 characters per token.

    Section 2.4.1 says machine text runs below the four-characters rule of
    thumb, so the estimate leans high. Exact counts for Table 2.2 come from
    scripts/count_tokens.sh, which uses a real tokenizer.
    """
    text = "\n".join(parts)
    return math.ceil(len(text) / 3.5)


TRIAGE_INSTRUCTIONS = "Triage one error log line. Answer with a TriageDecision."


def build_triage_prompt(log_line, incidents, instructions=TRIAGE_INSTRUCTIONS,
                        budget=INPUT_BUDGET):
    parts = [
        instructions,
        "Log line: " + normalize(log_line),
    ]
    ts = event_time(log_line)
    if ts:
        parts.append("Event time (metadata): " + ts)
    for incident in incidents:          # ordered by similarity, most similar first
        summary = incident["summary"] if isinstance(incident, dict) else str(incident)
        if count_tokens(parts + [summary]) > budget:
            break
        parts.append("Past incident: " + summary)
    return "\n".join(parts)
