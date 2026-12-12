#!/usr/bin/env bash
# Newest triage_decisions rows (the ADR-007 audit table), one per decision.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T postgres psql -U platform -d ops -P pager=off -c "
SELECT id, decided_at::time(0) AS at, source, reason, severity, service, category,
       confidence, similar_incidents, retrieved_incident_ids AS retrieved,
       sev1_floor_applied AS sev1_floor, steps, model_calls, input_tokens AS in_tok,
       output_tokens AS out_tok, round(latency_ms) AS ms, left(summary, 80) AS summary
FROM triage_decisions ORDER BY id DESC LIMIT ${1:-10};"
