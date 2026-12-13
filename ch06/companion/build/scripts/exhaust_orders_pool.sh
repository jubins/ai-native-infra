#!/usr/bin/env bash
# Open 25 long transactions against the Orders pool of 20 (listing 6.7, #A).
#   ./scripts/exhaust_orders_pool.sh [--seconds 75]
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm -T tools python -m tools.exhaust_pool "$@"
