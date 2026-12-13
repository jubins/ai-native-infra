#!/usr/bin/env bash
# One call through the agent client of Listing 3.8.
#   ./scripts/agent_call.sh search_catalog q=a --goal "warm wool jacket"
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m client.main "$@"
