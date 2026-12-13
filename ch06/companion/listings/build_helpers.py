"""Names the listings import, so each listing file is valid Python on its own.

The listings show the chapter's code; the behaviour lives in ../build/app/.
Every name here is a placeholder that points to the module implementing it.
"""


class _Placeholder:
    def __init__(self, name, where):
        self.name, self.where = name, where

    def __call__(self, *args, **kwargs):
        raise NotImplementedError(f"{self.name} is implemented in {self.where}")

    def __getattr__(self, attr):
        return _Placeholder(f"{self.name}.{attr}", self.where)


_WHERE = {
    "build/app/investigator/correlate.py": [
        "Group", "GroupSummary", "group_by_trace", "lines_without_trace", "nearest_group",
        "rule_summary", "summary_prompt", "cites_only"],
    "build/app/common/model.py": ["ask_model", "embed", "call_inside_envelope", "caller_name",
                                  "MODEL_NAME", "PROVIDER"],
    "build/app/common/telemetry.py": ["signature_of"],
    "build/app/proposer/main.py": ["ForReview", "Rejected", "backtest", "last"],
    "build/app/investigator/main.py": ["NextStep", "Stop", "build_candidate", "next_step_prompt"],
    "build/app/investigator/tools.py": ["READ_ONLY_TOOLS", "platform_context"],
    "build/app/opsquery/ask.py": ["CATALOG", "Answer", "Explanation", "Queries", "context",
                                  "dashboard_link", "explain_prompt", "query_prompt",
                                  "run_read_only", "table_of"],
    "build/app/opsquery/checks.py": ["check"],
    "build/app/common/db.py": ["db"],
    "build/app/replay/main.py": ["kafka", "orders_db", "pool_healthy", "replay_from_dlq", "replays"],
}
for _where, _names in _WHERE.items():
    for _n in _names:
        globals()[_n] = _Placeholder(_n, _where)
