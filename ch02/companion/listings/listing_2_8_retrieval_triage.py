"""Listing 2.8 Retrieval feeding the triage prompt.

The runnable version is ../build/triage/tools.py.
"""
from datetime import timedelta

from build_helpers import (EMBEDDING_MODEL, SIMILAR_INCIDENTS_SQL, DatabaseError,  # noqa: F401
                           Timeout, TriageDecision, ask_model, build_triage_prompt,
                           db, decision_cache, embed, log_retrieval_failure,
                           matches_emitting_service, rule_based_triage, signature_of)


def triage(log_line):
    signature = signature_of(log_line)
    if cached := decision_cache.get(signature):                    #A
        return cached
    incidents = []
    try:
        incidents = db.query(SIMILAR_INCIDENTS_SQL, embed(signature),
                             EMBEDDING_MODEL, timeout_s=0.2)       #B
    except (Timeout, DatabaseError):
        log_retrieval_failure()
    decision = ask_model(
        prompt=build_triage_prompt(log_line, incidents),
        schema=TriageDecision, timeout_s=5, min_confidence=0.6,
        domain_check=lambda d: matches_emitting_service(d, log_line),
        fallback=rule_based_triage(log_line))                        #C
    if decision.source == "model": decision_cache.set(signature, decision, ttl=timedelta(minutes=10))
    return decision

# #A The signature is the cache key, so every repeat of one failure inside ten minutes
#    costs no model call.
# #B Retrieval has its own timeout. When it fails, triage runs without history.
# #C The existing regular-expression rules, kept as the deterministic fallback.
