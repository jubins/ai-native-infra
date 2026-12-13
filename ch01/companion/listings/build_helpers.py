"""Names the listings import, so each listing file is valid Python on its own.

The listings show the chapter's code; the behaviour lives in ../build/.
Every name here is a placeholder that points to the module implementing it,
or says that the chapter 1 build does not implement it.
"""


class _Placeholder:
    def __init__(self, name, where):
        self.name, self.where = name, where

    def __call__(self, *args, **kwargs):
        raise NotImplementedError(f"{self.name}: see {self.where}")

    def __getattr__(self, attr):
        return _Placeholder(f"{self.name}.{attr}", self.where)


_NOT_BUILT = "the listing only; the chapter 1 build does not implement it"

_WHERE = {
    "build/app/common/model.py": ["ask_model"],
    "build/app/gateway/main.py, build/app/control_plane/routing.py and build/app/autoscaler/decide.py":
        ["describe"],
    "build/app/gateway/main.py": ["forward"],
    "build/app/common/table.py":
        ["RoutingTable", "routing_table", "publish", "next_version"],
    "build/app/control_plane/routing.py": ["valid"],
    "build/app/autoscaler/decide.py": ["ScaleDecision"],
    "build/app/ranker/loop.py": ["catalog", "sort"],
}
for _where, _names in _WHERE.items():
    for _n in _names:
        globals()[_n] = _Placeholder(_n, _where)
