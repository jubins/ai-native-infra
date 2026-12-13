"""Listing 4.7 The /agent/query handler in the gateway.

The runnable version is ../build/app/gateway/main.py.
"""
from build_helpers import (audit, authenticate, bind_arguments, cached_route, mcp,  # noqa: F401
                           parallel, respond, route, route_tables)


@route("POST /agent/query")
def agent_query(request):
    caller   = authenticate(request)                            #A
    table    = route_tables.current()
    decision = cached_route(request, table)
    calls    = bind_arguments(decision, request.text, caller)   #B
    audit.write(caller, request, decision, calls, table.version)#C
    if decision.kind != "route" or calls.missing:
        return respond(decision, ask_for=calls.missing)         #D
    results = parallel(mcp.call(caller, c.tool, c.args) for c in calls)
    return respond(results, headers={"X-Routed-To": decision.targets})#E

# #A The same authentication as every other route. A text request gets no extra trust.
# #B Arguments come from the caller's token and from patterns the service contracts
#    declare, such as the order ID format. No model reads the sentence.
# #C The audit write comes before any call. If it fails, the request fails, and no
#    decision goes unrecorded.
# #D Fallbacks, clarifying questions and missing arguments return the same response
#    format as routes, with a kind field the caller checks.
# #E The handler returns data. The calling agent writes any sentence the customer
#    reads.
