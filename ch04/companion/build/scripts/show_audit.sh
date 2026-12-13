#!/usr/bin/env bash
# Show the newest routing decisions, tool calls and route-table versions.
set -euo pipefail
cd "$(dirname "$0")/.."
psql() { docker compose exec -T postgres psql -U platform -d ops -c "$1"; }
psql "SELECT at, caller, query_hash, decision, targets, round(best_score::numeric, 3) AS best_score,
             round(margin::numeric, 3) AS margin, table_version
      FROM routing_audit ORDER BY at DESC LIMIT 10;"
psql "SELECT at, caller, server, tool, arguments, outcome, round(latency_ms::numeric, 1) AS ms, via
      FROM tool_call_audit ORDER BY id DESC LIMIT 10;"
psql "SELECT t.version, t.published_at, t.embedding_model, t.threshold, t.margin,
             jsonb_array_length(t.entries) AS entries,
             (p.version = t.version) AS current
      FROM route_tables t LEFT JOIN route_table_pointer p ON p.name = 'current'
      ORDER BY t.version DESC LIMIT 5;"
psql "SELECT at, status, errors, version FROM route_proposals ORDER BY id DESC LIMIT 5;"
