"""The agent's read-only tools (ADR-007, AI MAY).

recent_deploys and pool_metrics belong to the triage agent.
search_incidents belongs to the incident-search subagent; it embeds the query
and runs the Listing 2.7 query against pgvector with its own timeout (Listing 2.8 #B).
None of them changes state.
"""
import time

import config
import db
import providers


def _budget(deadline, cap):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise providers.Timeout("tool: deadline passed")
    return min(cap, remaining)


def pool_metrics(arguments, deadline):
    import httpx
    service = arguments.get("service", "orders")
    url = config.SERVICE_URLS.get(service)
    if not url:
        return {"error": f"no pool metrics for {service!r}",
                "services": sorted(config.SERVICE_URLS)}
    r = httpx.get(url + "/pool", timeout=_budget(deadline, config.TOOL_TIMEOUT_S))
    r.raise_for_status()
    return r.json()


RECENT_DEPLOYS_SQL = """
SELECT service, version, deployed_at, deployed_by
FROM deploys
WHERE deployed_at > now() - make_interval(hours => %s)
  AND (%s::text IS NULL OR service = %s)
ORDER BY deployed_at DESC LIMIT 20"""


def recent_deploys(arguments, deadline):
    hours = max(1, min(int(arguments.get("hours", 2)), 24))
    service = arguments.get("service")
    ms = int(_budget(deadline, config.TOOL_TIMEOUT_S) * 1000)
    rows = db.query(RECENT_DEPLOYS_SQL, (hours, service, service), timeout_ms=ms)
    return {"hours": hours, "service": service, "deploys": rows}


# Listing 2.7: the three closest confirmed incidents for this embedding model.
SIMILAR_INCIDENTS_SQL = """
SELECT id, summary, 1 - (embedding <=> %(v)s::vector) AS similarity
FROM incidents WHERE embedding_model = %(m)s
ORDER BY embedding <=> %(v)s::vector LIMIT 3"""


def search_incidents(arguments, deadline):
    query = str(arguments.get("query", ""))[:2000]
    vector = providers.embed([query], job="incident-search", input_type="query",
                             timeout_s=_budget(deadline, config.EMBED_TIMEOUT_S))[0]
    literal = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"
    rows = db.query(SIMILAR_INCIDENTS_SQL,
                    {"v": literal, "m": providers.embedding_model_name()},
                    timeout_ms=config.RETRIEVAL_TIMEOUT_MS)
    for row in rows:
        row["similarity"] = round(float(row["similarity"]), 3)
    return rows
