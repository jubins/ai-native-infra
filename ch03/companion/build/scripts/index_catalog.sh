#!/usr/bin/env bash
# Embed every product again (one embedding call), e.g. after changing provider.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm index-catalog
