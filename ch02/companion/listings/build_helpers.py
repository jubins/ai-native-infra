"""Names the listings import, so each listing file is valid Python on its own.

The listings show the chapter's code; the behaviour lives in ../build/.
Every name here is a placeholder that points to the module implementing it,
or says that the chapter 2 build does not implement it.
"""


class _Placeholder:
    def __init__(self, name, where):
        self.name, self.where = name, where

    def __call__(self, *args, **kwargs):
        raise NotImplementedError(f"{self.name}: see {self.where}")

    def __getattr__(self, attr):
        return _Placeholder(f"{self.name}.{attr}", self.where)


class Schema:
    """Base class for the schema in listing 2.1."""


class DatabaseError(Exception):
    """Stands in for the error the listing catches or raises."""


class ProviderError(Exception):
    """Stands in for the error the listing catches or raises."""


class StepLimitReached(Exception):
    """Stands in for the error the listing catches or raises."""


class Timeout(Exception):
    """Stands in for the error the listing catches or raises."""


_NOT_BUILT = "the listing only; the chapter 2 build does not implement it"

_WHERE = {
    "build/triage/providers.py": ["model_client", "embed"],
    "build/triage/envelope.py": ["ask_model", "result", "now"],
    "build/triage/agent.py":
        ["SYSTEM_INSTRUCTIONS", "describe", "error", "skill_index"],
    "build/triage/normalize.py":
        ["HEX_ID", "POD_SUFFIX", "TIMESTAMP", "TRIAGE_INSTRUCTIONS",
         "build_triage_prompt", "count_tokens", "join", "replace", "signature_of"],
    "build/triage/tools.py": ["SIMILAR_INCIDENTS_SQL", "log_retrieval_failure"],
    "build/triage/config.py": ["EMBEDDING_MODEL"],
    "build/triage/db.py": ["db"],
    "build/triage/schema.py": ["TriageDecision"],
    "build/triage/rules.py": ["rule_based_triage", "matches_emitting_service"],
    "build/triage/hooks.py":
        ["decision_cache", "sev1_rule_check", "start_if_new_signature"],
    "build/triage/triage_agent.py": ["TRIAGE_AGENT"],
    "build/triage/worker.py": ["consumer", "kafka", "producer"],
    _NOT_BUILT:
        ["CLASSIFY_INSTRUCTIONS", "message", "number", "one_of", "optional", "text",
         "repo", "sandbox"],
}
for _where, _names in _WHERE.items():
    for _n in _names:
        globals()[_n] = _Placeholder(_n, _where)
