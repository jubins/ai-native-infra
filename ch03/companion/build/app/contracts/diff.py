"""Classifying a contract change in code (section 3.4.1, Table 3.4).

spec_diff compares two OpenAPI documents and labels every change with one of
the classes in Table 3.4. No model is involved: the answer has to be exact.

    additive               new operation, new optional field or parameter,
                           new description, example or overlay text
    breaking_mappable      field renamed or unit (type) changed
    breaking_not_mappable  field or operation removed, meaning changed,
                           new required input, tighter constraint

A rename is detected when one property disappears and another appears in the
same object in the same change; that pair is what a mapping can cover.
"""
from dataclasses import asdict, dataclass, field

from . import spec as specs
from .overlay import TEXT_KEYS

ADDITIVE = "additive"
MAPPABLE = "breaking_mappable"
NOT_MAPPABLE = "breaking_not_mappable"
REQUIRED_BEFORE_PUBLISH = {          # Table 3.4, last column
    ADDITIVE: "Validation only (merge-step checks for text)",
    MAPPABLE: "A mapping, a replay run and human approval",
    NOT_MAPPABLE: "Human approval, a deprecation window and a new field name",
}


@dataclass
class Change:
    where: str
    what: str
    cls: str


@dataclass
class Diff:
    changes: list = field(default_factory=list)
    renames: list = field(default_factory=list)      # (object, old_name, new_name)
    old_version: str = ""

    def is_empty(self):
        return not self.changes

    def is_breaking(self):
        return any(c.cls != ADDITIVE for c in self.changes)

    def worst(self):
        order = [ADDITIVE, MAPPABLE, NOT_MAPPABLE]
        return max((c.cls for c in self.changes), key=order.index, default=None)

    def to_dict(self):
        return {"changes": [asdict(c) for c in self.changes],
                "renames": [list(r) for r in self.renames],
                "class": self.worst(), "is_breaking": self.is_breaking(),
                "old_version": self.old_version}


def _strip(node):
    if isinstance(node, dict):
        return {k: _strip(v) for k, v in node.items() if k not in TEXT_KEYS}
    if isinstance(node, list):
        return [_strip(v) for v in node]
    return node


def _types(schema):
    t = (schema or {}).get("type")
    return set(t) if isinstance(t, list) else ({t} if t else set())


def _compare_value_schema(where, old, new, out):
    """Compare two schemas for one field or parameter."""
    if _strip(old) == _strip(new):
        if old != new:
            out.changes.append(Change(where, "description or example text changed", ADDITIVE))
        return
    if _types(old) - {"null"} != _types(new) - {"null"} and _types(old) and _types(new):
        out.changes.append(Change(where, f"type {sorted(_types(old))} -> {sorted(_types(new))}"
                                  " (unit or type change)", MAPPABLE))
        return
    if "null" in _types(old) and "null" not in _types(new):
        out.changes.append(Change(where, "no longer nullable", NOT_MAPPABLE))
    old_enum, new_enum = set(map(str, old.get("enum") or [])), set(map(str, new.get("enum") or []))
    if old_enum - new_enum and new.get("enum") is not None:
        out.changes.append(Change(where, f"enum values removed: {sorted(old_enum - new_enum)}",
                                  NOT_MAPPABLE))
    elif new_enum - old_enum and old.get("enum") is not None:
        out.changes.append(Change(where, f"enum values added: {sorted(new_enum - old_enum)}",
                                  ADDITIVE))
    for key, tighter in (("minLength", 1), ("minimum", 1), ("maxLength", -1), ("maximum", -1)):
        a, b = old.get(key), new.get(key)
        if a != b:
            if b is not None and (a is None or (b - a) * tighter > 0):
                out.changes.append(Change(where, f"{key} {a} -> {b} (tighter)", NOT_MAPPABLE))
            else:
                out.changes.append(Change(where, f"{key} {a} -> {b} (looser)", ADDITIVE))
    if "properties" in old or "properties" in new:
        _compare_object(where, old, new, out)
    handled = {"type", "enum", "minLength", "minimum", "maxLength", "maximum",
               "properties", "required"}
    rest_old = _strip({k: v for k, v in old.items() if k not in handled})
    rest_new = _strip({k: v for k, v in new.items() if k not in handled})
    if rest_old != rest_new:
        out.changes.append(Change(where, "schema changed: " + ", ".join(
            sorted(k for k in set(rest_old) | set(rest_new)
                   if rest_old.get(k) != rest_new.get(k))), NOT_MAPPABLE))


