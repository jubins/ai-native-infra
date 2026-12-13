"""Listing 2.5 ask_model: a model call inside the safety envelope.

The runnable version is ../build/triage/envelope.py.
"""
from build_helpers import (ProviderError, StepLimitReached, Timeout, model_client,  # noqa: F401
                           now, result)


def ask_model(prompt, schema, timeout, fallback,
              min_confidence=0.0, domain_check=None, retries=1):
    deadline = now() + timeout                                     #A
    for attempt in range(retries + 1):
        try:
            response = model_client.generate(input=prompt,
                response_schema=schema, deadline=deadline)
            break
        except (Timeout, ProviderError, StepLimitReached) as error:
            if not error.retryable or attempt == retries or now() >= deadline:
                return result(fallback, "fallback", reason=error)
    answer = schema.try_validate_json(response.text)              #B
    if response.stop_reason == "max_tokens" or answer is None:
        return result(fallback, "fallback", reason="invalid")
    if answer.confidence < min_confidence:
        return result(fallback, "fallback", reason="low_confidence")
    if domain_check and not domain_check(answer):                  #C
        return result(fallback, "fallback", reason="domain_check")
    return result(answer, "model", usage=response.usage)           #D

# #A One deadline covers the whole call, retries included.
# #B An invalid answer is a normal outcome with a known path, so validation returns
#    None instead of raising.
# #C Facts the code already knows. When the model contradicts them, the model loses.
# #D Every result carries its source and reason, so the audit log can tell the paths
#    apart.
