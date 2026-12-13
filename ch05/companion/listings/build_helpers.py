"""Names the listings import, so each listing file is valid Python on its own.

The listings show the chapter's code; the behaviour lives in ../build/.
Every name here is a placeholder that points to the module implementing it,
or says that the chapter 5 build does not implement it.
"""


class _Placeholder:
    def __init__(self, name, where):
        self.name, self.where = name, where

    def __call__(self, *args, **kwargs):
        raise NotImplementedError(f"{self.name}: see {self.where}")

    def __getattr__(self, attr):
        return _Placeholder(f"{self.name}.{attr}", self.where)


_NOT_BUILT = "the listing only; the chapter 5 build does not implement it"

_WHERE = {
    "build/app/common/model.py": ["embed"],
    "build/app/router/routing.py":
        ["Derived", "Nothing", "Retry", "cache", "derive", "enrich", "normalize",
         "set_priority", "urgent_share"],
    "build/app/common/table.py": ["route_tables"],
    "build/app/common/bus.py": ["consumer", "kafka", "producer"],
    "build/app/router/main.py": ["audit", "model_work"],
    "build/app/agent/main.py": ["agent", "handled", "mcp"],
}
for _where, _names in _WHERE.items():
    for _n in _names:
        globals()[_n] = _Placeholder(_n, _where)
