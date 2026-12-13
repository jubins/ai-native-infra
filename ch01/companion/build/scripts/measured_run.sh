#!/usr/bin/env bash
# One fresh, complete run with the real key in .env, for the chapter's numbers.
#   1. fresh stack, including the Listing 1.1 gateway (anti-pattern profile)
#   2. 500 requests through the table gateway on version 1 (with the /payments misroute)
#   3. one control-plane run: one ask_model call, validated against Table 1.2
#   4. 500 requests through the table gateway on the new table
#   5. 50 requests through the model-in-path gateway (one model call each)
#   6. the autoscaler on the section 1.5.2 cases (two model calls)
#   7. the report
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "copy .env.example to .env and set MODEL_API_KEY"; exit 1; }
grep -q '^MODEL_API_KEY=.\+' .env || { echo "MODEL_API_KEY is empty in .env"; exit 1; }

docker compose --profile anti-pattern down -v >/dev/null 2>&1 || true
docker compose --profile anti-pattern up -d --build
for _ in $(seq 1 60); do
  curl -fsS localhost:8080/__gateway/health >/dev/null 2>&1 && \
  curl -fsS localhost:8081/__gateway/health >/dev/null 2>&1 && break; sleep 1
done
./scripts/measure_run.sh --reset

echo; echo "== 1. table gateway, version 1 =="
./scripts/send_requests.sh --count 500 --quiet
sleep 2
echo; echo "== 2. control-plane run =="
./scripts/refresh_routing_table.sh
sleep 4      # the gateway reloads the table every TABLE_RELOAD_S (2 s)
echo; echo "== 3. table gateway, new table =="
./scripts/send_requests.sh --count 500 --quiet
echo; echo "== 4. model-in-path gateway (Listing 1.1) =="
./scripts/send_requests.sh --gateway http://gateway-in-path:8081 --count 50 --concurrency 2 --quiet
echo; echo "== 5. autoscaler (Listing 1.3) =="
./scripts/run_autoscaler.sh
sleep 2

echo; ./scripts/show_table.sh
echo; ./scripts/show_audit.sh
echo; ./scripts/measure_run.sh
