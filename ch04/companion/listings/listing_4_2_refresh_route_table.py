"""Listing 4.2 The refresher job that proposes and publishes the route table.

The runnable version is ../build/app/refresher/main.py.
"""
from build_helpers import (RouteTableProposal, ask_model, audit, describe, embed,  # noqa: F401
                           publish, route_tables, validate)


def refresh_route_table(registry, unrouted):           # every 10 minutes
    proposal = ask_model(
        prompt=describe(registry.entries(), unrouted.sample(200)),#A
        schema=RouteTableProposal,
        timeout_s=60,
        fallback=None)
    if proposal is None:
        return                              # keep the current table
    errors = validate(proposal, registry)                       #B
    if errors:
        audit.log("proposal_rejected", proposal, errors)
        return
    for entry in proposal.entries:
        entry.vector = embed(entry.description, entry.examples) #C
    publish(proposal, version=route_tables.next_version())      #D

# #A The model reads the current descriptions and requests that missed. It can propose
#    an entry such as "double charge" that names Orders and Checkout.
# #B Deterministic checks. Every target must exist in the registry, no entry may
#    target a /checkout path, and no more than 10 percent of entries may change in one
#    step.
# #C Vectors are computed once per entry here, never once per request.
# #D Versioned tables mean a bad publish is undone by moving one pointer back.
