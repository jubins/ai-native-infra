#!/usr/bin/env bash
# Show the newest routing_audit rows and the lane each order started from.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T postgres psql -U platform -d platform -c \
  "SELECT order_id, source, kind, topics, category, round(score::numeric,2) AS score,
          round(margin::numeric,2) AS margin, priority, why, reason, table_version,
          candidates
   FROM routing_audit ORDER BY id DESC LIMIT 10;"
docker compose exec -T postgres psql -U platform -d platform -c \
  "SELECT order_id, lane, source, started_at FROM processed_orders ORDER BY started_at DESC LIMIT 10;"
