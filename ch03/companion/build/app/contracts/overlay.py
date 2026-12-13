"""The merge step for overlays (section 3.3.2, Listing 3.4).

An overlay is an OpenAPI Initiative Overlay 1.0.0 document: a list of actions,
each with a JSONPath target and an update. The merge step applies the actions
to a copy of the source contract and rejects any action that could change what
the service accepts:

- an action that removes anything
- an update with a key other than description, summary or examples
- a target that matches nothing
- a merged result that differs from the source in anything but text
- a range or default written in text that does not match the schema
  ("1 to 50" against minimum and maximum, "2 to 200 characters" against
  minLength and maxLength, "Default 10" against default)

The source file is never edited.
"""
import copy
import re

TEXT_KEYS = {"description", "summary", "examples", "example"}


# ---------------------------------------------------------------- JSONPath

class JsonPathError(ValueError):
    pass


_TOKEN = re.compile(
    r"""\.(?P<name>[A-Za-z_][\w-]*)
      | \[\s*'(?P<sq>[^']*)'\s*\]
      | \[\s*"(?P<dq>[^"]*)"\s*\]
      | \[\s*(?P<idx>-?\d+)\s*\]
      | \[\s*\?\(\s*@\.(?P<fk>[\w-]+)\s*==\s*(?:'(?P<fsv>[^']*)'|"(?P<fdv>[^"]*)")\s*\)\s*\]
      | \[\s*\*\s*\]
    """, re.X)


def _steps(expr):
    if not expr.startswith("$"):
        raise JsonPathError(f"a target must start with $: {expr}")
    pos, steps = 1, []
    while pos < len(expr):
        m = _TOKEN.match(expr, pos)
        if not m:
            raise JsonPathError(f"unsupported JSONPath near {expr[pos:]!r}")
        if m.group("name") is not None:
            steps.append(("key", m.group("name")))
        elif m.group("sq") is not None or m.group("dq") is not None:
            steps.append(("key", m.group("sq") if m.group("sq") is not None else m.group("dq")))
        elif m.group("idx") is not None:
            steps.append(("idx", int(m.group("idx"))))
        elif m.group("fk") is not None:
            val = m.group("fsv") if m.group("fsv") is not None else m.group("fdv")
            steps.append(("filter", (m.group("fk"), val)))
        else:
            steps.append(("all", None))
        pos = m.end()
    return steps


def select(doc, expr):
    """Every node the expression matches. Supports the subset overlays use."""
    nodes = [doc]
    for kind, arg in _steps(expr):
        nxt = []
        for node in nodes:
            if kind == "key" and isinstance(node, dict) and arg in node:
                nxt.append(node[arg])
            elif kind == "idx" and isinstance(node, list) and -len(node) <= arg < len(node):
                nxt.append(node[arg])
            elif kind == "all":
                nxt.extend(node.values() if isinstance(node, dict) else
                           node if isinstance(node, list) else [])
            elif kind == "filter":
                items = node if isinstance(node, list) else (
                    node.values() if isinstance(node, dict) else [])
                nxt.extend(i for i in items if isinstance(i, dict)
                           and str(i.get(arg[0])) == arg[1])
        nodes = nxt
    return nodes


# ---------------------------------------------------------------- checks

def _strip_text(node):
    if isinstance(node, dict):
        return {k: _strip_text(v) for k, v in node.items() if k not in TEXT_KEYS}
    if isinstance(node, list):
        return [_strip_text(v) for v in node]
    return node


def _schema_of(node):
    """The schema that a described node constrains: a parameter's, or its own."""
    if "schema" in node and isinstance(node["schema"], dict):
        return node["schema"]
    if "type" in node or "minimum" in node or "minLength" in node:
        return node
    return None


def constraint_mismatches(text, schema, where):
    """Compare numbers written in a description with the schema beside it."""
    problems = []
    if not text or not schema:
        return problems
    for m in re.finditer(r"(-?\d+)\s+to\s+(-?\d+)(\s+characters)?", text):
        lo, hi, chars = int(m.group(1)), int(m.group(2)), bool(m.group(3))
        keys = ("minLength", "maxLength") if chars or "minLength" in schema else (
            "minimum", "maximum")
        if schema.get(keys[0]) != lo or schema.get(keys[1]) != hi:
            problems.append(f"{where}: text says {lo} to {hi} but the schema has "
                            f"{keys[0]}={schema.get(keys[0])}, {keys[1]}={schema.get(keys[1])}")
    m = re.search(r"[Dd]efault (?:is )?(-?\d+)", text)
    if m and schema.get("default") != int(m.group(1)):
        problems.append(f"{where}: text says default {m.group(1)} but the schema has "
                        f"default={schema.get('default')}")
    return problems


def apply_overlay(source, overlay):
    """Return (merged, errors). The merged contract is only usable if errors is empty."""
    errors = []
    if not isinstance(overlay, dict) or not str(overlay.get("overlay", "")).startswith("1."):
        return source, ["not an Overlay 1.x document"]
    merged = copy.deepcopy(source)
    touched = []
    for i, action in enumerate(overlay.get("actions") or []):
        target = action.get("target", "")
        label = f"action {i} ({target})"
        if action.get("remove"):
            errors.append(f"{label}: removes content; overlays may only change text")
            continue
        update = action.get("update")
        if not isinstance(update, dict):
            errors.append(f"{label}: update must be an object")
            continue
        bad = sorted(set(update) - TEXT_KEYS)
        if bad:
            errors.append(f"{label}: touches {', '.join(bad)}; only text may change")
            continue
        try:
            nodes = select(merged, target)
        except JsonPathError as exc:
            errors.append(f"{label}: {exc}")
            continue
        nodes = [n for n in nodes if isinstance(n, dict)]
        if not nodes:
            errors.append(f"{label}: target matches nothing in the contract")
            continue
        for node in nodes:
            node.update(copy.deepcopy(update))
            touched.append((label, node))
    if _strip_text(merged) != _strip_text(source):
        errors.append("the merged contract differs from the source in more than text")
    for label, node in touched:
        errors.extend(constraint_mismatches(node.get("description", ""), _schema_of(node), label))
    return merged, errors
