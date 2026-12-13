#!/usr/bin/env bash
# Move the bundle pointer back to an earlier version (section 3.4.3).
#   ./scripts/rollback_bundle.sh 1
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# -eq 1 ] || { echo "usage: $0 <bundle-version>"; exit 2; }
docker compose run --rm tools python -m contract_job.main rollback "$1"
