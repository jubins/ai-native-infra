#!/usr/bin/env bash
# The active routing table and every published version.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.show table
