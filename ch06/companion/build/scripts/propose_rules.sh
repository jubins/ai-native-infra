#!/usr/bin/env bash
# Run the rule proposer once: one model call, then the backtest (listing 6.2).
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm -T rule-proposer
docker compose exec -T postgres psql -U platform -d platform -c \
  "SELECT id, status, pages_before, pages_after, window_days, reason FROM rule_proposals ORDER BY id DESC LIMIT 3;"
