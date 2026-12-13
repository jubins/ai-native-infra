#!/usr/bin/env bash
# Move the current route-table pointer back to an earlier version (Listing 4.2, #D).
#   ./scripts/rollback_route_table.sh 1
set -euo pipefail
cd "$(dirname "$0")/.."
[ -n "${1:-}" ] || { echo "usage: $0 <version>"; exit 1; }
docker compose run --rm tools python -m tools.rollback "$1"
