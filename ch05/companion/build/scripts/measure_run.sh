#!/usr/bin/env bash
# Print the tokens and latency recorded for every model call so far.
#   ./scripts/measure_run.sh           report
#   ./scripts/measure_run.sh --reset   clear before a new measured run
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.measure_run "$@"
