#!/usr/bin/env bash
# Table 2.2: token counts with the o200k_base tokenizer, plus the normalized
# line from section 2.4.1. Add --claude for Claude's counts (uses MODEL_API_KEY).
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm -T tools python -m count_tokens "$@"
