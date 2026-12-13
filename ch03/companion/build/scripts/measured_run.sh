#!/usr/bin/env bash
# One fresh, complete run with the real keys in .env, for the chapter's numbers:
# fresh stack (index-catalog embeds the products), one contract job with an
# approval, 200 valid searches and 50 invalid ones through the gateway, one
# agent call that corrects itself, then the audit trail and the usage report.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "copy .env.example to .env and add MODEL_API_KEY and EMBEDDING_API_KEY"; exit 1; }
docker compose down -v >/dev/null 2>&1 || true
docker compose up -d --build
./scripts/wait_ready.sh
./scripts/run_contract_job.sh catalog
./scripts/approve_review.sh latest
echo "waiting for the gateway to load the bundle..."
for _ in $(seq 1 30); do
  curl -s localhost:8080/health | grep -q '"bundle":[0-9]' && break; sleep 1
done
queries=("wool jacket" "something for the rain" "warm hat" "shoes for trails" "winter coat"
         "socks" "bag for groceries" "gloves for snow" "light layer for evenings" "day pack")
for i in $(seq 1 200); do
  q="${queries[$((i % ${#queries[@]}))]}"
  curl -s -o /dev/null -G localhost:8080/catalog/search --data-urlencode "q=$q"
done
for _ in $(seq 1 50); do curl -s -o /dev/null "localhost:8080/catalog/search?q=a"; done
curl -si "localhost:8080/catalog/search?q=a"; echo
curl -s -G localhost:8080/catalog/search --data-urlencode "q=wool jacket"; echo
./scripts/agent_call.sh search_catalog q=a --goal "warm wool jacket" || true
./scripts/show_audit.sh
./scripts/measure_run.sh
