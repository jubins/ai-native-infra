#!/usr/bin/env bash
# ci_smoke.sh: asserting checks for the chapter 2 build, with no API keys.
# The worker runs on the deterministic `fake` model and embedding providers.
# The fallback check points the worker at the real Anthropic API with an
# invalid key, as section 2.7.5 describes.
set -euo pipefail
cd "$(dirname "$0")"

PASS=0; FAIL=0
pass() { echo -e "\033[32m✓  $*\033[0m"; PASS=$((PASS + 1)); }
fail() { echo -e "\033[31m✗  $*\033[0m"; FAIL=$((FAIL + 1)); }
hr()   { printf '\n%s\n' "------------------------------------------------------------"; }
sql()  { docker compose exec -T postgres psql -U platform -d ops -tAc "$1"; }
topic() { docker compose exec -T kafka kafka-console-consumer.sh --bootstrap-server kafka:9092 \
            --topic "$1" --from-beginning --timeout-ms 8000 2>/dev/null || true; }
produce() { printf '%s\n' "$1" | docker compose exec -T kafka kafka-console-producer.sh \
              --bootstrap-server kafka:9092 --topic logs.errors >/dev/null; }
wait_for() {   # wait_for "<sql returning a count>" <expected-min> <seconds>
  for _ in $(seq 1 "$3"); do
    [ "$(sql "$1")" -ge "$2" ] 2>/dev/null && return 0; sleep 1
  done; return 1
}
cleanup() { rm -f .env; }
trap cleanup EXIT

cat > .env <<'ENV'
MODEL_PROVIDER=fake
TRIAGE_MODEL=fake
TRIAGE_EFFORT=low
EMBEDDING_PROVIDER=fake
EMBEDDING_MODEL=fake-bow-1024
ENV

docker compose down -v --remove-orphans >/dev/null 2>&1 || true
docker compose up -d --build
for _ in $(seq 1 60); do curl -sf http://localhost:8080/health >/dev/null && break; sleep 2; done

hr
[ "$(sql "SELECT count(*) FROM incidents WHERE embedding_model = 'fake-bow-1024'")" = "12" ] \
  && pass "[1] twelve confirmed incidents embedded (vector(1024))" \
  || fail "[1] incidents not seeded"
if docker compose exec -T -e PGPASSWORD=triage postgres psql -h 127.0.0.1 -U triage -d ops -tAc \
     "INSERT INTO incidents (summary, service, category, confirmed_by, embedding, embedding_model)
      SELECT summary, service, category, 'triage', embedding, embedding_model FROM incidents LIMIT 1" \
     >/dev/null 2>&1; then
  fail "[2] the triage role could write to incidents"
else
  pass "[2] the triage role has no write access to incidents"
fi
code=$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:8080/products?q=coat")
[ "$code" = "200" ] && pass "[3] gateway -> catalog answers" || fail "[3] catalog via gateway: HTTP $code"
code=$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:8080/orders/4471")
[ "$code" = "200" ] && pass "[4] gateway -> orders answers" || fail "[4] orders via gateway: HTTP $code"

hr
HOLD_S=30 LOAD_S=20 ./scripts/exhaust_orders_pool.sh
wait_for "SELECT count(*) FROM triage_decisions WHERE category = 'db_pool_exhausted' AND service = 'orders'" 1 60 \
  && pass "[5] decision written for the orders pool exhaustion" || fail "[5] no decision for orders"
row=$(sql "SELECT source || ',' || severity || ',' || service || ',' || category FROM triage_decisions WHERE service = 'orders' ORDER BY id LIMIT 1")
echo "    decision: $row"
[ "$row" = "model,SEV2,orders,db_pool_exhausted" ] \
  && pass "[6] model decision: SEV2, orders, db_pool_exhausted" || fail "[6] unexpected decision: $row"
