"""Listing 1.3 An autoscaler that reasons over context, with the static rule as its floor.

The runnable version is ../build/app/autoscaler/decide.py.
"""
from build_helpers import (ScaleDecision, ask_model, describe)  # noqa: F401


def static_rule(metrics):                                    #A
    return ScaleDecision(scale_up=metrics.cpu_percent > 70)

def should_scale_up(metrics, context):
    return ask_model(
        prompt=describe(metrics, context),                   #B
        schema=ScaleDecision,         # scale_up, reason, confidence
        timeout_s=2,
        min_confidence=0.6,                                  #C
        fallback=static_rule(metrics)                        #D
    )

# #A The old rule survives as the deterministic floor.
# #B Request rate and queue depth, which a person on call would check first.
# #C An answer below this confidence counts as no answer.
# #D A timeout, a malformed answer or a low-confidence answer all return the static
#    decision.
