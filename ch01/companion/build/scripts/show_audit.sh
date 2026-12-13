#!/usr/bin/env bash
# Newest routing_audit rows and on-call alerts (Table 1.2, AUDIT and FALLBACK).
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm tools sh -c "python -m tools.show audit $* && echo && python -m tools.show alerts"
