#!/usr/bin/env bash
# ci_smoke.sh: asserting checks for the chapter 3 build, with no API keys.
# The contract job and the agent client use the deterministic `fake` model,
# catalog search uses the `fake` embedder. The fallback checks point catalog
# search and the contract job at the real providers with invalid keys.
set -euo pipefail
cd "$(dirname "$0")"

PASS=0; FAIL=0
pass() { echo -e "\033[32m✓  $*\033[0m"; PASS=$((PASS + 1)); }
fail() { echo -e "\033[31m✗  $*\033[0m"; FAIL=$((FAIL + 1)); }
hr()   { printf '\n%s\n' "------------------------------------------------------------"; }
sql()  { docker compose exec -T postgres psql -U platform -d platform -tAc "$1"; }
jqr()  { python3 -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {}, {'d': d}))" "$1"; }
seen_search() { docker compose exec -T catalog python -c \
  "import httpx; print(httpx.get('http://localhost:8001/internal/stats').json().get('/catalog/search', 0))"; }
bundle_served() { curl -s localhost:8080/health | jqr 'd["bundle"]'; }
wait_bundle() {   # wait_bundle <version> <seconds>
  for _ in $(seq 1 "$2"); do [ "$(bundle_served)" = "$1" ] && return 0; sleep 1; done; return 1
}

# Keep a developer's own .env (with real keys) safe: set it aside, restore on exit.
if [ -f .env ] && [ ! -f .env.smoke-backup ]; then mv .env .env.smoke-backup; fi
restore_env() { rm -f .env; if [ -f .env.smoke-backup ]; then mv .env.smoke-backup .env; fi; }
trap restore_env EXIT

cat > .env <<'ENV'
MODEL_PROVIDER=fake
EMBEDDING_PROVIDER=fake
EMBEDDING_MODEL=fake-bow-256
BUNDLE_REFRESH_S=2
ENV

docker compose down -v >/dev/null 2>&1 || true
docker compose up -d --build
./scripts/wait_ready.sh

hr
[ "$(bundle_served)" = "None" ] && pass "[1] before the first publish the gateway serves no bundle" \
  || fail "[1] unexpected bundle before publish: $(bundle_served)"

hr
out=$(./scripts/run_contract_job.sh catalog 2>&1); echo "$out"
echo "$out" | grep -q "review 1 opened (additive; checks passed)" \
  && pass "[2] contract job drafted the overlay and its checks passed" \
  || fail "[2] contract job did not open a passing review"
out=$(./scripts/approve_review.sh latest 2>&1); echo "$out"
echo "$out" | grep -q "published bundle 1" && wait_bundle 1 30 \
  && pass "[3] approval published bundle 1 and the gateway loaded it" \
  || fail "[3] bundle 1 not served"

hr
before=$(seen_search)
resp=$(curl -s -w '\n%{http_code}' "localhost:8080/catalog/search?q=a")
code=$(echo "$resp" | tail -1); body=$(echo "$resp" | head -1); echo "    $code $body"
[ "$code" = "422" ] \
  && [ "$(echo "$body" | jqr 'd["type"], d["field"], d["retryable"]')" = "('validation_error', 'q', False)" ] \
  && echo "$body" | jqr 'd["hint"]' | grep -q "2 characters" \
  && pass "[4] q=a: 422 validation_error, field q, hint names the two-character minimum" \
  || fail "[4] unexpected answer to q=a"
[ "$(seen_search)" = "$before" ] && pass "[5] the catalog service never saw the invalid request" \
  || fail "[5] the invalid request reached the catalog"

hr
body=$(curl -s -G localhost:8080/catalog/search --data-urlencode "q=wool jacket"); echo "    ${body:0:160}..."
[ "$(echo "$body" | jqr 'd["decision"]["strategy"], d["decision"]["fallback_used"], type(d["decision"]["confidence"]).__name__, len(d["results"]) > 0')" = "('semantic', False, 'float', True)" ] \
  && pass "[6] q=wool jacket: results with a semantic decision block" \
  || fail "[6] unexpected search answer"
hdr=$(curl -s -D - -o /tmp/ch03_contract.json localhost:8080/catalog/openapi.json | tr -d '\r' | grep -i '^x-contract-version' || true)
python3 -c "import json; d=json.load(open('/tmp/ch03_contract.json')); q=d['paths']['/catalog/search']['get']['parameters'][0]; assert '2 to 200 characters' in q['description'], q" \
  && [ "$hdr" = "x-contract-version: 1" ] \
  && pass "[7] /catalog/openapi.json serves the merged contract of bundle 1" \
  || fail "[7] merged contract not served ($hdr)"
