"""Listing 3.8 An agent client that reads the contract and acts on structured errors.

The runnable version is ../build/app/client/agent_client.py.
"""
from build_helpers import (backoff, contracts, escalate, fix, http,  # noqa: F401
                           note_deprecations, service_of, sleep_ms)


def call(operation, args, key=None):
    spec = contracts.get(service_of(operation))                 #A
    request = spec.build(operation, args, idempotency_key=key)
    for attempt in range(3):
        response = http.send(request)
        if response.ok:
            note_deprecations(response.headers)                 #B
            return response.body
        err = response.error
        if err.type == "validation_error" and attempt == 0:
            request = spec.build(operation, fix(args, err.field, err.hint))  #C
        elif err.retryable:
            sleep_ms(err.retry_after_ms or backoff(attempt))
        else:
            return escalate(operation, err)                     #D
    return escalate(operation, "retries_exhausted")

# #A The cached contract is keyed by version. A response header with a newer version
#    triggers a refetch.
# #B Deprecation headers are logged and attached to the agent's next plan, so it
#    switches fields early.
# #C Only one self-correction attempt. A second validation error means the agent
#    misunderstood the operation.
# #D Auth errors and non-retryable failures go to a person or a workflow. The agent
#    never guesses past them.
