#!/usr/bin/env bash
# Run the refresher job once and publish a route-table version (Listing 5.8, #A).
# Cost: one ask_model call plus one embedding call per registry entry.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm refresher
