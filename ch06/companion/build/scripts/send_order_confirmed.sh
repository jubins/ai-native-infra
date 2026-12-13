#!/usr/bin/env bash
# Publish one confirmation to orders.confirmed exactly as Checkout would (listing 6.7, #B).
#   ./scripts/send_order_confirmed.sh 5521 --shipping-tier standard
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm -T -e SERVICE_NAME=checkout tools python -m tools.send_order_confirmed "$@"
