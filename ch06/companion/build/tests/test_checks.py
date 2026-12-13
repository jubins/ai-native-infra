"""Unit tests for the code that checks what a model drafts or claims. No services."""
from investigator import correlate
from investigator.rules import confirmed_links, more_severe
from opsquery import checks

METRICS = {"http_requests_total", "orders_pool_waiting", "burn_rate:orders_requests:5m"}
LABELS = {"service", "route", "code"}


def test_promql_allows_catalog_metrics():
    q = 'sum by (code) (rate(http_requests_total{service="gateway",route="/orders/*"}[5m]))'
    assert checks.check_promql(q, METRICS, LABELS, 6 * 3600) is None
    assert checks.check_promql("burn_rate:orders_requests:5m > 14.4", METRICS, LABELS, 6 * 3600) is None


def test_promql_rejects_unknown_metric_label_function_and_range():
    assert checks.check_promql("rate(secret[5m])", METRICS, LABELS, 6 * 3600).startswith("unknown_metric")
    assert checks.check_promql('orders_pool_waiting{pod="x"}', METRICS, LABELS, 6 * 3600) \
        .startswith("unknown_label")
    assert checks.check_promql('label_join(orders_pool_waiting,"a",",","b")', METRICS, LABELS,
                               6 * 3600).startswith("function_not_allowed")
    assert checks.check_promql("rate(http_requests_total[7h])", METRICS, LABELS, 6 * 3600) == "range_too_long"
    assert checks.check_promql("orders_pool_waiting", METRICS, LABELS, 6 * 3600, 400) == "range_too_long"


def test_sql_reads_error_logs_only():
    assert checks.check_sql("SELECT service, count(*) FROM error_logs GROUP BY 1") is None
    assert checks.check_sql("SELECT * FROM incidents") == "table_not_allowed"
    assert checks.check_sql("DELETE FROM error_logs") == "not_a_select"
    assert checks.check_sql("SELECT 1 FROM error_logs; DROP TABLE orders") == "more_than_one_statement"


def _line(service, sig, trace, span, order=None):
    return {"service": service, "signature": sig, "trace_id": trace, "span_id": span, "order_id": order}


LINES = [
    _line("gateway", "upstream error <id> /orders/<id>", "t1", "a" * 16),
    _line("orders", "connection pool exhausted: no connection after 2.0s for GET /orders/<id>", "t1", "b" * 16),
    _line("gateway", "upstream error <id> /orders/<id>", "t2", "c" * 16),
    _line("orders", "connection pool exhausted: no connection after 2.0s for GET /orders/<id>", "t2", "d" * 16),
    _line("orders", "order <id> moved to orders.confirmed.dlq after 3 attempts", "t3", "e" * 16, "5521"),
    _line("fulfillment-agent", "get_order failed for order <id>: Orders returned <id>", "t3", "f" * 16, "5521"),
]


def test_trace_groups_with_equal_signatures_collapse():
    groups, loose = correlate.group_by_trace(LINES)
    assert not loose
    assert sorted(len(g.lines) for g in groups) == [2, 4]


def test_summary_citing_outside_its_group_is_rejected():
    g = correlate.group_by_trace(LINES)[0][0]
    inside = next(iter(g.span_ids))
    assert correlate.cites_only({"summary": "x", "cited_span_ids": [inside]}, g.span_ids)
    assert not correlate.cites_only({"summary": f"see [{'9' * 16}]", "cited_span_ids": []}, g.span_ids)


def test_fallback_correlation_uses_no_model():
    groups = correlate.correlate(LINES, use_embeddings=False, use_model=False)
    assert all(g.summary_source == "rules" for g in groups)
    assert "error lines from" in groups[0].summary


def test_severity_never_below_floor():
    assert more_severe("SEV2", "SEV3") == "SEV2"
    assert more_severe("SEV2", "SEV1") == "SEV1"


def test_a_team_is_notified_only_with_a_trace_link():
    groups, _ = correlate.group_by_trace(LINES)
    assert confirmed_links("orders", ["gateway", "fulfillment-agent", "checkout"], groups) == \
        ["gateway", "fulfillment-agent"]