sleep 5
counts=$(sql "SELECT c.lines || ',' || count(d.id) FROM triage_line_counts c JOIN triage_decisions d USING (signature) WHERE d.service = 'orders' GROUP BY c.lines")
echo "    lines,decisions for the signature: $counts"
[[ "${counts%%,*}" -ge 2 && "${counts##*,}" = "1" ]] \
  && pass "[7] one decision however many lines (${counts%%,*} lines)" \
  || fail "[7] expected many lines and one decision: $counts"
topic triage.decisions | grep -q '"source": "model"' \
  && pass "[8] decision on triage.decisions" || fail "[8] nothing on triage.decisions"
audit=$(sql "SELECT (tool_calls::text LIKE '%pool_metrics%' AND tool_calls::text LIKE '%recent_deploys%' AND tool_calls::text LIKE '%incident-search%')::text
               || ',' || (cardinality(retrieved_incident_ids) > 0)::text
               || ',' || (skills_loaded ? 'pool-exhaustion')::text
               || ',' || (prompt_version <> '' AND raw_response <> '')::text
             FROM triage_decisions WHERE service = 'orders' ORDER BY id LIMIT 1")
[ "$audit" = "true,true,true,true" ] \
  && pass "[9] audit row: tool calls, retrieved IDs, skill and prompt versions, raw response" \
  || fail "[9] audit row incomplete: $audit"
[ "$(sql "SELECT count(*) FROM model_usage WHERE kind = 'generate' AND ok")" -ge 3 ] \
  && pass "[10] every model call recorded in model_usage" || fail "[10] no usage rows"
./scripts/measure_run.sh >/tmp/ch02_measure.txt && grep -q "Per model decision" /tmp/ch02_measure.txt \
  && pass "[11] measure_run.sh prints the report" || fail "[11] measure_run.sh failed"

hr
produce "$(date -u +%Y-%m-%dT%H:%M:%SZ) checkout-pod-k22 ERROR timeout acquiring a connection from the pool route=/checkout/carts db=checkout trace=9e107d9d372bb6826bd81d3542a419d6 waiting=88 idle=0"
wait_for "SELECT count(*) FROM triage_decisions WHERE service = 'checkout'" 1 30 || true
row=$(sql "SELECT severity || ',' || sev1_floor_applied || ',' || source FROM triage_decisions WHERE service = 'checkout' ORDER BY id LIMIT 1")
[ "$row" = "SEV1,true,model" ] \
  && pass "[12] SEV1 hook raised the checkout decision to SEV1" || fail "[12] SEV1 floor: $row"

hr
cat > .env <<'ENV'
MODEL_PROVIDER=anthropic
MODEL_API_KEY=invalid
TRIAGE_EFFORT=low
EMBEDDING_PROVIDER=fake
EMBEDDING_MODEL=fake-bow-1024
ENV
docker compose up -d --force-recreate --no-deps triage
sleep 5
produce "$(date -u +%Y-%m-%dT%H:%M:%SZ) catalog-pod-m31 ERROR upstream search timed out trace=2fd4e1c67a2d28fced849ee1bb76e739 elapsed_ms=5004"
wait_for "SELECT count(*) FROM triage_decisions WHERE service = 'catalog'" 1 40 || true
row=$(sql "SELECT source || ',' || category || ',' || coalesce(reason, '') FROM triage_decisions WHERE service = 'catalog' ORDER BY id LIMIT 1")
echo "    fallback: $row"
[[ "$row" == fallback,upstream_timeout,ProviderError:\ 401* ]] \
  && pass "[13] invalid key: source fallback, reason records the 401, category from the rules" \
  || fail "[13] fallback not recorded: $row"
code=$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:8080/products?q=coat")
[ "$code" = "200" ] && pass "[14] request path unaffected while triage falls back" \
  || fail "[14] catalog via gateway: HTTP $code"

hr
echo "  passed: $PASS"; echo "  failed: $FAIL"
if [ "$FAIL" -ne 0 ]; then docker compose logs --tail=80 triage seed-incidents orders; exit 1; fi
