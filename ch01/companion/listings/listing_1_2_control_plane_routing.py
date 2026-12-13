"""Listing 1.2 The same decision, moved into the control plane.

The runnable version is ../build/app/control_plane/routing.py.
"""
from build_helpers import (RoutingTable, ask_model, describe, forward, next_version,  # noqa: F401
                           publish, routing_table, valid)


# Control plane: runs every five minutes
def refresh_routing_table(telemetry):
    proposal = ask_model(
        prompt=describe(telemetry.misrouted_samples),       #A
        schema=RoutingTable,
        timeout_s=30,
        fallback=None
    )
    if proposal is None or not valid(proposal):             #B
        return                         # keep the current table
    publish(proposal, version=next_version())               #C

# Fast path: runs on every request
def handle_request(request):
    backend = routing_table.lookup(request.path)            #D
    return forward(request, backend)

# #A The model sees a batch of evidence instead of one request, and it has time to
#    reason about it.
# #B Deterministic code decides whether the proposal is used at all.
# #C Versioning makes a bad table a rollback of a few seconds.
# #D A hash lookup. No model anywhere near the request.
