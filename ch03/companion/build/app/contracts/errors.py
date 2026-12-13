"""The shared error format (Listing 3.5) and the recovery table (Table 3.3).

The gateway writes these bodies for bad input and upstream failures, and the
catalog service uses the same function, so every caller parses one shape.
"""

TYPES = ("validation_error", "auth_error", "rate_limit", "server_error")

# Table 3.3 Error types and the caller's recovery action
RECOVERY = {
    "validation_error": "Fix the input named by field and hint, then retry once",
    "auth_error": "Refresh credentials if allowed, otherwise escalate",
    "rate_limit": "Wait for retry_after_ms, then resume",
    "server_error": "Retry with backoff up to a fixed limit",
}

STATUS_TEXT = {200: "OK", 202: "Accepted", 404: "Not Found", 422: "Unprocessable Content",
               502: "Bad Gateway", 503: "Service Unavailable"}


def error_body(error_code, type, message, field=None, hint=None, retryable=False,
               retry_after_ms=None):
    """Build the body in the key order of Listing 3.5. Absent keys are left out."""
    if type not in TYPES:
        raise ValueError(f"unknown error type {type}")
    body = {"error_code": error_code, "type": type, "message": message}
    if field is not None:
        body["field"] = field
    if hint is not None:
        body["hint"] = hint
    body["retryable"] = retryable
    if retry_after_ms is not None:
        body["retry_after_ms"] = retry_after_ms
    return body


def error_response(status, *, type, error_code, message, field=None, hint=None,
                   retryable=False, retry_after_ms=None):
    """(status, body) for one error. Listing 3.1 calls this for every rejected request."""
    return status, error_body(error_code, type, message, field, hint, retryable, retry_after_ms)
