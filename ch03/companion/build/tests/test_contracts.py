"""Validation, the shared error format, overlays, mappings and change classes."""
import copy

import pytest
from conftest import fixture

from contracts import validate as v
from contracts.diff import ADDITIVE, MAPPABLE, NOT_MAPPABLE, spec_diff
from contracts.errors import RECOVERY, TYPES, error_body
from contracts.mapping import Mapping, MappingError, compile_transform
from contracts.overlay import apply_overlay, select


# ---------------------------------------------------------------- validation (3.2.1)

def test_one_character_query_breaks_min_length(catalog_spec):
    ops = v.compile_contract(catalog_spec)
    [p] = v.validate(ops, "GET", "/catalog/search", {"q": ["a"]}, b"")
    assert (p.field, p.error_code) == ("q", "VALUE_TOO_SHORT")
    assert "2 characters" in p.hint                    # "names the two-character minimum"


def test_valid_and_missing_query(catalog_spec):
    ops = v.compile_contract(catalog_spec)
    assert v.validate(ops, "GET", "/catalog/search", {"q": ["wool jacket"]}, b"") == []
    [p] = v.validate(ops, "GET", "/catalog/search", {}, b"")
    assert p.error_code == "MISSING_PARAMETER"
    [p] = v.validate(ops, "GET", "/catalog/search", {"q": ["x" * 201]}, b"")
    assert p.error_code == "VALUE_TOO_LONG"


def test_date_without_offset_gets_listing_3_5_hint(orders_spec):
    ops = v.compile_contract(orders_spec)
    [p] = v.validate(ops, "GET", "/orders", {"shipped_after": ["2026-05-15 08:55"]}, b"")
    assert p.error_code == "INVALID_DATE_FORMAT"
    assert p.message == "shipped_after must be ISO 8601 with an offset."
    assert p.hint == "Use the format 2026-05-15T08:55:00Z."
    assert v.validate(ops, "GET", "/orders", {"shipped_after": ["2026-05-15T08:55:00Z"]}, b"") == []


def test_enum_case_and_range(orders_spec):
    ops = v.compile_contract(orders_spec)
    [p] = v.validate(ops, "GET", "/orders", {"status": ["shipped"]}, b"")
    assert p.error_code == "INVALID_ENUM_VALUE" and "SHIPPED" in p.hint
    [p] = v.validate(ops, "GET", "/orders", {"limit": ["80"]}, b"")
    assert p.error_code == "OUT_OF_RANGE" and "1 to 50" in p.hint


def test_body_and_unknown_operation(orders_spec):
    ops = v.compile_contract(orders_spec)
    [p] = v.validate(ops, "POST", "/orders", {}, b'{"total_cents": "x"}')
    assert (p.field, p.error_code) == ("total_cents", "INVALID_TYPE")
    [p] = v.validate(ops, "POST", "/orders", {}, b"{}")
    assert (p.field, p.error_code) == ("total_cents", "MISSING_FIELD")
    [p] = v.validate(ops, "DELETE", "/orders", {}, b"")
    assert p.error_code == "UNKNOWN_OPERATION"


# ---------------------------------------------------------------- errors (3.3.4)

def test_error_format_matches_listing_3_5():
    body = error_body("INVALID_DATE_FORMAT", "validation_error",
                      "shipped_after must be ISO 8601 with an offset.", "shipped_after",
                      "Use the format 2026-05-15T08:55:00Z.", False)
    assert list(body) == ["error_code", "type", "message", "field", "hint", "retryable"]
    body = error_body("UPSTREAM_TIMEOUT", "server_error", "Catalog did not answer within 5 s.",
                      retryable=True, retry_after_ms=2000)
    assert body == {"error_code": "UPSTREAM_TIMEOUT", "type": "server_error",
                    "message": "Catalog did not answer within 5 s.",
                    "retryable": True, "retry_after_ms": 2000}


def test_table_3_3_covers_every_type():
    assert set(RECOVERY) == set(TYPES)
    with pytest.raises(ValueError):
        error_body("X", "not_a_type", "m")


# ---------------------------------------------------------------- overlays (3.3.2)

def test_listing_3_4_overlay_merges_and_leaves_source_alone(orders_spec):
    before = copy.deepcopy(orders_spec)
    merged, errors = apply_overlay(orders_spec, fixture("orders_overlay.yaml"))
    assert errors == []
    assert orders_spec == before
    assert merged["paths"]["/orders"]["get"]["description"].startswith("Lists one customer's")
    limit = select(merged, "$.paths['/orders'].get.parameters[?(@.name=='limit')]")[0]
    assert limit["description"] == "Maximum orders to return. 1 to 50. Default 10."


