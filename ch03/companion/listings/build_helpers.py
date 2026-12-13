"""Names the listings import, so each listing file is valid Python on its own.

The listings show the chapter's code; the behaviour lives in ../build/.
Every name here is a placeholder that points to the module implementing it,
or says that the chapter 3 build does not implement it.
"""


class _Placeholder:
    def __init__(self, name, where):
        self.name, self.where = name, where

    def __call__(self, *args, **kwargs):
        raise NotImplementedError(f"{self.name}: see {self.where}")

    def __getattr__(self, attr):
        return _Placeholder(f"{self.name}.{attr}", self.where)


_NOT_BUILT = "the listing only; the chapter 3 build does not implement it"

_WHERE = {
    "build/app/contracts/bundle.py": ["bundles"],
    "build/app/contracts/errors.py": ["error_response"],
    "build/app/gateway/handler.py": ["forward"],
    "build/app/contracts/diff.py": ["spec_diff"],
    "build/app/common/model.py": ["ask_model"],
    "build/app/contract_job/draft.py": ["ContractChangeDraft", "describe_change"],
    "build/app/contract_job/job.py": ["check_draft"],
    "build/app/contract_job/review.py": ["open_review"],
    "build/app/contract_job/replay.py (listing 3.9: the listing only)":
        ["recorded_requests", "replay"],
    "build/app/client/agent_client.py":
        ["backoff", "contracts", "escalate", "fix", "http", "note_deprecations",
         "service_of", "sleep_ms"],
    _NOT_BUILT: ["created", "db", "from_request", "serialize", "sha256"],
}
for _where, _names in _WHERE.items():
    for _n in _names:
        globals()[_n] = _Placeholder(_n, _where)
