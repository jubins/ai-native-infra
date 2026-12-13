#!/usr/bin/env bash
# Listing 1.4 and its fix. No model call.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm --no-deps tools python -m tools.ranker_demo
