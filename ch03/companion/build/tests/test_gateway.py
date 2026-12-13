"""The gateway handler (Listing 3.1), bundle loading and the no-model rule."""
import ast
import asyncio
import os
import subprocess
import sys

import httpx
from conftest import BUILD, fixture

from contracts.bundle import Bundle, BundleStore, Message
from gateway import handler


class Store:
    def __init__(self, bundle):
        self.bundle = bundle

    def current(self):
        return self.bundle


def catalog_bundle(catalog_spec, version=1):
    return Bundle(version, {"catalog": {"merged": catalog_spec}})


def run(coro):
    return asyncio.run(coro)


def test_invalid_request_never_reaches_the_service(catalog_spec):
    calls = []

    async def forward(req, service):
        calls.append(req)
        return Message(status=200, body={})
    resp = run(handler.handle(Message(method="GET", path="/catalog/search", query={"q": ["a"]}),
                              forward, Store(catalog_bundle(catalog_spec))))
    assert calls == []
    assert resp.status == 422 and resp.rejected
    assert resp.body["type"] == "validation_error" and resp.body["field"] == "q"
    assert resp.body["retryable"] is False and "2 characters" in resp.body["hint"]


def test_valid_request_is_forwarded_with_the_bundle_version(catalog_spec):
    async def forward(req, service):
        assert service == "catalog"
        return Message(status=200, body={"results": [], "decision": {}})
    resp = run(handler.handle(Message(method="GET", path="/catalog/search",
                                      query={"q": ["wool jacket"]}),
                              forward, Store(catalog_bundle(catalog_spec, 7))))
    assert resp.status == 200 and resp.headers["X-Contract-Version"] == "7"


def test_old_field_is_translated_both_ways(orders_spec):
    bundle = Bundle(2, {"orders": {"merged": orders_spec,
                                   "mappings": [fixture("orders_mapping_1_3_to_1_4.yaml")]}})
    seen = {}

    async def forward(req, service):
        seen["body"] = req.body
        return Message(status=201, body={"id": "ord_42", "total_cents": req.body["total_cents"]})
    req = Message(method="POST", path="/orders", body={"total": 25.00}, raw=b'{"total": 25.0}')
    resp = run(handler.handle(req, forward, Store(bundle)))
    assert seen["body"] == {"total_cents": 2500}
    assert resp.body == {"id": "ord_42", "total": 25.0}


def test_no_bundle_passes_through():
    async def forward(req, service):
        return Message(status=200, body={"ok": True})
    resp = run(handler.handle(Message(method="GET", path="/catalog/search", query={"q": ["a"]}),
                              forward, Store(Bundle(None, {}))))
    assert resp.status == 200


def test_broken_bundle_keeps_the_last_good_one(catalog_spec):
    rows = [{"version": 1, "contracts": {"catalog": {"merged": catalog_spec}}},
            {"version": 2, "contracts": {"catalog": {"merged": {"openapi": "3.1.0", "paths": {}}}}}]
    store = BundleStore(loader=lambda: rows[0])
    store.refresh()
    assert store.current().version == 1
    store._loader = lambda: rows[1]
    store.refresh()
    assert store.current().version == 1 and store.failed_version == 2

    def down():
        raise OSError("db down")
    store._loader = down
    store.refresh()
    assert store.current().version == 1


def test_upstream_timeout_uses_the_shared_format(monkeypatch):
    from gateway import main

    def boom(request):
        raise httpx.ReadTimeout("slow")
    monkeypatch.setattr(main, "client", httpx.AsyncClient(transport=httpx.MockTransport(boom)))
    resp = run(main.forward(Message(method="GET", path="/catalog/search", query={"q": ["ab"]}),
                            "catalog"))
    assert resp.status == 503
    assert resp.body == {"error_code": "UPSTREAM_TIMEOUT", "type": "server_error",
                         "message": "Catalog did not answer within 5 s.",
                         "retryable": True, "retry_after_ms": 2000}


def test_gateway_code_never_imports_the_model_client():
    gw = os.path.join(BUILD, "app", "gateway")
    for name in os.listdir(gw):
        if name.endswith(".py"):
            tree = ast.parse(open(os.path.join(gw, name)).read())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    names = [a.name for a in node.names]
                    assert not (node.module == "common" and "model" in names), name
                    assert node.module != "common.model", name
    out = subprocess.run([sys.executable, "-c",
                          "import sys, gateway.main; print('common.model' in sys.modules)"],
                         cwd=os.path.join(BUILD, "app"), capture_output=True, text=True)
    assert out.stdout.strip() == "False", out.stderr


def test_contract_version_and_deprecation_headers_pass_through(monkeypatch):
    from gateway import main

    def upstream(request):
        return httpx.Response(200, json={}, headers={"X-Contract-Version": "1",
                                                     "Sunset": "Mon, 01 Feb 2027 00:00:00 GMT",
                                                     "Set-Cookie": "x=1"})
    monkeypatch.setattr(main, "client",
                        httpx.AsyncClient(transport=httpx.MockTransport(upstream)))
    resp = run(main.forward(Message(method="GET", path="/catalog/openapi.json"), "catalog"))
    keys = {k.lower() for k in resp.headers}
    assert {"x-contract-version", "sunset"} <= keys and "set-cookie" not in keys
