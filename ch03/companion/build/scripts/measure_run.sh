#!/usr/bin/env bash
# Print tokens and latency for every model and embedding call so far, and the
# gateway's contract-check timings.
#   ./scripts/measure_run.sh           report
#   ./scripts/measure_run.sh --reset   clear before a new measured run
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.measure_run "$@"
