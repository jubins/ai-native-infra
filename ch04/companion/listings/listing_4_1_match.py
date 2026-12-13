"""Listing 4.1 Matching a request against the route table.

The runnable version is ../build/app/gateway/routing.py.
"""
from build_helpers import (Clarify, Fallback, Route, embed)  # noqa: F401


THRESHOLD = 0.60                                                #A
MARGIN    = 0.05

def match(request_text, table):
    vector = embed(request_text, timeout_s=0.04)                #B
    if vector is None:
        return Fallback(reason="embedding_timeout")
    best, runner_up = table.nearest(vector, k=2)                #C
    if best.score < THRESHOLD:
        return Fallback(reason="below_threshold")
    if best.score - runner_up.score < MARGIN:
        return Clarify(options=[best, runner_up])               #D
    return Route(targets=best.targets, score=best.score)        #E

# #A Both values come from labeled traffic and are read from configuration. The route
#    table records which values it was tested with.
# #B The only call that leaves the gateway. A missing vector is an expected result
#    with its own fallback.
# #C A nearest-neighbour search over the published table held in memory. No database
#    call on the request path.
# #D Two close matches mean the request is ambiguous. The caller chooses, and the
#    gateway never guesses.
# #E An entry can name more than one service, which is how the double-charge question
#    reaches both Orders and Checkout.
