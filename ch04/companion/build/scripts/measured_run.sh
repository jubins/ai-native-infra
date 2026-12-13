#!/usr/bin/env bash
# One fresh, complete measured run for the chapter's numbers, with the real
# keys in .env: new stack, one refresh (version 1), the double-charge question
# twice (miss, then cached), one ambiguous and one unrelated request, a path
# request, the support assistant, then the audit rows and the usage report.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "run ./scripts/setup.sh and add MODEL_API_KEY and EMBEDDING_API_KEY to .env"; exit 1; }
./scripts/setup.sh -q >/dev/null
docker compose down -v >/dev/null 2>&1 || true
docker compose up -d --build
for _ in $(seq 1 60); do curl -sf localhost:8080/health >/dev/null && break; sleep 1; done
./scripts/refresh_route_table.sh
./scripts/measure_run.sh
# Give low-tier embedding accounts (a few requests a minute) time to reset,
# so the gateway's calls below are not rate-limited.
sleep "${RATE_LIMIT_PAUSE_S:-65}"
./scripts/ask.sh "Why was I charged twice for order 1234?"
./scripts/ask.sh "Why was I charged twice for order 1234?"
sleep "${BETWEEN_REQUESTS_S:-21}"
./scripts/ask.sh "What are the charges on my order 1234?"
sleep "${BETWEEN_REQUESTS_S:-21}"
./scripts/ask.sh "What is the weather in Paris tomorrow?"
curl -s -o /dev/null -w "path route GET /orders/1234 -> %{http_code} in %{time_total}s\n" localhost:8080/orders/1234
./scripts/ask_assistant.sh "Why was I charged twice for order 1234?"
./scripts/show_audit.sh
./scripts/measure_run.sh
