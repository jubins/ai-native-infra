#!/usr/bin/env bash
# One measured run for the chapter's 5.6.4 numbers, with the real keys in .env:
# fresh stack, one refresh, order 5521 with its note, then the usage report.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "copy .env.example to .env and add MODEL_API_KEY and EMBEDDING_API_KEY"; exit 1; }
docker compose down -v >/dev/null 2>&1 || true
docker compose up -d --build
./scripts/refresh_route_table.sh
./scripts/measure_run.sh
# Give low-tier embedding accounts (a few requests a minute) time to reset,
# so the router's calls below are not rate-limited.
sleep "${RATE_LIMIT_PAUSE_S:-65}"
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard \
    --note "Wrong flat number on my account, it is 12B."
sleep "${BETWEEN_EVENTS_S:-21}"
./scripts/send_order_confirmed.sh 5525 --shipping-tier standard \
    --note "Cancel this, I ordered the wrong size"
./scripts/send_order_confirmed.sh 5522 --shipping-tier standard
sleep 15
./scripts/show_audit.sh
for t in orders.address_correction_requested fulfillment.results fulfillment.failed; do
  echo "--- $t"
  docker compose exec -T kafka kafka-console-consumer.sh --bootstrap-server kafka:9092 \
      --topic "$t" --from-beginning --timeout-ms 5000 2>/dev/null || true
done
./scripts/measure_run.sh
