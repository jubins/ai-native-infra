"""The contract job (Listing 3.6): draft, checks, replay, and the no-draft fallback."""
import copy

import pytest
from conftest import fixture

from common import config
from contract_job import job, replay as replays
from contract_job.draft import ContractChangeDraft, Draft, fake_draft
from contracts.diff import spec_diff


@pytest.fixture
def reviews(monkeypatch):
    opened = []

    def fake_open(service, diff, draft=None, errors=None, report=None, needs_approval=None,
                  note=None, **kw):
        opened.append({"service": service, "diff": diff, "draft": draft, "errors": errors,
                       "report": report, "needs_approval": needs_approval, "note": note})
        return opened[-1]
    monkeypatch.setattr(job, "open_review", fake_open)
    monkeypatch.setattr(job, "recorded_requests", lambda service, days=None: [])
    return opened


def test_first_catalog_contract_gets_a_checked_draft(reviews, catalog_spec):
    job.propose_contract_change("catalog", None, catalog_spec)
    [r] = reviews
    assert r["note"] is None and r["errors"] == []
    assert r["needs_approval"] is False                    # all additive (Table 3.4)
    assert r["report"].skipped                              # no mapping, nothing to replay
    targets = [a["target"] for a in r["draft"].overlay["actions"]]
    assert "$.paths['/catalog/search'].get.parameters[?(@.name=='q')]" in targets


def test_no_key_means_no_draft_and_the_review_still_opens(reviews, catalog_spec, monkeypatch):
    monkeypatch.setattr(config, "MODEL_PROVIDER", "anthropic")
    monkeypatch.setattr(config, "MODEL_API_KEY", "")
    job.propose_contract_change("catalog", None, catalog_spec)
    [r] = reviews
    assert r["draft"] is None and r["note"] == "no draft, write by hand"


def test_unchanged_contract_opens_no_review(reviews, catalog_spec):
    assert job.propose_contract_change("catalog", catalog_spec,
                                       copy.deepcopy(catalog_spec)) is None
    assert reviews == []


def test_rename_gets_a_mapping_and_needs_approval(reviews, orders_spec):
    old = copy.deepcopy(orders_spec)
    props = old["components"]["schemas"]["Order"]["properties"]
    props["total"] = props.pop("total_cents")
    old["info"]["version"] = "1.3.0"
    job.propose_contract_change("orders", old, orders_spec)
    [r] = reviews
    assert r["needs_approval"] is True
    assert r["draft"].mapping["fields"][0]["from"] == "total"
    assert not r["report"].ok and r["report"].replayed == 0   # no recorded traffic yet


def test_check_draft_catches_bad_drafts(orders_spec):
    old = copy.deepcopy(orders_spec)
    props = old["components"]["schemas"]["Order"]["properties"]
    props["total"] = props.pop("total_cents")
    diff = spec_diff(old, orders_spec)
    draft = Draft.from_answer(fake_draft(orders_spec, diff, "orders", "2026-11-02"))
    assert job.check_draft(draft, diff, orders_spec, old) == []
    draft.mapping = None
    assert any("no mapping" in e for e in job.check_draft(draft, diff, orders_spec, old))
    draft.mapping = {"service": "orders", "from_version": "1.3", "to_version": "1.4",
                     "fields": [{"from": "price", "to": "total_cents", "forward": "value",
                                 "reverse": "value"}]}
    assert any("price does not exist" in e for e in job.check_draft(draft, diff, orders_spec, old))
    draft.overlay = {"overlay": "1.0.0", "actions": [
        {"target": "$.paths['/orders'].get", "update": {"operationId": "x"}}]}
    assert any("only text" in e for e in job.check_draft(draft, diff, orders_spec, old))


def test_fake_draft_fits_the_schema(catalog_spec):
    import jsonschema
    jsonschema.validate(fake_draft(catalog_spec, spec_diff(None, catalog_spec), "catalog",
                                   "2026-12-12"), ContractChangeDraft)


def test_replay_passes_only_if_every_request_matches():
    mapping = fixture("orders_mapping_1_3_to_1_4.yaml")["mapping"]
    recorded = [{"method": "POST", "path": "/orders", "query": {}, "body": {"total": 25.0},
                 "status": 201, "response": {"id": "ord_1", "total": 25.0}},
                {"method": "GET", "path": "/orders", "query": {}, "body": None,
                 "status": 200, "response": []}]

    def good(method, path, query, body):
        return 201, {"id": "ord_9", "total_cents": body["total_cents"]}
    report = replays.replay(mapping, recorded, send=good)
    assert report.ok and report.replayed == 1

    def wrong(method, path, query, body):
        return 201, {"id": "ord_9", "total_cents": body["total_cents"] * 10}
    assert not replays.replay(mapping, recorded, send=wrong).ok
    assert replays.replay(None, recorded).skipped
