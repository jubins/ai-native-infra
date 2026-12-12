#!/usr/bin/env bash
# Listing 1.3 on the two cases of section 1.5.2, and with the model unavailable.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.autoscaler_demo
