#!/usr/bin/env bash
# One fresh, complete run for the chapter's measured numbers, with the real
# keys in .env: a new stack, the Listing 2.13 commands, then the decision,
# the audit rows and the usage report. Optional: --fallback also runs the
# invalid-key check from section 2.7.5 at the end.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "copy .env.example to .env and add MODEL_API_KEY and EMBEDDING_API_KEY"; exit 1; }
grep -q '^MODEL_PROVIDER=fake' .env && { echo ".env uses the fake provider; set a real one"; exit 1; }

docker compose down -v --remove-orphans >/dev/null 2>&1 || true
docker compose up -d --build                                        # Listing 2.13
until curl -sf http://localhost:8080/health >/dev/null; do sleep 1; done
docker compose logs seed-incidents | tail -2
sleep 3
date -u +"start: %H:%M:%S"
./scripts/exhaust_orders_pool.sh                                    # Listing 2.13

echo "waiting up to 60s for the decision..."
for _ in $(seq 1 60); do
  n=$(docker compose exec -T postgres psql -U platform -d ops -tAc "SELECT count(*) FROM triage_decisions")
  [ "$n" -ge 1 ] && break; sleep 1
done
sleep 10      # let more lines arrive, to show they reuse the cached decision
echo; echo "triage.decisions:"
docker compose exec -T kafka kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 --topic triage.decisions --from-beginning \
  --timeout-ms 5000 2>/dev/null || true                             # Listing 2.13
echo
./scripts/show_decisions.sh
./scripts/measure_run.sh

if [ "${1:-}" = "--fallback" ]; then
  echo; echo "== fallback check: invalid MODEL_API_KEY (section 2.7.5)"
  cp .env .env.measured
  sed -i.bak 's|^MODEL_API_KEY=.*|MODEL_API_KEY=invalid|' .env && rm -f .env.bak
  docker compose up -d --force-recreate triage
  sleep 8
  docker compose exec -T redis redis-cli FLUSHALL >/dev/null    # forget the cached decision
  HOLD_S=20 LOAD_S=5 RATE=10 ./scripts/exhaust_orders_pool.sh
  sleep 15
  ./scripts/show_decisions.sh 3
  mv .env.measured .env
  docker compose up -d --force-recreate triage
fi
