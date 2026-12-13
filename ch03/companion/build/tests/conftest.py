"""Unit tests run with no services and no keys.

    cd ch03/companion/build && MODEL_PROVIDER=fake EMBEDDING_PROVIDER=fake python -m pytest tests -q
"""
import os
import sys

import pytest

os.environ.setdefault("MODEL_PROVIDER", "fake")
os.environ.setdefault("EMBEDDING_PROVIDER", "fake")
BUILD = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(BUILD, "app"))
os.environ.setdefault("CONTRACTS_DIR", os.path.join(BUILD, "contracts"))

from common import model  # noqa: E402
from contracts import spec as specs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
LISTINGS = os.path.join(BUILD, "..", "listings")


@pytest.fixture(autouse=True)
def no_usage_db(monkeypatch):
    monkeypatch.setattr(model, "_record", lambda *a, **k: None)


@pytest.fixture
def catalog_spec():
    return specs.load(os.path.join(BUILD, "contracts", "catalog", "openapi.yaml"))


@pytest.fixture
def orders_spec():
    return specs.load(os.path.join(FIXTURES, "orders_openapi.yaml"))


def fixture(name):
    return specs.load(os.path.join(FIXTURES, name))
