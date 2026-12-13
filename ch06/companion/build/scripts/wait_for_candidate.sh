#!/usr/bin/env bash
# Wait until the investigation agent writes a candidate newer than the given id (default 0).
#   ./scripts/wait_for_candidate.sh [after_id] [seconds]
set -euo pipefail
cd "$(dirname "$0")/.."
after="${1:-0}"; limit="${2:-300}"
for _ in $(seq 1 "$limit"); do
  n=$(docker compose exec -T postgres psql -U platform -d platform -tAc \
      "SELECT count(*) FROM incident_candidates WHERE id > $after")
  [ "$n" -ge 1 ] && exit 0
  sleep 1
done
echo "no incident candidate after ${limit}s"; exit 1
