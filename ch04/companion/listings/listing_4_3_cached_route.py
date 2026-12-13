"""Listing 4.3 A decision cache keyed by caller, normalized text and table version.

The runnable version is ../build/app/gateway/routing.py.
"""
from datetime import timedelta

from build_helpers import (decision_cache, match, normalize)  # noqa: F401


def cached_route(request, table):
    key = (request.caller, normalize(request.text), table.version)#A
    hit = decision_cache.get(key)
    if hit is not None:
        return hit                                              #B
    decision = match(request.text, table)
    if decision.kind == "route":
        decision_cache.set(key, decision, ttl=timedelta(minutes=10))  #C
    return decision

# #A The table version is part of the key, so publishing a new table makes every older
#    entry unreachable at once.
# #B A hit returns where to send the request. Response bodies are never stored here.
# #C Only routes are cached. A fallback or a clarifying question is computed again,
#    because the next table may handle the request.
