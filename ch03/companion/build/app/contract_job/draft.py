"""What the contract job asks the model for (section 3.4.2).

ContractChangeDraft is the fixed schema the answer must fit: a field mapping
(or null when nothing was renamed), an overlay with agent-facing text, and a
changelog entry a program can parse. describe_change builds the prompt.
fake_draft is the deterministic answer the fake provider gives in CI.
"""
import json
import re
from dataclasses import dataclass

from contracts import spec as specs

ContractChangeDraft = {
    "type": "object",
    "required": ["mapping", "overlay", "changelog"],
    "properties": {
        "mapping": {
            "type": ["object", "null"],
            "required": ["service", "from_version", "to_version", "fields"],
            "properties": {
                "service": {"type": "string"},
                "from_version": {"type": "string"},
                "to_version": {"type": "string"},
                "fields": {"type": "array", "minItems": 1, "items": {
                    "type": "object", "required": ["from", "to", "forward", "reverse"],
                    "properties": {"from": {"type": "string"}, "to": {"type": "string"},
                                   "forward": {"type": "string"},
                                   "reverse": {"type": "string"}}}},
            },
        },
        "overlay": {
            "type": "object",
            "required": ["overlay", "info", "actions"],
            "properties": {
                "overlay": {"type": "string"},
                "info": {"type": "object"},
                "actions": {"type": "array", "items": {
                    "type": "object", "required": ["target", "update"],
                    "properties": {"target": {"type": "string"},
                                   "update": {"type": "object"}}}},
            },
        },
        "changelog": {
            "type": "object",
            "required": ["version", "released", "changes"],
            "properties": {
                "version": {"type": "string"},
                "released": {"type": "string"},
                "changes": {"type": "array", "items": {
                    "type": "object", "required": ["kind", "path"],
                    "properties": {"kind": {"type": "string"}, "path": {"type": "string"}}}},
            },
        },
    },
}


@dataclass
class Draft:
    mapping: dict
    overlay: dict
    changelog: dict

    @classmethod
    def from_answer(cls, answer):
        return cls(answer.get("mapping"), answer["overlay"], answer["changelog"])

    def to_dict(self):
        return {"mapping": self.mapping, "overlay": self.overlay, "changelog": self.changelog}


SYSTEM = """You draft contract changes for an e-commerce platform's API.
Write agent-facing text for an OpenAPI 3.1 contract as an OpenAPI Overlay 1.0.0
document. Every operation, parameter and field description answers three
questions: what it is, when to use it, and what it does NOT cover, naming the
operation to use instead. Updates may set only description, summary or
examples. Never change a type, a required flag or a path. Any number written in
text must match the schema exactly: for a string length write "N to M
characters" using minLength and maxLength; for a number write "N to M" using
minimum and maximum. Target nodes with JSONPath, for example
$.paths['/catalog/search'].get or
$.paths['/catalog/search'].get.parameters[?(@.name=='q')].
If the diff renames a field or changes its unit, draft a mapping whose
transforms use only `value`, numbers, + - * / and round(); otherwise set
mapping to null. The changelog entry lists each change with kind (added,
changed, deprecated or removed) and path."""


def describe_change(diff, old_spec, new_spec, service):
    """The prompt: the classified diff, then the new contract."""
    return (f"Service: {service}\n"
            f"New contract version: {new_spec.get('info', {}).get('version')}\n"
            f"Previous contract version: {(old_spec or {}).get('info', {}).get('version')}\n\n"
            "Classified diff (computed by code; do not reclassify):\n"
            + json.dumps(diff.to_dict(), indent=1)
            + "\n\nNew contract:\n" + json.dumps(new_spec, indent=1))


# ---------------------------------------------------------------- fake answer

def _range_text(schema):
    if schema.get("minLength") is not None and schema.get("maxLength") is not None:
        return f" {schema['minLength']} to {schema['maxLength']} characters."
    if schema.get("minimum") is not None and schema.get("maximum") is not None:
        return f" {schema['minimum']} to {schema['maximum']}."
    return ""


def fake_draft(new_spec, diff, service, released):
    """Deterministic draft: one description per undocumented parameter, a mapping
    for each detected rename, and a changelog entry listing the changes."""
    actions = []
    for path, method, op in specs.operations(new_spec):
        for p in op.get("parameters") or []:
            p = specs.resolve(new_spec, p)
            if p.get("description"):
                continue
            schema = specs.deref(new_spec, p.get("schema", {}))
            actions.append({
                "target": f"$.paths['{path}'].{method}.parameters[?(@.name=='{p['name']}')]",
                "update": {"description":
                           f"The {p['name'].replace('_', ' ')} for {op.get('operationId')}."
                           + _range_text(schema)
                           + " Does NOT accept other parameters' values."}})
    mapping = None
    if diff.renames:
        mapping = {"service": service,
                   "from_version": str((diff.old_version or "")),
                   "to_version": str(new_spec.get("info", {}).get("version", "")),
                   "fields": [{"from": old, "to": new, "forward": "value", "reverse": "value"}
                              for _, old, new in diff.renames]}
    kinds = {"operation added": "added", "schema added": "added", "field added": "added",
             "parameter added (optional)": "added"}
    changes = [{"kind": kinds.get(c.what, "removed" if "removed" in c.what else "changed"),
                "path": re.sub(r"\s+", " ", c.where)} for c in diff.changes]
    return {"mapping": mapping,
            "overlay": {"overlay": "1.0.0",
                        "info": {"title": f"{service} agent descriptions",
                                 "version": str(new_spec.get("info", {}).get("version", ""))},
                        "actions": actions},
            "changelog": {"version": str(new_spec.get("info", {}).get("version", "")),
                          "released": released, "changes": changes}}
