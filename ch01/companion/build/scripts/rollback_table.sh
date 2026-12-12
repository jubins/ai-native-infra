#!/usr/bin/env bash
# Point the gateway at an earlier table version (#C in Listing 1.2).
#   ./scripts/rollback_table.sh        the version before the active one
#   ./scripts/rollback_table.sh 1      version 1
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.rollback "$@"
