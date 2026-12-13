"""The agent client of Listing 3.8, against a stubbed gateway."""
from client.agent_client import Client, Response


class Gateway:
    def __init__(self, contract, answers):
        self.contract = contract
        self.answers = list(answers)
        self.sent = []

    def get(self, path):
        return Response(200, self.contract, {"x-contract-version": "1"})

    def send(self, request):
        self.sent.append(request)
        return self.answers.pop(0)


def err(status, type, **kw):
    return Response(status, {"error_code": kw.pop("code", "X"), "type": type, "message": "m",
                             **kw}, {})


OK = Response(200, {"results": [], "decision": {"strategy": "semantic"}}, {})


def client(catalog_spec, answers, sleeps=None, fix=None):
    gw = Gateway(catalog_spec, answers)
    c = Client(http=gw, sleep_ms=(sleeps.append if sleeps is not None else lambda ms: None),
               fix=fix or (lambda args, f, h: {**args, f: "wool jacket"}), log=lambda *_: None)
    return c, gw


def test_one_self_correction_from_field_and_hint(catalog_spec):
    c, gw = client(catalog_spec, [err(422, "validation_error", field="q",
                                      hint="Send at least 2 characters in q.",
                                      retryable=False), OK])
    assert c.call("search_catalog", {"q": "a"}) == OK.body
    assert [r.params["q"] for r in gw.sent] == ["a", "wool jacket"]


def test_second_validation_error_escalates(catalog_spec):
    bad = err(422, "validation_error", field="q", hint="h", retryable=False)
    c, gw = client(catalog_spec, [bad, bad])
    out = c.call("search_catalog", {"q": "a"})
    assert out["escalated"] and len(gw.sent) == 2


def test_retry_after_is_respected(catalog_spec):
    sleeps = []
    c, _ = client(catalog_spec, [err(503, "server_error", code="UPSTREAM_TIMEOUT",
                                     retryable=True, retry_after_ms=2000), OK], sleeps)
    assert c.call("search_catalog", {"q": "wool"}) == OK.body
    assert sleeps == [2000]


def test_auth_errors_and_exhausted_retries_escalate(catalog_spec):
    c, gw = client(catalog_spec, [err(401, "auth_error", retryable=False)])
    assert c.call("search_catalog", {"q": "wool"})["reason"].startswith("auth_error")
    busy = err(503, "server_error", retryable=True)
    sleeps = []
    c, gw = client(catalog_spec, [busy, busy, busy], sleeps)
    assert c.call("search_catalog", {"q": "wool"})["reason"] == "retries_exhausted"
    assert sleeps == [200, 400, 800] and len(gw.sent) == 3


def test_path_parameters_and_deprecation_headers(catalog_spec):
    headers = {"deprecation": "@1793577600", "sunset": "Mon, 01 Feb 2027 00:00:00 GMT",
               "link": '<https://api.shop.internal/changelog/orders#1.4.0>; rel="deprecation"'}
    c, gw = client(catalog_spec, [Response(200, {"id": "p_001"}, headers)])
    c.call("get_product", {"product_id": "p_001"})
    assert gw.sent[0].url == "/catalog/products/p_001"
    assert c.deprecations and c.deprecations[0]["sunset"].startswith("Mon, 01 Feb 2027")