code=$(curl -s -o /dev/null -w '%{http_code}' localhost:8080/catalog/nope)
[ "$code" = "422" ] && pass "[8] an operation not in the contract is rejected at the gateway" \
  || fail "[8] /catalog/nope returned $code"

hr
out=$(./scripts/agent_call.sh search_catalog q=a --goal "wool jacket" 2>&1); echo "$out" | head -8
echo "$out" | grep -q "attempt 1: GET /catalog/search {'q': 'a'} -> 422" \
  && echo "$out" | grep -q "attempt 2: GET /catalog/search {'q': 'wool jacket'} -> 200" \
  && pass "[9] agent client fixed q from field and hint once, then succeeded" \
  || fail "[9] agent client did not self-correct"

hr
# Same model name as the stored vectors, so search really calls the provider and fails.
printf 'MODEL_PROVIDER=fake\nEMBEDDING_PROVIDER=voyage\nEMBEDDING_MODEL=fake-bow-256\nEMBEDDING_API_KEY=invalid\nBUNDLE_REFRESH_S=2\n' > .env
docker compose up -d --force-recreate --no-deps catalog >/dev/null
./scripts/wait_ready.sh
body=$(curl -s -G localhost:8080/catalog/search --data-urlencode "q=wool jacket"); echo "    ${body:0:160}..."
[ "$(echo "$body" | jqr 'd["decision"]')" = "{'strategy': 'keyword', 'confidence': None, 'fallback_used': True}" ] \
  && [ "$(echo "$body" | jqr 'len(d["results"]) > 0')" = "True" ] \
  && [ "$(sql "SELECT count(*) FROM model_usage WHERE job = 'catalog_search' AND NOT ok")" -ge 1 ] \
  && pass "[10] embedding call failed: keyword search answers, confidence null" \
  || fail "[10] no keyword fallback"

hr
printf 'MODEL_PROVIDER=anthropic\nMODEL_API_KEY=invalid\nEMBEDDING_PROVIDER=fake\nEMBEDDING_MODEL=fake-bow-256\nBUNDLE_REFRESH_S=2\n' > .env
out=$(./scripts/run_contract_job.sh catalog --base none 2>&1); echo "$out"
echo "$out" | grep -q "no draft, write by hand" \
  && pass "[11] invalid model key: the review opens without a draft" \
  || fail "[11] no-draft review not opened"
[ "$(bundle_served)" = "1" ] && [ "$(curl -s -o /dev/null -w '%{http_code}' 'localhost:8080/catalog/search?q=a')" = "422" ] \
  && pass "[12] the gateway keeps serving bundle 1" || fail "[12] bundle changed"
[ "$(sql "SELECT count(*) FROM model_usage WHERE job = 'contract_job' AND NOT ok AND detail = 'http_401'")" -ge 1 ] \
  && pass "[13] the failed model call is recorded in model_usage" || fail "[13] usage not recorded"

hr
sql "INSERT INTO contract_bundles (approved_by, contracts) VALUES ('smoke', '{\"catalog\": {\"merged\": {\"openapi\": \"3.1.0\", \"paths\": {}}}}')" >/dev/null
sql "UPDATE bundle_pointer SET version = 2, moved_by = 'smoke'" >/dev/null
sleep 6
failed=$(curl -s localhost:8080/internal/stats | jqr 'd["failed_bundle"]')
[ "$(bundle_served)" = "1" ] && [ "$failed" = "2" ] \
  && [ "$(curl -s -o /dev/null -w '%{http_code}' 'localhost:8080/catalog/search?q=a')" = "422" ] \
  && pass "[14] a bundle that fails to load is skipped; the gateway keeps bundle 1" \
  || fail "[14] broken bundle handling (served=$(bundle_served) failed=$failed)"
./scripts/rollback_bundle.sh 1 >/dev/null
[ "$(sql "SELECT version FROM bundle_pointer")" = "1" ] \
  && pass "[15] moving the pointer back to bundle 1 undoes the bad publish" || fail "[15] rollback"

hr
./scripts/show_audit.sh
./scripts/measure_run.sh

hr
echo "  passed: $PASS"; echo "  failed: $FAIL"
if [ "$FAIL" -ne 0 ]; then docker compose logs --tail=80 gateway catalog review-ui; exit 1; fi
