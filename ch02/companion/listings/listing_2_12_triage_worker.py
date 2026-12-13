"""Listing 2.12 The triage worker.

The runnable version is ../build/triage/worker.py.
"""
from build_helpers import (TRIAGE_AGENT, ask_model, consumer, db, kafka,  # noqa: F401
                           matches_emitting_service, producer, rule_based_triage,
                           sev1_rule_check, signature_of, start_if_new_signature)


# agent: model and effort from .env, max_steps 4, output TriageDecision,
#        tools [recent_deploys, pool_metrics], skills [pool-exhaustion],
#        subagents [incident-search]                               #A
def run_triage_worker():
    for message in kafka.consumer(topic="logs.errors", group="triage"):
        log_line = message.value
        rule = rule_based_triage(log_line)                              #B
        if start_if_new_signature(log_line):                            #C
            decision = ask_model(agent=TRIAGE_AGENT, task=log_line,
                timeout_s=8, min_confidence=0.6, fallback=rule,
                domain_check=lambda d: matches_emitting_service(d, log_line))
            decision = sev1_rule_check(decision, rule)                  #D
            producer.send("triage.decisions", key=signature_of(log_line), value=decision)
            db.insert("triage_decisions", decision.audit_record())
        consumer.commit(message)                                        #E

# #A Four steps cover a deploy lookup, a metrics lookup, an incident search and the
#    answer. A run that needs more ends in the fallback.
# #B The rules run on every line. Their answer is both the fallback and the floor.
# #C The trigger hook. It normalizes the line and skips it when the cache already
#    holds its signature.
# #D The MAY NOT row in code. If a rule says SEV1, no prompt, skill or log content can
#    lower it.
# #E The offset is committed after the writes, and the cache records a signature only
#    once a model decision is written (fallback decisions are not cached), so a crash
#    replays the message and the replay produces the decision again.
