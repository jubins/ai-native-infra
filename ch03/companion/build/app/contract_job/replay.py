"""Replay: checks a drafted mapping against recorded traffic (section 3.4.3).

Each recorded request (personal data already removed by the gateway) goes
through the mapping and to the new service version; the response goes back
through the mapping in reverse and is compared with what the old version
returned. The mapping passes only if every replayed request produces an
equivalent response.

In this dev stack the "new service version in a test environment" is the
service URL in REPLAY_TARGET_URL (default: the running service), and only
requests whose body carries a mapped field are replayed.
"""
import json
from dataclasses import asdict, dataclass, field

import httpx

from common import config, db
from contracts.mapping import Mapping

VOLATILE = {"score", "confidence", "created_at", "updated_at", "id"}


@dataclass
class ReplayReport:
    skipped: bool = False
    reason: str = ""
    replayed: int = 0
    passed: int = 0
    failures: list = field(default_factory=list)

    @property
    def ok(self):
        return self.skipped or (self.replayed > 0 and self.passed == self.replayed)

    def to_dict(self):
        return {**asdict(self), "ok": self.ok}


def recorded_requests(service, days=None):
    return db.query("SELECT method, path, query, body, status, response FROM recorded_requests"
                    " WHERE service = %s AND at > now() - make_interval(days => %s)"
                    " ORDER BY id", (service, days or config.REPLAY_DAYS))


def equivalent(a, b):
    """Equal after dropping fields whose values legitimately change between calls."""
    def norm(v):
        if isinstance(v, dict):
            return {k: norm(x) for k, x in v.items() if k not in VOLATILE}
        if isinstance(v, list):
            return [norm(x) for x in v]
        return v
    return norm(a) == norm(b)


def http_sender(service):
    base = config.REPLAY_TARGET_URL or next(
        url for prefix, url in config.ROUTES.items() if prefix.strip("/") == service)

    def send(method, path, query, body):
        r = httpx.request(method, base + path, params=query or None,
                          content=json.dumps(body).encode() if body is not None else None,
                          headers={"content-type": "application/json"}, timeout=10)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None
    return send


def replay(mapping, requests, send=None):
    if not mapping:
        return ReplayReport(skipped=True, reason="no mapping in the draft")
    m = Mapping.from_dict(mapping)
    send = send or http_sender(m.service)
    report = ReplayReport()
    for req in requests:
        if not m.matches_request(req["body"]):
            continue
        report.replayed += 1
        status, body = send(req["method"], req["path"], req["query"], m.forward(req["body"]))
        body = m.reverse(body)
        if status == req["status"] and equivalent(body, req["response"]):
            report.passed += 1
        elif len(report.failures) < 10:
            report.failures.append({"path": req["path"], "expected_status": req["status"],
                                    "status": status})
    if report.replayed == 0:
        report.reason = "no recorded request uses a mapped field"
    return report
