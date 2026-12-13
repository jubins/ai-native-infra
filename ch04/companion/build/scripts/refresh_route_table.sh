#!/usr/bin/env bash
# Run the refresher job once (Listing 4.9, #A) so the gateway has a table
# before the first request. Cost: one ask_model call plus one embedding call
# per registry entry.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm refresher
