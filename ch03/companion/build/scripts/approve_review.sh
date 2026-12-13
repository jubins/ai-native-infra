#!/usr/bin/env bash
# Approve a review from the command line, as the review UI's button does.
#   ./scripts/approve_review.sh latest
#   ./scripts/approve_review.sh 3 --approver "Jane Doe"   (breaking changes need a name)
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m contract_job.main approve "${1:-latest}" "${@:2}"
