#!/usr/bin/env bash
# ci_smoke.sh: asserting checks for the chapter 5 build, with no API keys.
# The router runs on the deterministic `fake` embedder, the refresher skips
# its ask_model call (MODEL_PROVIDER=none), and the fallback check points the
# router at the real embedding provider with an invalid key.
set -euo pipefail
cd "$(dirname "$0")"

PASS=0; FAIL=0
pass() { echo -e "\033[32m✓  $*\033[0m"; PASS=$((PASS + 1)); }
fail() { echo -e "\033[31m✗  $*\033[0m"; FAIL=$((FAIL + 1)); }
hr()   { printf '\n%s\n' "------------------------------------------------------------"; }
sql()  { docker compose exec -T postgres psql -U platform -d platform -tAc "$1"; }
topic() { docker compose exec -T kafka kafka-console-consumer.sh --bootstrap-server kafka:9092 \
            --topic "$1" --from-beginning --timeout-ms 8000 2>/dev/null || true; }
wait_for() {   # wait_for "<sql returning a count>" <expected-min> <seconds>
  for _ in $(seq 1 "$3"); do
    [ "$(sql "$1")" -ge "$2" ] 2>/dev/null && return 0; sleep 1
  done; return 1
}

cat > .env <<'ENV'
MODEL_PROVIDER=none
EMBEDDING_PROVIDER=fake
EMBEDDING_MODEL=fake-bow-256
ENV

docker compose up -d --build
./scripts/refresh_route_table.sh

hr
[ "$(sql "SELECT count(*) FROM capabilities WHERE kind = 'event_type'")" = "3" ] \
  && pass "[1] registry published: three event types beside gateway entries" \
  || fail "[1] event types missing from capabilities"

hr
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard \
    --note "Wrong flat number on my account, it is 12B."
wait_for "SELECT count(*) FROM routing_audit WHERE order_id = '5521'" 1 30 \
  && pass "[2] audit row written for order 5521" || fail "[2] no audit row for 5521"
row=$(sql "SELECT kind || ',' || array_to_string(topics, ' ') || ',' || priority || ',' || coalesce(source,'') FROM routing_audit WHERE order_id = '5521' ORDER BY id DESC LIMIT 1")
echo "    audit: $row"
[[ "$row" == "route,orders.address_correction_requested,urgent,orders.confirmed/"* ]] \
  && pass "[3] note derived an address-correction event, raised to urgent, source recorded" \
  || fail "[3] unexpected decision: $row"
topic orders.address_correction_requested | grep -q '"order_id": "5521"' \
  && pass "[4] derived event on orders.address_correction_requested" || fail "[4] no derived event"
topic fulfillment.failed | grep -q '"order_id": "5521"' \
  && pass "[4b] fulfillment agent consumed it and published a result event (no model key: needs_person)" \
  || fail "[4b] no result event from the fulfillment agent"
# Which lane starts the order first depends on backlog: on an idle stack the
# normal lane can reach it before the urgent copy arrives. Either way it starts once.
wait_for "SELECT count(*) FROM processed_orders WHERE order_id = '5521'" 1 30 \
  && [ "$(docker compose logs orders 2>/dev/null | grep -c 'order 5521 started')" = "1" ] \
  && pass "[5] Orders started 5521 exactly once ($(sql "SELECT lane FROM processed_orders WHERE order_id = '5521'") lane first)" \
  || fail "[5] 5521 not started exactly once"

hr
./scripts/send_order_confirmed.sh 5522 --shipping-tier standard
wait_for "SELECT count(*) FROM routing_audit WHERE order_id = '5522' AND reason = 'no_note'" 1 30 \
  && pass "[6] no note: no_route, no embedding call" || fail "[6] 5522 not recorded as no_note"
wait_for "SELECT count(*) FROM processed_orders WHERE order_id = '5522' AND lane = 'normal'" 1 30 \
  && pass "[7] Orders processed 5522 on the normal lane" || fail "[7] 5522 not processed"

hr
./scripts/send_order_confirmed.sh 5523 --shipping-tier express
wait_for "SELECT count(*) FROM routing_audit WHERE order_id = '5523' AND priority = 'urgent' AND why = 'rule:express'" 1 30 \
  && topic orders.confirmed.urgent | grep -q '"order_id": "5523"' \
  && wait_for "SELECT count(*) FROM processed_orders WHERE order_id = '5523'" 1 30 \
  && pass "[8] express rule copies 5523 to the urgent lane; it starts once" \
  || fail "[8] 5523 not copied to the urgent lane"

hr
printf 'MODEL_PROVIDER=none\nEMBEDDING_PROVIDER=voyage\nEMBEDDING_API_KEY=invalid\n' > .env
docker compose up -d --force-recreate event-router
sleep 5
./scripts/send_order_confirmed.sh 5524 --shipping-tier standard \
    --note "Please deliver to the side door, the flat number is 4C."
wait_for "SELECT count(*) FROM routing_audit WHERE order_id = '5524' AND reason = 'embedding_unavailable'" 1 40 \
  && pass "[9] embedding failure recorded as embedding_unavailable" || fail "[9] fallback not recorded"
wait_for "SELECT count(*) FROM processed_orders WHERE order_id = '5524'" 1 30 \
  && pass "[10] Orders still processed 5524 with the embedding provider down" || fail "[10] 5524 not processed"
topic orders.notes.retry | grep -q 'orders.confirmed/' \
  && pass "[11] source position waits on orders.notes.retry" || fail "[11] nothing on orders.notes.retry"

hr
echo "  passed: $PASS"; echo "  failed: $FAIL"
rm -f .env
if [ "$FAIL" -ne 0 ]; then docker compose logs --tail=80 event-router orders fulfillment-agent; exit 1; fi
