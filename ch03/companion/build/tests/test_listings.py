"""The runnable code keeps the names and values the chapter's listings show."""
import os
import re

import yaml
from conftest import LISTINGS, fixture

from common import config


def listing(prefix):
    name = next(f for f in os.listdir(LISTINGS) if f.startswith(prefix))
    return open(os.path.join(LISTINGS, name)).read()


def test_every_listing_has_a_reading_copy():
    matches = (re.match(r"listing_3_(\d+)_", f) for f in os.listdir(LISTINGS))
    nums = sorted(int(m.group(1)) for m in matches if m)
    assert nums == list(range(1, 14))


def test_listing_3_12_matches_the_catalog_contract(catalog_spec):
    code = "\n".join(l for l in listing("listing_3_12_").splitlines() if not l.startswith("#"))
    code = re.sub(r"\s+#[A-Z]\s*$", "", code, flags=re.M)
    abridged = yaml.safe_load(code)
    op = abridged["paths"]["/catalog/search"]["get"]
    full = catalog_spec["paths"]["/catalog/search"]["get"]
    assert full["operationId"] == op["operationId"] == "search_catalog"
    assert full["description"] == op["description"]
    assert full["parameters"] == op["parameters"]
    assert full["responses"]["422"] == op["responses"]["422"]
    want = abridged["components"]["schemas"]["SearchResult"]
    have = catalog_spec["components"]["schemas"]["SearchResult"]
    assert have["required"] == want["required"]
    assert have["properties"]["decision"]["required"] == want["properties"]["decision"]["required"]
    for k, v in want["properties"]["decision"]["properties"].items():
        assert have["properties"]["decision"]["properties"][k] == v


def test_listing_3_2_and_3_4_fixtures_match_the_listings():
    m = fixture("orders_mapping_1_3_to_1_4.yaml")["mapping"]
    text = listing("listing_3_2_")
    for value in (m["fields"][0]["forward"], m["fields"][0]["reverse"],
                  m["tested_with"], m["from_version"], m["to_version"]):
        assert str(value) in text
    o = fixture("orders_overlay.yaml")
    text = listing("listing_3_4_")
    assert all(a["target"] in text for a in o["actions"])


def test_chapter_defaults():
    assert config.CONTRACT_JOB_TIMEOUT_S == 120       # Listing 3.6 "timeout = 120 s"
    assert config.REPLAY_DAYS == 7                    # "days = 7"
    assert config.UPSTREAM_TIMEOUT_S == 5             # Listing 3.5 "within 5 s"
    assert config.UPSTREAM_RETRY_AFTER_MS == 2000     # Listing 3.5 "retry_after_ms": 2000
    assert "/catalog" in config.ROUTES
