#!/usr/bin/env bash
# ci_smoke.sh: asserting checks for the chapter 1 build, with no API keys.
# ask_model runs on the deterministic `fake` provider; the fallback checks
# switch it to `none` (no model at all) and take the table store away.
set -euo pipefail
cd "$(dirname "$0")"

PASS=0; FAIL=0
pass() { echo -e "\033[32m✓  $*\033[0m"; PASS=$((PASS + 1)); }
fail() { echo -e "\033[31m✗  $*\033[0m"; FAIL=$((FAIL + 1)); }
hr()   { printf '\n%s\n' "------------------------------------------------------------"; }
sql()  { docker compose exec -T postgres psql -U platform -d platform -tAc "$1"; }
# route <port> <path>  ->  "<status> <backend> v<version>"
route() {
  local h; h=$(curl -s -o /dev/null -D - "localhost:$1$2" | tr -d '\r')
  echo "$(echo "$h" | awk 'NR==1{print $2}') $(echo "$h" | awk -F': ' 'tolower($1)=="x-backend"{print $2}') v$(echo "$h" | awk -F': ' 'tolower($1)=="x-table-version"{print $2}')"
}
wait_route() {   # wait_route <port> <path> <expected> <seconds>
  for _ in $(seq 1 "$4"); do [ "$(route "$1" "$2")" = "$3" ] && return 0; sleep 1; done; return 1
}
refresh() { docker compose exec -T "$@" control-plane python -m control_plane.main --once | tail -1; }

printf 'MODEL_PROVIDER=fake\n' > .env
docker compose --profile anti-pattern up -d --build
for _ in $(seq 1 60); do curl -fsS localhost:8080/__gateway/health >/dev/null 2>&1 && break; sleep 1; done

hr
r=$(route 8080 /catalog/123); echo "    /catalog/123 -> $r"
[ "$r" = "200 catalog v1" ] && pass "[1] fast path: /catalog routed by table v1" || fail "[1] got $r"
r=$(route 8080 /payments/1234); echo "    /payments/1234 -> $r"
[ "$r" = "404 orders v1" ] && pass "[2] seeded misroute: /payments goes to Orders and 404s" || fail "[2] got $r"
docker compose run --rm tools python -m tools.send_requests --count 30 --quiet
sleep 2
n=$(sql "SELECT count(*) FROM request_log WHERE misrouted AND path = '/payments/1234'")
[ "$n" -ge 3 ] && pass "[3] misrouted requests recorded in request_log ($n)" || fail "[3] only $n misrouted rows"

hr
out=$(refresh); echo "    $out"
[ "$(sql "SELECT version FROM active_table")" = "2" ] \
  && pass "[4] control plane published v2" || fail "[4] active version is not 2"
[ "$(sql "SELECT routes->'routes'->'/payments'->>'backend' FROM routing_tables WHERE version = 2")" = "checkout" ] \
  && pass "[5] v2 moves /payments to Checkout, nothing else" || fail "[5] /payments not moved"
row=$(sql "SELECT valid, published_version, jsonb_array_length(telemetry_sample) > 0, proposed_table IS NOT NULL, changed_routes::text FROM routing_audit ORDER BY id DESC LIMIT 1")
echo "    audit: $row"
[ "$row" = 't|2|t|t|["/payments"]' ] \
  && pass "[6] audit row: sample, full table, validation result, published version" || fail "[6] audit row $row"
wait_route 8080 /payments/1234 "200 checkout v2" 10 \
  && pass "[7] gateway picked up v2 without a restart: /payments -> Checkout" || fail "[7] $(route 8080 /payments/1234)"
[ "$(sql "SELECT count(*) FROM model_usage WHERE job = 'refresh_routing_table' AND outcome = 'ok'")" -ge 1 ] \
  && pass "[8] the model call wrote a usage row" || fail "[8] no usage row"

hr
docker compose run --rm tools python -m tools.rollback 1
wait_route 8080 /payments/1234 "404 orders v1" 10 \
  && pass "[9] rollback to v1 is a pointer change" || fail "[9] $(route 8080 /payments/1234)"
