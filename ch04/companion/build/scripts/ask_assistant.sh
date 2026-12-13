#!/usr/bin/env bash
# The support assistant: asks /agent/query, then Claude writes the reply the
# customer reads. Falls back to a fixed template without a model key.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.assistant "${1:-Why was I charged twice for order 1234?}"