def _compare_object(where, old, new, out):
    op, np_ = old.get("properties") or {}, new.get("properties") or {}
    oreq, nreq = set(old.get("required") or []), set(new.get("required") or [])
    removed = sorted(set(op) - set(np_))
    added = sorted(set(np_) - set(op))
    paired = []
    if len(removed) == len(added) and removed:
        paired = list(zip(removed, added))
    for old_name, new_name in paired:
        out.renames.append((where, old_name, new_name))
        out.changes.append(Change(f"{where}.{old_name}", f"renamed to {new_name}", MAPPABLE))
    if not paired:
        for name in removed:
            out.changes.append(Change(f"{where}.{name}", "field removed", NOT_MAPPABLE))
        for name in added:
            cls = NOT_MAPPABLE if name in nreq and where.startswith("request") else ADDITIVE
            out.changes.append(Change(f"{where}.{name}", "field added"
                                      + (" (required)" if name in nreq else ""), cls))
    for name in sorted(set(op) & set(np_)):
        _compare_value_schema(f"{where}.{name}", op[name], np_[name], out)
        if name in nreq and name not in oreq:
            out.changes.append(Change(f"{where}.{name}", "now required", NOT_MAPPABLE))


def _params(spec, path, method):
    return {(p["in"], p["name"]): p for p in specs.parameters(spec, path, method)}


def spec_diff(old, new):
    """Classify every difference between two contracts. `old` may be None."""
    old = old or {"openapi": "3.1.0", "paths": {}, "components": {}}
    out = Diff(old_version=str((old.get("info") or {}).get("version", "")))
    old_ops = {(p, m): op for p, m, op in specs.operations(old)}
    new_ops = {(p, m): op for p, m, op in specs.operations(new)}
    for key in sorted(set(old_ops) - set(new_ops)):
        out.changes.append(Change(f"{key[1].upper()} {key[0]}", "operation removed", NOT_MAPPABLE))
    for key in sorted(set(new_ops) - set(old_ops)):
        out.changes.append(Change(f"{key[1].upper()} {key[0]}", "operation added", ADDITIVE))
    for key in sorted(set(old_ops) & set(new_ops)):
        path, method = key
        where = f"{method.upper()} {path}"
        o, n = old_ops[key], new_ops[key]
        if any(o.get(k) != n.get(k) for k in TEXT_KEYS):
            out.changes.append(Change(where, "operation text changed", ADDITIVE))
        op_, np_ = _params(old, path, method), _params(new, path, method)
        gone, new_p = sorted(set(op_) - set(np_)), sorted(set(np_) - set(op_))
        if len(gone) == 1 and len(new_p) == 1 and gone[0][0] == new_p[0][0]:
            out.renames.append((where, gone[0][1], new_p[0][1]))
            out.changes.append(Change(f"{where} {gone[0][1]}", f"renamed to {new_p[0][1]}",
                                      MAPPABLE))
        else:
            for k in gone:
                out.changes.append(Change(f"{where} {k[1]}", "parameter removed", NOT_MAPPABLE))
            for k in new_p:
                req = bool(np_[k].get("required"))
                out.changes.append(Change(f"{where} {k[1]}", "parameter added"
                                          + (" (required)" if req else " (optional)"),
                                          NOT_MAPPABLE if req else ADDITIVE))
        for k in sorted(set(op_) & set(np_)):
            pw = f"{where} {k[1]}"
            if any(op_[k].get(t) != np_[k].get(t) for t in TEXT_KEYS):
                out.changes.append(Change(pw, "parameter text changed", ADDITIVE))
            if np_[k].get("required") and not op_[k].get("required"):
                out.changes.append(Change(pw, "now required", NOT_MAPPABLE))
            _compare_value_schema(pw, specs.deref(old, op_[k].get("schema", {})),
                                  specs.deref(new, np_[k].get("schema", {})), out)
    os_, ns_ = (old.get("components") or {}).get("schemas") or {}, \
        (new.get("components") or {}).get("schemas") or {}
    for name in sorted(set(os_) - set(ns_)):
        out.changes.append(Change(f"schema {name}", "schema removed", NOT_MAPPABLE))
    for name in sorted(set(ns_) - set(os_)):
        out.changes.append(Change(f"schema {name}", "schema added", ADDITIVE))
    for name in sorted(set(os_) & set(ns_)):
        _compare_value_schema(name, os_[name], ns_[name], out)
    return out
