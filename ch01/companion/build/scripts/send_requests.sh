#!/usr/bin/env bash
# Send test requests through the gateway.
#   ./scripts/send_requests.sh                       one pass over the seed table's paths
#   ./scripts/send_requests.sh --count 200           200 requests
#   ./scripts/send_requests.sh --path /payments/1234
#   ./scripts/send_requests.sh --gateway http://gateway-in-path:8081 --count 20
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.send_requests "$@"
