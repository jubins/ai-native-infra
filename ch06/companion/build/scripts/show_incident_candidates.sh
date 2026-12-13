#!/usr/bin/env bash
# The newest incident candidates, the pages they annotate and the replays they led to.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm -T tools python -m tools.show_candidates
