#!/usr/bin/env bash
# One measured run for the chapter's 5.6.4 numbers, with the real keys in .env:
# fresh stack, one refresh, order 5521 with its note, then the usage report.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "copy .env.example to .env and add MODEL_API_KEY and EMBEDDING_API_KEY"; exit 1; }
docker compose down -v >/dev/null 2>&1 || true
docker compose up -d --build
./scripts/refresh_route_table.sh
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard \
    --note "Wrong flat number on my account, it is 12B."
./scripts/send_order_confirmed.sh 5525 --shipping-tier standard \
    --note "Cancel this, I ordered the wrong size"
./scripts/send_order_confirmed.sh 5522 --shipping-tier standard
sleep 10
./scripts/show_audit.sh
./scripts/measure_run.sh