docker compose run --rm tools python -m tools.rollback 2
wait_route 8080 /payments/1234 "200 checkout v2" 10 \
  && pass "[10] and forward again to v2" || fail "[10] $(route 8080 /payments/1234)"

hr
out=$(refresh -e MODEL_PROVIDER=none); echo "    $out"
[ "$(sql "SELECT version FROM active_table")" = "2" ] && \
[ "$(sql "SELECT model_answered FROM routing_audit ORDER BY id DESC LIMIT 1")" = "f" ] \
  && pass "[11] no model: the last published table stays active, run audited" || fail "[11] fallback failed"
sql "UPDATE routing_tables SET published_at = now() - interval '31 minutes'; UPDATE routing_audit SET created_at = now() - interval '31 minutes'" >/dev/null
out=$(refresh -e MODEL_PROVIDER=none)
[ "$(sql "SELECT count(*) FROM alerts WHERE kind = 'no_valid_proposal'")" = "1" ] \
  && pass "[12] no valid proposal for 30 minutes: platform on-call alerted" || fail "[12] no alert"

hr
docker compose stop postgres >/dev/null
sleep 4
r=$(route 8080 /payments/1234); echo "    table store down: /payments/1234 -> $r"
[ "$r" = "200 checkout v2" ] && pass "[13] table store down: gateway keeps the last good table" || fail "[13] got $r"
docker compose start postgres >/dev/null
for _ in $(seq 1 30); do sql "SELECT 1" >/dev/null 2>&1 && break; sleep 1; done

hr
for _ in $(seq 1 30); do curl -fsS localhost:8081/__gateway/health >/dev/null 2>&1 && break; sleep 1; done
r=$(route 8081 /payments/1234); echo "    Listing 1.1 gateway, fake model: /payments/1234 -> $r"
[[ "$r" == "200 checkout"* ]] && pass "[14] Listing 1.1: the model picks the backend per request" || fail "[14] got $r"
printf 'MODEL_PROVIDER=none\n' > .env
docker compose --profile anti-pattern up -d --force-recreate gateway-in-path >/dev/null
for _ in $(seq 1 30); do curl -fsS localhost:8081/__gateway/health >/dev/null 2>&1 && break; sleep 1; done
r=$(route 8081 /payments/1234); echo "    Listing 1.1 gateway, no model: /payments/1234 -> $r"
[[ "$r" == "502 "* ]] && pass "[15] Listing 1.1 with the model down: the gateway is down too" || fail "[15] got $r"
r=$(route 8080 /payments/1234)
[ "$r" = "200 checkout v2" ] && pass "[16] the table gateway is unaffected" || fail "[16] got $r"

hr
out=$(docker compose run --rm --no-deps tools python -m tools.calls_per_day)
echo "$out" | grep -q '345,600,000' && echo "$out" | grep -q ' 288 ' \
  && pass "[17] calls per day: 345,600,000 versus 288" || fail "[17] $out"
out=$(docker compose run --rm --no-deps tools python -m tools.ranker_demo)
echo "$out" | grep -q 'sku-101  popularity 6.00' && echo "$out" | grep -q 'sku-102  popularity 3.50' \
  && pass "[18] Listing 1.4: scores 6 and 3.5 after five days" || fail "[18] $out"
out=$(docker compose run --rm -e MODEL_PROVIDER=fake tools python -m tools.autoscaler_demo)
echo "$out"
[ "$(echo "$out" | grep -c 'should_scale_up')" = "3" ] \
  && echo "$out" | grep -A2 'nightly batch' | grep 'should_scale_up' | grep -q 'scale_up=False' \
  && echo "$out" | grep -A2 'model unavailable' | grep -q 'static rule' \
  && pass "[19] Listing 1.3: reasons over context, static rule when the model is unavailable" \
  || fail "[19] autoscaler output unexpected"

hr
echo "  passed: $PASS"; echo "  failed: $FAIL"
rm -f .env
if [ "$FAIL" -ne 0 ]; then docker compose --profile anti-pattern logs --tail=60; exit 1; fi
