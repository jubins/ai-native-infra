#!/usr/bin/env bash
# Tokens and latency of every model call in the run, read from model_usage (listing 6.7, #C).
#   ./scripts/measure_run.sh           report
#   ./scripts/measure_run.sh --reset   clear before a new measured run
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm -T tools python -m tools.measure_run "$@"
