#!/usr/bin/env bash
# Print the measured numbers: tokens and latency of every model call, and the
# gateway's overhead per request.
#   ./scripts/measure_run.sh           report
#   ./scripts/measure_run.sh --reset   clear before a new measured run
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.measure_run "$@"
