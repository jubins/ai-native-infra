"""TriageDecision: the fixed shape of the worker's answer (section 2.2.1).

try_validate_json() returns None for an invalid answer instead of raising,
because an invalid answer is a normal outcome with a known path (Listing 2.5 #B).
"""
import json

SEVERITIES = ("SEV1", "SEV2", "SEV3", "SEV4")
CATEGORIES = ("db_pool_exhausted", "payment_timeout", "upstream_timeout",
              "auth_failure", "disk_full", "other")

JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "severity": {"type": "string", "enum": list(SEVERITIES)},
        "service": {"type": "string", "maxLength": 40},
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "summary": {"type": "string", "maxLength": 200},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "similar_incidents": {"type": "array", "items": {"type": "integer"}, "maxItems": 3},
    },
    "required": ["severity", "service", "category", "summary", "confidence"],
}


class Schema:
    def __init__(self, name, json_schema, check):
        self.name = name
        self.json_schema = json_schema
        self._check = check

    def describe(self):
        return f"{self.name} JSON Schema: " + json.dumps(self.json_schema)

    def try_validate_json(self, text):
        data = _first_json_object(text or "")
        if data is None:
            return None
        return self._check(data)


def _first_json_object(text):
    start = text.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        value = json.loads(text[start:i + 1])
                        return value if isinstance(value, dict) else None
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    return None


def _check_triage(d):
    try:
        severity, service, category = d["severity"], d["service"], d["category"]
        summary, confidence = d["summary"], d["confidence"]
    except KeyError:
        return None
    if severity not in SEVERITIES or category not in CATEGORIES:
        return None
    if not isinstance(service, str) or not service or len(service) > 40:
        return None
    if not isinstance(summary, str) or not summary or len(summary) > 200:
        return None
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return None
    if not 0 <= confidence <= 1:
        return None
    similar = d.get("similar_incidents", [])
    if not isinstance(similar, list) or len(similar) > 3:
        return None
    if not all(isinstance(x, int) and not isinstance(x, bool) for x in similar):
        return None
    return {"severity": severity, "service": service, "category": category,
            "summary": summary, "confidence": float(confidence),
            "similar_incidents": similar}


TriageDecision = Schema("TriageDecision", JSON_SCHEMA, _check_triage)


def _check_incident_search(d):
    ids = d.get("incident_ids")
    if not isinstance(ids, list) or not all(isinstance(x, int) for x in ids):
        return None
    return {"incident_ids": ids[:3], "notes": str(d.get("notes", ""))[:400]}


IncidentSearchResult = Schema(
    "IncidentSearchResult",
    {"type": "object", "properties": {
        "incident_ids": {"type": "array", "items": {"type": "integer"}, "maxItems": 3},
        "notes": {"type": "string"}}, "required": ["incident_ids"]},
    _check_incident_search,
)
