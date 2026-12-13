"""Reading an OpenAPI 3.1 document: loading, $ref lookup and operation lookup."""
import copy
import re
from pathlib import Path

import yaml

METHODS = ("get", "put", "post", "delete", "patch")


def load(path):
    with Path(path).open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def resolve(spec, node):
    """Follow a local $ref ("#/components/...") until a plain node remains."""
    seen = 0
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            raise ValueError(f"only local $ref values are supported: {ref}")
        target = spec
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                raise ValueError(f"$ref {ref} does not resolve")
            target = target[part]
        node = target
        seen += 1
        if seen > 32:
            raise ValueError(f"$ref loop at {ref}")
    return node


def deref(spec, node, depth=0):
    """A copy of `node` with every local $ref replaced, for schema validation."""
    if depth > 40:
        raise ValueError("schema nesting too deep")
    node = resolve(spec, node)
    if isinstance(node, dict):
        return {k: deref(spec, v, depth + 1) for k, v in node.items()}
    if isinstance(node, list):
        return [deref(spec, v, depth + 1) for v in node]
    return copy.deepcopy(node)


def operations(spec):
    """Yield (path, method, operation) for every operation in the document."""
    for path, item in (spec.get("paths") or {}).items():
        for method in METHODS:
            if method in item:
                yield path, method, item[method]


def path_regex(template):
    parts = re.split(r"(\{[^}]+\})", template)
    out = ""
    for part in parts:
        if part.startswith("{") and part.endswith("}"):
            out += f"(?P<{part[1:-1]}>[^/]+)"
        else:
            out += re.escape(part)
    return re.compile("^" + out + "$")


def parameters(spec, path, method):
    """Path-level and operation-level parameters, resolved, operation ones winning."""
    item = spec["paths"][path]
    merged = {}
    for p in (item.get("parameters") or []) + (item[method].get("parameters") or []):
        p = resolve(spec, p)
        merged[(p["in"], p["name"])] = p
    return list(merged.values())