def test_text_that_disagrees_with_the_schema_is_rejected(orders_spec):
    overlay = fixture("orders_overlay.yaml")
    overlay["actions"][1]["update"]["description"] = "Maximum orders to return. 1 to 40. Default 10."
    _, errors = apply_overlay(orders_spec, overlay)
    assert any("1 to 40" in e for e in errors)
    overlay["actions"][1]["update"]["description"] = "Maximum orders. 1 to 50. Default 20."
    _, errors = apply_overlay(orders_spec, overlay)
    assert any("default 20" in e for e in errors)


@pytest.mark.parametrize("action", [
    {"target": "$.paths['/orders'].get.parameters[?(@.name=='limit')]",
     "update": {"schema": {"type": "string"}}},
    {"target": "$.paths['/orders'].get.parameters[?(@.name=='limit')]",
     "update": {"required": True}},
    {"target": "$.paths['/orders'].get", "remove": True},
    {"target": "$.paths['/nope'].get", "update": {"description": "x"}},
])
def test_overlay_may_only_change_text(orders_spec, action):
    _, errors = apply_overlay(orders_spec, {"overlay": "1.0.0", "actions": [action]})
    assert errors


# ---------------------------------------------------------------- mappings (3.2.2)

def test_listing_3_2_mapping_round_trip():
    m = Mapping.from_dict(fixture("orders_mapping_1_3_to_1_4.yaml"))
    assert m.forward({"total": 25.00, "status": "SHIPPED"}) == {"total_cents": 2500,
                                                                "status": "SHIPPED"}
    assert m.reverse({"id": "ord_42", "total_cents": 2500}) == {"id": "ord_42", "total": 25.0}
    assert m.tested_with == "replay-2026-11-02"


@pytest.mark.parametrize("expr", ["__import__('os').system('id')", "value.real", "lambda: 1",
                                  "open('x')", "value ** 2", "[value]"])
def test_transforms_cannot_run_arbitrary_code(expr):
    with pytest.raises(MappingError):
        compile_transform(expr)


# ---------------------------------------------------------------- change classes (Table 3.4)

def _classes(diff):
    return {c.cls for c in diff.changes}


def test_same_spec_is_an_empty_diff(catalog_spec):
    assert spec_diff(catalog_spec, copy.deepcopy(catalog_spec)).is_empty()


def test_first_contract_is_all_additive(catalog_spec):
    d = spec_diff(None, catalog_spec)
    assert _classes(d) == {ADDITIVE} and not d.is_breaking()


def test_new_optional_parameter_and_new_text_are_additive(catalog_spec):
    new = copy.deepcopy(catalog_spec)
    new["paths"]["/catalog/search"]["get"]["parameters"].append(
        {"name": "limit", "in": "query", "schema": {"type": "integer"}})
    new["paths"]["/catalog/search"]["get"]["description"] = "New words."
    assert _classes(spec_diff(catalog_spec, new)) == {ADDITIVE}


def test_rename_and_unit_change_are_breaking_but_mappable(orders_spec):
    old = copy.deepcopy(orders_spec)
    props = old["components"]["schemas"]["Order"]["properties"]
    props["total"] = props.pop("total_cents")
    d = spec_diff(old, orders_spec)
    assert MAPPABLE in _classes(d) and d.is_breaking()
    assert ("Order", "total", "total_cents") in d.renames
    old2 = copy.deepcopy(orders_spec)
    old2["components"]["schemas"]["Order"]["properties"]["total_cents"] = {"type": "number"}
    assert MAPPABLE in _classes(spec_diff(old2, orders_spec))


def test_removed_field_and_new_required_input_are_not_mappable(orders_spec):
    new = copy.deepcopy(orders_spec)
    del new["components"]["schemas"]["Order"]["properties"]["status"]
    assert NOT_MAPPABLE in _classes(spec_diff(orders_spec, new))
    new = copy.deepcopy(orders_spec)
    new["paths"]["/orders"]["get"]["parameters"].append(
        {"name": "customer", "in": "query", "required": True, "schema": {"type": "string"}})
    assert NOT_MAPPABLE in _classes(spec_diff(orders_spec, new))
