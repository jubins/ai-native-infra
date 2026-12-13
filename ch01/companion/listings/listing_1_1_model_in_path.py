"""Listing 1.1 A model in the request path.

The runnable version is ../build/app/gateway/main.py.
"""
from build_helpers import (ask_model, describe, forward)  # noqa: F401


def handle_request(request):
    backend = ask_model(                                    #A
        prompt="Which backend should handle this? " + describe(request),
        timeout_s=2                                         #B
    )
    return forward(request, backend)                        #C

# #A Every request waits on a model call, so latency and cost grow with traffic.
# #B No schema and no fallback. A malformed answer reaches forward() unchecked.
# #C If the model is slow, so is the request. If the model is down, so is the gateway.
