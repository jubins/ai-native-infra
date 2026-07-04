#!/usr/bin/env bash
# bring_up_build.sh — build the health checker image and run the test harness.
#
# Run from ch01/companion/build/:
#
#   export GEMINI_API_KEY="your-key-here"   # optional; fallback runs without it
#   bash bring_up_build.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [ -z "${GEMINI_API_KEY:-}" ]; then
    echo "Note: GEMINI_API_KEY not set — assessments will use the deterministic fallback."
    export GEMINI_API_KEY="unset"
fi

echo "Building health_checker image..."
docker build -t health_checker "$SCRIPT_DIR/health_checker"

echo ""
echo "Running Listing 1.9 test harness..."
echo ""
docker run --rm \
    -e GEMINI_API_KEY="$GEMINI_API_KEY" \
    health_checker
