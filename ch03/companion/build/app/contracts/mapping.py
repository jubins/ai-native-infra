"""Published field mappings between contract versions (section 3.2.2, Listing 3.2).

A mapping renames fields and applies a transform from a small set of
arithmetic operations. The transform is parsed into an AST and only these
nodes are allowed: numbers, the name `value`, + - * /, unary minus and
round(). Anything else is rejected when the bundle loads, so the gateway
never runs arbitrary code.
"""
import ast
from dataclasses import dataclass

_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)


class MappingError(ValueError):
    pass


def compile_transform(expr):
    try:
        tree = ast.parse(str(expr), mode="eval")
    except SyntaxError as exc:
        raise MappingError(f"cannot parse transform {expr!r}") from exc

    def check(node):
        if isinstance(node, ast.Expression):
            return check(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                and not isinstance(node.value, bool):
            return
        if isinstance(node, ast.Name) and node.id == "value":
            return
        if isinstance(node, ast.BinOp) and isinstance(node.op, _ALLOWED_BINOPS):
            check(node.left)
            check(node.right)
            return
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            check(node.operand)
            return
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "round" and not node.keywords and 1 <= len(node.args) <= 2:
            for a in node.args:
                check(a)
            return
        raise MappingError(f"transform {expr!r} uses {type(node).__name__}, which is not allowed")

    check(tree)
    return tree


def run_transform(tree, value):
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return value
        if isinstance(node, ast.UnaryOp):
            return -ev(node.operand)
        if isinstance(node, ast.Call):
            return round(*[ev(a) for a in node.args])
        left, right = ev(node.left), ev(node.right)
        op = node.op
        if isinstance(op, ast.Add):
            return left + right
        if isinstance(op, ast.Sub):
            return left - right
        if isinstance(op, ast.Mult):
            return left * right
        return left / right
    return ev(tree)


@dataclass
class FieldMap:
    source: str            # the old name (from)
    target: str            # the new name (to)
    forward: object
    reverse: object


@dataclass
class Mapping:
    service: str
    from_version: str
    to_version: str
    fields: list
    tested_with: str = ""

    @classmethod
    def from_dict(cls, data):
        data = data.get("mapping", data)
        fields = []
        for f in data.get("fields") or []:
            fields.append(FieldMap(f["from"], f["to"], compile_transform(f.get("forward", "value")),
                                   compile_transform(f.get("reverse", "value"))))
        if not fields:
            raise MappingError("a mapping needs at least one field")
        return cls(data["service"], str(data["from_version"]), str(data["to_version"]),
                   fields, str(data.get("tested_with", "")))

    def matches_request(self, body):
        return isinstance(body, dict) and any(f.source in body for f in self.fields)

    def forward(self, body):
        """Rewrite an old request body to the new field names."""
        if not isinstance(body, dict):
            return body
        out = dict(body)
        for f in self.fields:
            if f.source in out:
                out[f.target] = run_transform(f.forward, out.pop(f.source))
        return out

    def reverse(self, body):
        """Rewrite a new response body back to the old field names."""
        if isinstance(body, list):
            return [self.reverse(b) for b in body]
        if not isinstance(body, dict):
            return body
        out = dict(body)
        for f in self.fields:
            if f.target in out:
                out[f.source] = run_transform(f.reverse, out.pop(f.target))
        return out
