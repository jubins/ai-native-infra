"""The worker's three hooks (figure 2.10).

Hooks are plain code that runs on an event, so they hold whether or not the
model follows its instructions (section 2.2.4):

  trigger     start_if_new_signature  on each log line: start the agent only
                                      for a signature the cache does not hold
  PreToolUse  pre_tool_use            before every tool call: only the
                                      read-only tools, the subagent and the
                                      runtime's load_skill may run
  SEV1 rule   sev1_rule_check         before the decision is written: a rule
                                      that says SEV1 cannot be lowered
"""
import json
from dataclasses import replace

from normalize import signature_of, signature_hash

# Every tool the worker is allowed to run. None of them changes state.
READ_ONLY_TOOLS = frozenset({"recent_deploys", "pool_metrics", "search_incidents"})
RUNTIME_BUILTINS = frozenset({"load_skill"})


def pre_tool_use(agent, request):
    """Return (allowed, reason) for one tool request from the model."""
    name = request.name
    if name in RUNTIME_BUILTINS and agent.skills:
        return True, None
    if name in agent.subagents:
        return True, None
    if name in agent.tools and name in READ_ONLY_TOOLS:
        return True, None
    return False, f"tool {name!r} is not on the allowlist"


def start_if_new_signature(log_line, cache):
    """Trigger hook: normalize the line and skip it when the cache holds it."""
    return cache.get(signature_of(log_line)) is None


def sev1_rule_check(decision, rule):
    """If a rule says SEV1, no prompt, skill or log content can lower it."""
    if rule["severity"] != "SEV1" or decision.value["severity"] == "SEV1":
        return decision
    value = dict(decision.value, severity="SEV1")
    trace = dict(decision.trace, sev1_floor_applied=True)
    return replace(decision, value=value, trace=trace)


class DecisionCache:
    """Model decisions by signature in Redis, kept for ten minutes."""

    def __init__(self, url, ttl_s):
        import redis
        self.r = redis.Redis.from_url(url, socket_timeout=0.5)
        self.ttl_s = ttl_s

    @staticmethod
    def key(signature):
        return "triage:decision:" + signature_hash(signature)

    def get(self, signature):
        try:
            raw = self.r.get(self.key(signature))
        except Exception:        # a cache outage means more model calls, not no triage
            return None
        return json.loads(raw) if raw else None

    def set(self, signature, value):
        try:
            self.r.set(self.key(signature), json.dumps(value), ex=self.ttl_s)
        except Exception:
            pass


class MemoryCache:
    """Same interface, for unit tests."""

    def __init__(self):
        self.data = {}

    def get(self, signature):
        return self.data.get(signature)

    def set(self, signature, value):
        self.data[signature] = value
