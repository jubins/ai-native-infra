#!/usr/bin/env bash
# Run one control-plane cycle now (Listing 1.2): collect misrouted samples,
# ask the model for a table, validate it against Table 1.2, publish or keep.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T control-plane python -m control_plane.main --once
