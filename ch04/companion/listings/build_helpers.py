"""Names the listings import, so each listing file is valid Python on its own.

The listings show the chapter's code; the behaviour lives in ../build/.
Every name here is a placeholder that points to the module implementing it,
or says that the chapter 4 build does not implement it.
"""


class _Placeholder:
    def __init__(self, name, where):
        self.name, self.where = name, where

    def __call__(self, *args, **kwargs):
        raise NotImplementedError(f"{self.name}: see {self.where}")

    def __getattr__(self, attr):
        return _Placeholder(f"{self.name}.{attr}", self.where)


def route(rule):
    """Stands in for the gateway's route decorator."""
    return lambda handler: handler


_NOT_BUILT = "the listing only; the chapter 4 build does not implement it"

_WHERE = {
    "build/app/common/model.py": ["ask_model", "embed"],
    "build/app/gateway/routing.py":
        ["Clarify", "Fallback", "Route", "decision_cache", "match", "normalize",
         "cached_route"],
    "build/app/refresher/main.py":
        ["RouteTableProposal", "describe", "publish", "validate"],
    "build/app/gateway/main.py and build/app/refresher/main.py": ["audit"],
    "build/app/gateway/main.py": ["route_tables"],
    "build/app/gateway/policy.py": ["authenticate"],
    "build/app/gateway/mcp.py": ["bind_arguments", "mcp", "parallel", "respond"],
    "build/app/mcp_servers/framework.py": ["MCPServer"],
    _NOT_BUILT:
        ["Escalate", "a2a", "ask_customer", "backoff", "contracts", "now",
         "order_message", "sleep", "tasks"],
}
for _where, _names in _WHERE.items():
    for _n in _names:
        globals()[_n] = _Placeholder(_n, _where)
