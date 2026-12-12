#!/usr/bin/env bash
# Publish one confirmation to orders.confirmed exactly as Checkout would and
# print its partition and offset (Listing 5.8, #B).
#   ./scripts/send_order_confirmed.sh 5521 --shipping-tier standard --note "..."
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.send_order_confirmed "$@"
