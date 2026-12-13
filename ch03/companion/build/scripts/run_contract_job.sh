#!/usr/bin/env bash
# Listing 3.12 #A: run the contract job (Listing 3.6) once for one service.
#   ./scripts/run_contract_job.sh catalog              diff against the published bundle
#   ./scripts/run_contract_job.sh catalog --base none  diff against an empty contract
# Drafts the overlay, runs the checks and prints the review link. Approve the
# review in the local review UI (http://localhost:8090) to publish a bundle.
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# -ge 1 ] || { echo "usage: $0 <service> [--base bundle|none]"; exit 2; }
docker compose run --rm contract-job python -m contract_job.main run "$@"
