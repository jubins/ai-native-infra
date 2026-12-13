"""Listing 6.4 ask_telemetry: a drafted query, checked before it runs.

The chapter's listing as Python. The runnable version is
../build/app/opsquery/ask.py, with the checks in checks.py.
"""
from build_helpers import (CATALOG, Answer, Explanation, Queries, ask_model,  # noqa: F401
                           check, context, dashboard_link, explain_prompt,
                           query_prompt, run_read_only, table_of)

SIX_HOURS_S = 6 * 3600


def ask_telemetry(question):
    draft = ask_model(prompt=query_prompt(question, CATALOG, context()),
                      schema=Queries, timeout_s=10, fallback=None)
    if draft is None:
        return dashboard_link(question, reason="no_draft")
    for q in draft.queries:
        problem = check(q, allow=CATALOG.names, max_range_s=SIX_HOURS_S,
                        max_series=500)                                  #A
        if problem:
            return dashboard_link(question, reason=problem)
    rows = run_read_only(draft.queries, timeout_s=5)                     #B
    if rows.empty:
        return Answer("no data", queries=draft.queries)                  #C
    text = ask_model(prompt=explain_prompt(question, rows),
                     schema=Explanation, timeout_s=10,
                     fallback=table_of(rows))
    return Answer(text, queries=draft.queries, evidence=rows.ids)        #D

# #A The parser rejects unknown metrics and labels before Prometheus sees the query.
# #B A read-only connection and a timeout limit what a bad query can cost.
# #C An empty result means the query found nothing. It says nothing about whether
#    the service is healthy.
# #D Every answer carries the queries it ran and the rows it read. A person can run them again.
