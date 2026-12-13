#!/usr/bin/env bash
# ci_smoke.sh: asserting checks for the chapter 4 build, with no API keys.
# The gateway and the refresher run on the deterministic `fake` embedder, the
# refresher's ask_model call uses the `fake` model (an empty, valid proposal),
# and the fallback check points the gateway at the real embedding provider
# with an invalid key.
set -euo pipefail
cd "$(dirname "$0")"

PASS=0; FAIL=0
pass() { echo -e "\033[32m✓  $*\033[0m"; PASS=$((PASS + 1)); }
fail() { echo -e "\033[31m✗  $*\033[0m"; FAIL=$((FAIL + 1)); }
hr()   { printf '\n%s\n' "------------------------------------------------------------"; }
sql()  { docker compose exec -T postgres psql -U platform -d ops -tAc "$1"; }
ask()  {   # ask "<text>" [token] -> writes headers to /tmp/ch04_h, body to /tmp/ch04_b
  curl -s -D /tmp/ch04_h -o /tmp/ch04_b -X POST localhost:8080/agent/query \
    -H "Authorization: Bearer ${2:-$DEV}" \
    -d "$(python3 -c 'import json,sys; print(json.dumps({"text": sys.argv[1]}))' "$1")"
}
field() { python3 -c 'import json,sys; d=json.load(open("/tmp/ch04_b")); print(eval(sys.argv[1]))' "$1"; }
mcp()  {   # mcp <token> <method> <Mcp-Name header> <json body> -> prints "<status> <body>"
  curl -s -w '\n%{http_code}' -X POST localhost:8080/mcp -H "Authorization: Bearer $1" \
    -H "MCP-Protocol-Version: 2026-07-28" -H "Mcp-Method: $2" ${3:+-H "Mcp-Name: $3"} -d "$4"
}
wait_health() {
  for _ in $(seq 1 60); do curl -sf localhost:8080/health >/dev/null && return 0; sleep 1; done
  return 1
}

DEV=dev_ci_token
STORE=store_ci_token
cat > .env <<ENV
MODEL_PROVIDER=fake
EMBEDDING_PROVIDER=fake
EMBEDDING_MODEL=fake-bow-1024
DEV_TOKEN=$DEV
STOREFRONT_TOKEN=$STORE
ENV

docker compose up -d --build
wait_health || { echo "gateway did not come up"; docker compose logs --tail=60; exit 1; }
sleep 3   # MCP servers
./scripts/refresh_route_table.sh

hr
[ "$(sql "SELECT version FROM route_table_pointer WHERE name = 'current'")" = "1" ] \
  && [ "$(sql "SELECT count(*) FROM capabilities WHERE table_version = 1")" = "10" ] \
  && [ "$(sql "SELECT count(*) FROM capabilities WHERE vector_dims(embedding) = 1024")" = "10" ] \
  && pass "[1] route table version 1 published: 10 entries with vector(1024)" \
  || fail "[1] route table version 1 not published"
[ "$(sql "SELECT status FROM route_proposals ORDER BY id DESC LIMIT 1")" = "accepted" ] \
  && pass "[2] the proposal is recorded with its validation result" \
  || fail "[2] no proposal row"
sleep 6   # the gateway reloads the table every 5 s

hr
Q="Why was I charged twice for order 1234?"
ask "$Q"
grep -qi '^x-routed-to: orders, checkout' /tmp/ch04_h \
  && pass "[3] X-Routed-To: orders, checkout" || fail "[3] header: $(grep -i x-routed /tmp/ch04_h || echo none)"
[ "$(field 'd["results"]["orders.get_order"]["id"]')" = "1234" ] \
  && [ "$(field 'len(d["results"]["checkout.list_charges"]["items"])')" = "2" ] \
  && pass "[4] body has order 1234 and two charges" || fail "[4] body: $(head -c 300 /tmp/ch04_b)"
row=$(sql "SELECT decision || ',' || array_to_string(targets, ' ') || ',' || table_version FROM routing_audit ORDER BY at DESC LIMIT 1")
[ "$row" = "route,orders.get_order checkout.list_charges,1" ] \
  && pass "[5] routing_audit row with both targets and table version 1" || fail "[5] audit: $row"
[ "$(sql "SELECT count(*) FROM tool_call_audit WHERE via = 'agent_query' AND outcome = 'ok'")" = "2" ] \
  && pass "[6] one tool_call_audit row per MCP call (get_order, list_charges)" \
  || fail "[6] tool calls not audited"
before=$(sql "SELECT count(*) FROM model_usage WHERE job = 'gateway'")
ask "$Q"
after=$(sql "SELECT count(*) FROM model_usage WHERE job = 'gateway'")
[ "$before" = "$after" ] && [ "$(sql "SELECT cache_hit FROM route_timings ORDER BY id DESC LIMIT 1")" = "t" ] \
  && pass "[7] second identical request is a cache hit: no embedding call" \
  || fail "[7] cache miss on the second request ($before -> $after embedding calls)"

