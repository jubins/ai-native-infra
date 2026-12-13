"""In-memory timings for the gateway's own work, served at /internal/stats.

check_ms is bundle lookup, validation and mapping (the work Listing 3.1 adds).
gateway_ms is the gateway's total time minus the wait on the upstream service.
scripts/measure_run.sh reads these; nothing is written per request.
"""
from collections import deque

_check = deque(maxlen=20000)
_gateway = deque(maxlen=20000)
counts = {"checked": 0, "rejected": 0, "forwarded": 0}


def record_check(check_ms, rejected, gateway_ms=None):
    _check.append(check_ms)
    counts["checked"] += 1
    if rejected:
        counts["rejected"] += 1
    else:
        counts["forwarded"] += 1
        if gateway_ms is not None:
            _gateway.append(gateway_ms)


def _pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, int(p / 100 * len(s)))], 3)


def snapshot():
    return {**counts,
            "check_ms": {"n": len(_check), "p50": _pct(_check, 50), "p95": _pct(_check, 95)},
            "gateway_ms": {"n": len(_gateway), "p50": _pct(_gateway, 50),
                           "p95": _pct(_gateway, 95)}}


def reset():
    _check.clear()
    _gateway.clear()
    for k in counts:
        counts[k] = 0
