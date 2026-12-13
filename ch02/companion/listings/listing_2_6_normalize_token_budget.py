"""Listing 2.6 Normalizing the log line and fitting the prompt to a token budget.

The runnable version is ../build/triage/normalize.py.
"""
from build_helpers import (HEX_ID, POD_SUFFIX, TIMESTAMP, TRIAGE_INSTRUCTIONS,  # noqa: F401
                           count_tokens, join, replace)


INPUT_BUDGET = 1200                                              #A

def normalize(line):
    for pattern, placeholder in [                                #B
        (TIMESTAMP, "<ts>"),
        (POD_SUFFIX, "<pod>"),
        (HEX_ID, "<id>")
    ]:
        line = replace(line, pattern, placeholder)
    return line

def build_triage_prompt(log_line, incidents):
    parts = [
        TRIAGE_INSTRUCTIONS,
        "Log line: " + normalize(log_line)
    ]
    for incident in incidents:                                   #C
        if count_tokens(parts + [incident.summary]) > INPUT_BUDGET:
            break
        parts.append("Past incident: " + incident.summary)
    return join(parts)

# #A The input budget is established from the expected token consumption and latency
#    requirements before constructing the prompt.
# #B Timestamps, pod suffixes, and hexadecimal identifiers are replaced with
#    placeholders. Meaningful counters, such as waiting=143, are preserved.
# #C Past incidents are ordered by similarity, so the least relevant incidents are
#    excluded first when the token budget is reached.
