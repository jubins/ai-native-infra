#!/usr/bin/env bash
# Section 1.4's call counts: one model call per request versus one per run.
#   ./scripts/calls_per_day.sh                 4,000 requests/s, every five minutes
#   ./scripts/calls_per_day.sh --rps 24000
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm --no-deps tools python -m tools.calls_per_day "$@"
