"""Listing 3.8: an agent client that reads the contract and acts on structured errors.

    def call(operation, args, key = None):
        spec = contracts.get(service_of(operation))                 #A
        request = spec.build(operation, args, idempotency_key = key)
        for attempt in range(3):
            response = http.send(request)
            if response.ok:
                note_deprecations(response.headers)                 #B
                return response.body
            err = response.error
            if err.type == "validation_error" and attempt == 0:
                request = spec.build(operation, fix(args, err.field, err.hint))  #C
            elif err.retryable:
                sleep_ms(err.retry_after_ms or backoff(attempt))
            else:
                return escalate(operation, err)                     #D
        return escalate(operation, "retries_exhausted")

The model decides which operation to call and with which arguments; here the
caller passes those in. fix() is the one place this client may ask a model,
and it has a deterministic fallback. The number of attempts, the single
self-correction and when to stop are fixed in code.
"""
import os
import time
from dataclasses import dataclass, field

import httpx

from common import config
from common.model import ask_model

SERVICES = [s for s in os.getenv("AGENT_SERVICES", "catalog").split(",") if s]


@dataclass
class Request:
    method: str
    url: str
    params: dict = field(default_factory=dict)
    json: object = None
    headers: dict = field(default_factory=dict)


@dataclass
class ErrorInfo:
    type: str
    error_code: str = ""
    field: str = None
    hint: str = None
    retryable: bool = False
    retry_after_ms: int = None


@dataclass
class Response:
    status: int
    body: object
    headers: dict

    @property
    def ok(self):
        return 200 <= self.status < 300

    @property
    def error(self):
        b = self.body if isinstance(self.body, dict) else {}
        return ErrorInfo(b.get("type", "server_error"), b.get("error_code", ""), b.get("field"),
                         b.get("hint"), bool(b.get("retryable", self.status >= 500)),
                         b.get("retry_after_ms"))


class Http:
    def __init__(self, base=None):
        self.base = (base or config.GATEWAY_URL).rstrip("/")

    def get(self, path):
        r = httpx.get(self.base + path, timeout=10)
        return Response(r.status_code, r.json(), dict(r.headers))

    def send(self, request):
        r = httpx.request(request.method, self.base + request.url, params=request.params,
                          json=request.json, headers=request.headers, timeout=10)
        try:
            body = r.json()
        except ValueError:
            body = None
        return Response(r.status_code, body, {k.lower(): v for k, v in r.headers.items()})


class Spec:
    def __init__(self, document, version):
        self.document = document
        self.version = version
        self.ops = {}
        for path, item in (document.get("paths") or {}).items():
            for method, op in item.items():
                if isinstance(op, dict) and "operationId" in op:
                    self.ops[op["operationId"]] = (method.upper(), path, op)

    def build(self, operation, args, idempotency_key=None):
        method, path, op = self.ops[operation]
        args = dict(args)
        params = {}
        for p in op.get("parameters") or []:
            if p.get("in") == "path" and p["name"] in args:
                path = path.replace("{" + p["name"] + "}", str(args.pop(p["name"])))
            elif p.get("in") == "query" and p["name"] in args:
                params[p["name"]] = args.pop(p["name"])
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        body = args if (args and method != "GET") else None
        return Request(method, path, params, body, headers)


class ContractCache:
    """Contracts cached by version (#A). A newer X-Contract-Version triggers a refetch."""

    def __init__(self, http):
        self.http = http
        self._specs = {}

    def get(self, service):
        if service not in self._specs:
            r = self.http.get(f"/{service}/openapi.json")
            self._specs[service] = Spec(r.body, r.headers.get("x-contract-version", ""))
        return self._specs[service]

    def observe(self, service, headers):
        seen = headers.get("x-contract-version", "")
        cached = self._specs.get(service)
        if cached and seen and seen != cached.version:
            del self._specs[service]


def deterministic_fix(args, field_name, hint, goal=None):
    """Fallback when no model answers: put the caller's own words in the named field."""
    fixed = dict(args)
    if goal and field_name in fixed:
        fixed[field_name] = goal
    return fixed


FIX_SCHEMA = {"type": "object", "required": ["args"], "properties": {"args": {"type": "object"}}}


def model_fix(operation, goal):
    def fix(args, field_name, hint):
        fallback = deterministic_fix(args, field_name, hint, goal)
        answer = ask_model(
            f"Goal: {goal}\nOperation: {operation}\nArguments sent: {args}\n"
            f"The service rejected field {field_name}. Hint: {hint}\n"
            "Return corrected arguments that serve the goal and follow the hint.",
            schema=FIX_SCHEMA, timeout=30, fallback={"args": fallback}, job="agent_fix",
            fake=lambda _p: {"args": fallback})
        return answer["args"]
    return fix


def backoff(attempt):
    return 200 * (2 ** attempt)


class Client:
    def __init__(self, http=None, fix=None, sleep_ms=None, log=print):
        self.http = http or Http()
        self.contracts = ContractCache(self.http)
        self.fix = fix or (lambda args, f, h: deterministic_fix(args, f, h))
        self.sleep_ms = sleep_ms or (lambda ms: time.sleep(ms / 1000))
        self.log = log
        self.deprecations = []

    def service_of(self, operation):
        for service in SERVICES:
            if operation in self.contracts.get(service).ops:
                return service
        raise KeyError(f"no published contract offers {operation}")

    def note_deprecations(self, headers):
        """#B: kept for the agent's next plan, so it switches fields early."""
        found = {k: headers[k] for k in ("deprecation", "sunset") if k in headers}
        link = headers.get("link", "")
        if 'rel="deprecation"' in link:
            found["link"] = link
        if found:
            self.deprecations.append(found)
            self.log(f"  deprecation noted: {found}")

    def escalate(self, operation, err):
        reason = err if isinstance(err, str) else f"{err.type}:{err.error_code}"
        self.log(f"  escalate {operation}: {reason}")
        return {"escalated": True, "operation": operation, "reason": reason}

    def call(self, operation, args, key=None):
        service = self.service_of(operation)
        spec = self.contracts.get(service)                                   # A
        request = spec.build(operation, args, idempotency_key=key)
        for attempt in range(3):
            response = self.http.send(request)
            self.contracts.observe(service, response.headers)
            self.log(f"  attempt {attempt + 1}: {request.method} {request.url} "
                     f"{request.params or ''} -> {response.status}")
            if response.ok:
                self.note_deprecations(response.headers)                     # B
                return response.body
            err = response.error
            if err.type == "validation_error" and attempt == 0:
                args = self.fix(args, err.field, err.hint)                   # C: once only
                self.log(f"  fix {err.field} after hint {err.hint!r}: {args}")
                request = spec.build(operation, args, idempotency_key=key)
            elif err.retryable:
                self.sleep_ms(err.retry_after_ms or backoff(attempt))
            else:
                return self.escalate(operation, err)                         # D
        return self.escalate(operation, "retries_exhausted")