hr
ask "my order charges"
[ "$(field 'd["kind"]')" = "clarify" ] && [ "$(field 'len(d["options"])')" = "2" ] \
  && pass "[8] two close scores: the caller is asked to choose" || fail "[8] $(head -c 200 /tmp/ch04_b)"
ask "What is the weather in Paris tomorrow?"
[ "$(field 'd["kind"] + ":" + d["reason"]')" = "fallback:below_threshold" ] \
  && [ "$(sql "SELECT count(*) FROM unrouted_requests")" -ge 2 ] \
  && pass "[9] unrelated text: below_threshold, kept as unrouted for the next refresh" \
  || fail "[9] $(head -c 200 /tmp/ch04_b)"
[ "$(curl -s -o /dev/null -w '%{http_code}' localhost:8080/orders/1234)" = "200" ] \
  && pass "[10] path rule GET /orders/1234 unchanged" || fail "[10] path rule broken"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST localhost:8080/agent/query -d '{"text":"x"}')" = "401" ] \
  && pass "[11] /agent/query without a token: 401" || fail "[11] no 401"

hr
out=$(mcp "$STORE" tools/list "" '{"jsonrpc":"2.0","id":1,"method":"tools/list"}')
echo "$out" | head -1 | python3 -c 'import json,sys; r=json.load(sys.stdin)["result"]; assert sorted(t["name"] for t in r["tools"]) == ["get_product","search_catalog"]; assert r["cacheScope"] == "public" and r["ttlMs"] > 0' \
  && pass "[12] /mcp tools/list: storefront caller sees catalog tools only, with ttlMs and cacheScope" \
  || fail "[12] $out"
out=$(mcp "$STORE" tools/call get_order '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"get_order","arguments":{"order_id":"1234"}}}')
[ "$(echo "$out" | tail -1)" = "403" ] \
  && [ "$(sql "SELECT outcome FROM tool_call_audit WHERE caller = 'storefront-agent' ORDER BY id DESC LIMIT 1")" = "denied:not_on_allowlist" ] \
  && pass "[13] get_order off the storefront allowlist: 403, audited" || fail "[13] $out"
out=$(mcp "$STORE" tools/call search_catalog '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_order","arguments":{"order_id":"1234"}}}')
[ "$(echo "$out" | tail -1)" = "400" ] \
  && pass "[14] Mcp-Name header that differs from the body: rejected by the server" || fail "[14] $out"
out=$(mcp "$DEV" tools/call list_charges '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"list_charges","arguments":{"order_id":"1234"}}}')
[ "$(echo "$out" | tail -1)" = "200" ] && echo "$out" | head -1 | grep -q '"isError":false' \
  && pass "[15] support assistant calls list_charges through /mcp" || fail "[15] $out"

hr
./scripts/refresh_route_table.sh >/dev/null
./scripts/rollback_route_table.sh 1
sleep 6
[ "$(curl -s localhost:8080/health | python3 -c 'import json,sys; print(json.load(sys.stdin)["route_table_version"])')" = "1" ] \
  && pass "[16] version 2 published, then rolled back to 1 by moving the pointer" \
  || fail "[16] rollback not picked up"

hr
# Fallback (section 4.7.5): an invalid embedding key, then restart the gateway.
printf 'MODEL_PROVIDER=fake\nEMBEDDING_PROVIDER=voyage\nEMBEDDING_MODEL=fake-bow-1024\nEMBEDDING_API_KEY=invalid\nDEV_TOKEN=%s\nSTOREFRONT_TOKEN=%s\n' "$DEV" "$STORE" > .env
docker compose up -d --force-recreate gateway
wait_health
ask "$Q"
[ "$(field 'd["kind"] + ":" + d["reason"]')" = "fallback:embedding_timeout" ] \
  && pass "[17] embedding provider failing: the caller is asked to clarify (embedding_timeout)" \
  || fail "[17] $(head -c 200 /tmp/ch04_b)"
[ "$(curl -s -o /dev/null -w '%{http_code}' localhost:8080/orders/1234)" = "200" ] \
  && pass "[18] path-routed requests unaffected" || fail "[18] path rule broken during fallback"
for _ in 1 2 3; do ask "$Q"; done
[ "$(field 'd["reason"]')" = "circuit_open" ] \
  && pass "[19] repeated failures open the circuit: the embedding step is skipped" \
  || fail "[19] breaker did not open: $(head -c 200 /tmp/ch04_b)"

hr
echo "  passed: $PASS"; echo "  failed: $FAIL"
rm -f .env /tmp/ch04_h /tmp/ch04_b
if [ "$FAIL" -ne 0 ]; then docker compose logs --tail=80 gateway mcp-orders mcp-checkout; exit 1; fi
