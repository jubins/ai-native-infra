#!/usr/bin/env bash
# ci_smoke.sh: asserting checks for the chapter 6 build, with no API keys.
# With MODEL_PROVIDER=none every model call falls back: pages must still
# arrive, the candidate falls back to grouping by trace and signature, no
# reprocess request is published, and /ops/query returns a dashboard link.
set -euo pipefail
cd "$(dirname "$0")"

PASS=0; FAIL=0
pass() { echo -e "\033[32m✓  $*\033[0m"; PASS=$((PASS + 1)); }
fail() { echo -e "\033[31m✗  $*\033[0m"; FAIL=$((FAIL + 1)); }
hr()   { printf '\n%s\n' "------------------------------------------------------------"; }
sql()  { docker compose exec -T postgres psql -U platform -d platform -tAc "$1"; }
wait_for() {   # wait_for "<sql returning a count>" <expected-min> <seconds>
  for _ in $(seq 1 "$3"); do
    [ "$(sql "$1")" -ge "$2" ] 2>/dev/null && return 0; sleep 1
  done; return 1
}
prom() { curl -s --get localhost:9090/api/v1/query --data-urlencode "query=$1"; }

cat > .env <<'ENV'
MODEL_PROVIDER=none
EMBEDDING_PROVIDER=fake
EMBEDDING_MODEL=fake-bow-256
ENV

docker compose up -d --build
for _ in $(seq 1 90); do
  prom 'sum(http_requests_total{service="gateway"})' | grep -q '"value"' && break; sleep 2
done
hr
prom 'sum(http_requests_total{service="gateway"})' | grep -q '"value"' \
  && pass "[1] gateway traffic reaches Prometheus through the Collector" \
  || fail "[1] no gateway metrics in Prometheus"
sleep 20     # a little healthy history before the failure

hr
./scripts/exhaust_orders_pool.sh --seconds 60
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard
wait_for "SELECT count(*) FROM orders WHERE order_id = '5521' AND status = 'failed'" 1 40 \
  && pass "[2] order 5521 failed after three attempts and went to orders.confirmed.dlq" \
  || fail "[2] order 5521 not marked failed"

wait_for "SELECT count(*) FROM pages WHERE receiver = 'orders-oncall' AND alertname LIKE 'OrdersBurnRate%'" 1 150 \
  && pass "[3] burn-rate rule paged orders-oncall through Alertmanager" \
  || fail "[3] no burn-rate page"
wait_for "SELECT count(*) FROM pages WHERE receiver = 'platform-oncall'" 1 90 \
  && pass "[4] gateway rule paged platform-oncall (the second page for one pool)" \
  || fail "[4] no gateway page"

hr
./scripts/wait_for_candidate.sh 0 120 || true
row=$(sql "SELECT source || ',' || coalesce(reason,'') || ',' || severity || ',' || array_to_string(owners,' ') || ',' || jsonb_array_length(requests) FROM incident_candidates ORDER BY id DESC LIMIT 1")
echo "    candidate: $row"
[[ "$row" == "fallback,model_unavailable,SEV2,orders,0" ]] \
  && pass "[5] candidate fell back: severity from the rule floor, owner from the registry, no request" \
  || fail "[5] unexpected candidate: $row"
sql "SELECT groups::text FROM incident_candidates ORDER BY id DESC LIMIT 1" | grep -q '"joined_by": "trace"' \
  && pass "[6] fallback groups come from traces and signatures only" || fail "[6] groups not by trace"
[ "$(sql "SELECT count(*) FROM model_usage WHERE component = 'investigation-agent' AND source = 'fallback'")" -ge 1 ] \
  && pass "[7] model_usage records the fallback call" || fail "[7] no fallback row in model_usage"
[ "$(sql "SELECT count(*) FROM pages WHERE note LIKE 'incident candidate%'")" -ge 1 ] \
  && pass "[8] the agent added a note to the pages without changing who was paged" \
  || fail "[8] no note on pages"

hr
resp=$(curl -s localhost:8090/ops/query \
  -d '{"question": "Why are /orders requests failing in the last 15 minutes?"}')
echo "    /ops/query: ${resp:0:200}"
echo "$resp" | grep -q '"reason": "model_unavailable"' && echo "$resp" | grep -q '"dashboard": "http' \
  && pass "[9] /ops/query answers with the dashboard link and the reason" \
  || fail "[9] unexpected /ops/query answer"

hr
trace=$(sql "SELECT trace_id FROM orders WHERE order_id = '5521'")
services=$(curl -s "localhost:16686/api/traces/$trace" | python3 -c \
  "import json,sys; t=json.load(sys.stdin)['data'][0]; print(' '.join(sorted({p['serviceName'] for p in t['processes'].values()})))" 2>/dev/null || true)
echo "    trace $trace: $services"
[[ "$services" == *checkout* && "$services" == *orders* && "$services" == *fulfillment-agent* ]] \
  && pass "[10] one trace follows order 5521 from Checkout through Kafka to Orders and the agent" \
  || fail "[10] trace for 5521 incomplete: $services"
genai=0
for _ in $(seq 1 30); do
  from=$(date -u -d '-15 min' +%Y-%m-%dT%H:%M:%SZ); to=$(date -u -d '+1 min' +%Y-%m-%dT%H:%M:%SZ)
  curl -s "localhost:16686/api/v3/traces?query.service_name=investigation-agent&query.start_time_min=$from&query.start_time_max=$to&query.num_traces=20" \
    | grep -q '"gen_ai.operation.name"' && { genai=1; break; }
  sleep 2
done
[ "$genai" = 1 ] \
  && pass "[11] the agent's model calls appear as GenAI spans in Jaeger" \
  || { fail "[11] no GenAI spans"; curl -s localhost:16686/api/v3/services; echo; }

hr
docker compose exec -T postgres psql -U investigator -d platform -c \
  "INSERT INTO incidents (title, service, declared_by, started_at) VALUES ('x','orders','agent',now())" \
  >/dev/null 2>&1 && fail "[12] investigator role wrote to incidents" \
  || pass "[12] the agent's database role cannot write to incidents"

hr
echo "    waiting for the held transactions to end..."
for _ in $(seq 1 90); do
  docker compose exec -T orders python -c "import httpx,sys; h=httpx.get('http://localhost:8080/health').json(); sys.exit(0 if h['waiting']==0 and h['available']>=2 else 1)" && break
  sleep 2
done
docker compose run --rm -T tools python -m tools.request_reprocess 5521
wait_for "SELECT count(*) FROM replays WHERE order_id = '5521' AND outcome = 'replayed'" 1 40 \
  && wait_for "SELECT count(*) FROM orders WHERE order_id = '5521' AND status = 'confirmed'" 1 40 \
  && pass "[13] the replay job replayed 5521 from the dead-letter topic and Orders started it" \
  || fail "[13] replay did not complete"
docker compose run --rm -T tools python -m tools.request_reprocess 5521
wait_for "SELECT count(*) FROM replays WHERE order_id = '5521' AND outcome = 'skipped_not_failed'" 1 40 \
  && pass "[14] a second request for the same order changes nothing" \
  || fail "[14] second request not skipped"

hr
echo "  passed: $PASS"; echo "  failed: $FAIL"
rm -f .env
if [ "$FAIL" -ne 0 ]; then
  docker compose logs --tail=60 investigation-agent orders orders-replay alerthooks ops-query otel-collector prometheus
  exit 1
fi
