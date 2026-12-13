#!/usr/bin/env bash
# Reviews, bundles and the bundle pointer (Table 3.6, AUDIT).
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools python -m tools.show_audit
