#!/usr/bin/env bash
# Print tokens and latency for every model and embedding call so far, per
# decision and per signature, from model_usage and triage_decisions.
#   ./scripts/measure_run.sh           report
#   ./scripts/measure_run.sh --reset   clear usage, decisions and line counts
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm -T tools python -m measure_run "$@"
