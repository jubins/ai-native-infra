"""Checking a request against a contract (Listing 3.1 #B).

Everything here reads the schema only. Validators are compiled once, when a
bundle loads, so a request costs a regex match and a jsonschema check.
Each problem carries the field and a hint, which become the shared error body.
"""
import json
from dataclasses import dataclass
from datetime import datetime

from jsonschema import Draft202012Validator, FormatChecker

from . import spec as specs

FORMATS = FormatChecker(formats=())


@FORMATS.checks("date-time", raises=ValueError)
def _is_datetime(value):
    if not isinstance(value, str):
        return True
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("no offset")
    return True


@dataclass
class Problem:
    field: str
    error_code: str
    message: str
    hint: str


@dataclass
class Operation:
    path: str
    method: str
    operation_id: str
    regex: object
    params: list          # (name, location, required, schema, validator)
    body_validator: object
    body_required: bool


def compile_contract(spec):
    """Compile every operation. Raises ValueError if the document cannot be used."""
    if not isinstance(spec, dict) or not str(spec.get("openapi", "")).startswith("3.1"):
        raise ValueError("not an OpenAPI 3.1 document")
    ops = []
    for path, method, op in specs.operations(spec):
        params = []
        for p in specs.parameters(spec, path, method):
            if p["in"] not in ("query", "path"):
                continue
            schema = specs.deref(spec, p.get("schema", {}))
            Draft202012Validator.check_schema(schema)
            params.append((p["name"], p["in"], bool(p.get("required") or p["in"] == "path"),
                           schema, Draft202012Validator(schema, format_checker=FORMATS)))
        body_validator, body_required = None, False
        rb = op.get("requestBody")
        if rb:
            rb = specs.resolve(spec, rb)
            body_required = bool(rb.get("required"))
            media = (rb.get("content") or {}).get("application/json")
            if media and "schema" in media:
                schema = specs.deref(spec, media["schema"])
                Draft202012Validator.check_schema(schema)
                body_validator = Draft202012Validator(schema, format_checker=FORMATS)
        ops.append(Operation(path, method, op.get("operationId", f"{method} {path}"),
                             specs.path_regex(path), params, body_validator, body_required))
    if not ops:
        raise ValueError("the contract has no operations")
    return ops


def find_operation(ops, method, path):
    for op in ops:
        if op.method == method.lower():
            m = op.regex.match(path)
            if m:
                return op, m.groupdict()
    return None, None


def _coerce(raw, schema):
    types = schema.get("type")
    types = types if isinstance(types, list) else [types]
    if "integer" in types:
        try:
            return int(raw)
        except ValueError:
            pass
    if "number" in types:
        try:
            return float(raw)
        except ValueError:
            pass
    if "boolean" in types and raw in ("true", "false"):
        return raw == "true"
    return raw


def _problem(field, error, schema):
    """Turn one jsonschema error into an error code, a message and a hint."""
    v, arg = error.validator, error.validator_value
    if v == "minLength":
        return Problem(field, "VALUE_TOO_SHORT", f"{field} is shorter than {arg} characters.",
                       f"Send at least {arg} characters in {field}.")
    if v == "maxLength":
        return Problem(field, "VALUE_TOO_LONG", f"{field} is longer than {arg} characters.",
                       f"Send at most {arg} characters in {field}.")
    if v == "enum":
        return Problem(field, "INVALID_ENUM_VALUE", f"{field} is not one of the allowed values.",
                       "Use one of: " + ", ".join(map(str, arg)) + ".")
    if v in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
        lo, hi = schema.get("minimum"), schema.get("maximum")
        rng = f"{lo} to {hi}" if lo is not None and hi is not None else f"{v} {arg}"
        return Problem(field, "OUT_OF_RANGE", f"{field} is out of range.",
                       f"Use a value from {rng}.")
    if v == "format" and arg == "date-time":
        return Problem(field, "INVALID_DATE_FORMAT",
                       f"{field} must be ISO 8601 with an offset.",
                       "Use the format 2026-05-15T08:55:00Z.")
    if v == "type":
        return Problem(field, "INVALID_TYPE", f"{field} must be of type {arg}.",
                       f"Send {field} as {arg}.")
    if v == "required":
        missing = error.message.split("'")[1] if "'" in error.message else field
        name = f"{field}.{missing}" if field != "body" else missing
        return Problem(name, "MISSING_FIELD", f"{name} is required.", f"Include {name}.")
    if v == "pattern":
        return Problem(field, "INVALID_FORMAT", f"{field} does not match the required pattern.",
                       f"Match the pattern {arg}.")
    return Problem(field, "INVALID_VALUE", f"{field} is not valid: {error.message}",
                   "Check the contract at /openapi.json for this field.")


def validate(ops, method, path, query, body_bytes):
    """Return a list of Problems for one request. An empty list means valid.

    `query` maps each name to its list of values.
    """
    op, path_args = find_operation(ops, method, path)
    if op is None:
        return [Problem("path", "UNKNOWN_OPERATION",
                        f"{method.upper()} {path} is not in the published contract.",
                        "Read /openapi.json for the operations this service offers.")]
    problems = []
    for name, where, required, schema, validator in op.params:
        if where == "path":
            raw = path_args.get(name)
        else:
            values = query.get(name) or []
            raw = values[0] if values else None
        if raw is None:
            if required:
                problems.append(Problem(name, "MISSING_PARAMETER", f"{name} is required.",
                                        f"Add the {where} parameter {name}."))
            continue
        value = _coerce(raw, schema)
        err = next(iter(sorted(validator.iter_errors(value), key=lambda e: e.path)), None)
        if err is not None:
            problems.append(_problem(name, err, schema))
    if op.body_validator is not None:
        if not body_bytes:
            if op.body_required:
                problems.append(Problem("body", "MISSING_FIELD", "A JSON body is required.",
                                        "Send a JSON object as the request body."))
        else:
            try:
                body = json.loads(body_bytes)
            except ValueError:
                problems.append(Problem("body", "INVALID_JSON", "The body is not valid JSON.",
                                        "Send a JSON object as the request body."))
            else:
                for err in sorted(op.body_validator.iter_errors(body), key=lambda e: list(e.path)):
                    field = ".".join(str(p) for p in err.path) or "body"
                    problems.append(_problem(field, err, err.schema
                                             if isinstance(err.schema, dict) else {}))
    return problems
