"""Callers, the per-caller tool allowlist and per-tool rate limits (section 4.5.3).

The read-only rule is enforced twice: each MCP tool carries readOnlyHint, and
the gateway refuses any tool that is not on the caller's allowlist or is not
marked read-only (Table 4.4).
"""
import threading
import time
from dataclasses import dataclass

from common import config


@dataclass(frozen=True)
class Caller:
    name: str
    tenant: str
    customer_id: str
    tools: frozenset


def callers():
    out = {}
    if config.DEV_TOKEN:
        out[config.DEV_TOKEN] = Caller(
            "support-assistant", tenant="dev", customer_id="c_1001",
            tools=frozenset({"get_order", "list_orders", "list_charges",
                             "search_catalog", "get_product"}))
    if config.STOREFRONT_TOKEN:
        out[config.STOREFRONT_TOKEN] = Caller(
            "storefront-agent", tenant="dev", customer_id="",
            tools=frozenset({"search_catalog", "get_product"}))
    return out


def authenticate(authorization):
    """The same bearer check as every other route; a text request gets no extra trust."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return callers().get(authorization.split(None, 1)[1].strip())


# Calls per minute, per caller and tool. A tool that runs a search costs more
# than one that reads a row, so it gets a lower limit.
RATE_LIMITS = {"get_order": 60, "list_orders": 30, "list_charges": 30,
               "search_catalog": 20, "get_product": 60}


class RateLimiter:
    def __init__(self, limits=None, clock=time.monotonic):
        self.limits = limits or RATE_LIMITS
        self.clock = clock
        self._buckets = {}
        self._lock = threading.Lock()

    def allow(self, caller, tool):
        per_minute = self.limits.get(tool, 10)
        now = self.clock()
        with self._lock:
            tokens, last = self._buckets.get((caller, tool), (per_minute, now))
            tokens = min(per_minute, tokens + (now - last) * per_minute / 60)
            if tokens < 1:
                self._buckets[(caller, tool)] = (tokens, now)
                return False
            self._buckets[(caller, tool)] = (tokens - 1, now)
            return True


limiter = RateLimiter()


def allowed(caller, tool, definition):
    """Allowlist plus the read-only flag on the tool definition."""
    if definition is None:
        return False, "unknown_tool"
    if tool not in caller.tools:
        return False, "not_on_allowlist"
    if not (definition.get("annotations") or {}).get("readOnlyHint"):
        return False, "not_read_only"
    return True, None
