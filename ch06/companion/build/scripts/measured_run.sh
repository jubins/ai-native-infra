#!/usr/bin/env bash
# One measured run for the chapter's 6.7.4 numbers, with the real keys in .env:
# fresh stack, healthy traffic, exhaust the Orders pool, send order 5521,
# wait for the incident candidate and the replay, ask /ops/query once.
# Results are written to results/measured_run.txt.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "copy .env.example to .env and add MODEL_API_KEY and EMBEDDING_API_KEY"; exit 1; }
mkdir -p results
out=results/measured_run.txt
sql() { docker compose exec -T postgres psql -U platform -d platform "$@"; }
docker compose down -v >/dev/null 2>&1 || true
docker compose up -d --build
sleep "${WARMUP_S:-60}"                         # healthy traffic before the failure
./scripts/measure_run.sh --reset
{
  echo "== exhaust and send"
  ./scripts/exhaust_orders_pool.sh --seconds "${HOLD_S:-45}"
  ./scripts/send_order_confirmed.sh 5521 --shipping-tier standard
} | tee "$out"
./scripts/wait_for_candidate.sh 0 "${CANDIDATE_WAIT_S:-400}" || true
sleep "${AFTER_CANDIDATE_S:-30}"                # the replay job acts on the request
{
  echo "== alerts"
  sql -c "SELECT alertname, team, severity, status, min(at)::time(0) AS first, count(*) FROM alert_history GROUP BY 1,2,3,4 ORDER BY first"
  echo "== candidate, pages and replays"
  ./scripts/show_incident_candidates.sh
  echo "== /ops/query"
  curl -s localhost:8090/ops/query \
    -d '{"question": "Why are /orders requests failing in the last 15 minutes?"}' | python3 -m json.tool
  echo "== model calls"
  ./scripts/measure_run.sh
} | tee -a "$out"
