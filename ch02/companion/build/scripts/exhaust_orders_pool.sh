#!/usr/bin/env bash
# Listing 2.13: exhaust the orders connection pool.
# Opens 25 long-running transactions against the orders database through the
# orders service (a daily report query that holds its pooled connection), more
# than its pool of 20 allows. Then keeps ordinary order reads coming in the
# background, so requests queue for a connection, time out after 2 s and log
# ERROR lines to logs.errors while the pool stays full.
#   HOLD_S   seconds each report holds its connection   (default 60)
#   LOAD_S   seconds of background reads                 (default 30)
#   RATE     reads started per second                    (default 60)
set -euo pipefail
GATEWAY_URL=${GATEWAY_URL:-http://localhost:8080}
HOLD_S=${HOLD_S:-60}
LOAD_S=${LOAD_S:-30}
RATE=${RATE:-60}

for _ in $(seq 1 25); do
  curl -s -o /dev/null "$GATEWAY_URL/orders/reports/daily?hold_s=$HOLD_S" &
done
sleep 1

(
  for _ in $(seq 1 "$LOAD_S"); do
    for _ in $(seq 1 "$RATE"); do
      curl -s -o /dev/null --max-time 10 "$GATEWAY_URL/orders/4471" &
    done
    sleep 1
  done
  wait
) >/dev/null 2>&1 &
disown || true

echo "25 report transactions hold the orders pool (size 20) for ${HOLD_S}s;"
echo "background reads at ${RATE}/s for ${LOAD_S}s. Error lines go to logs.errors."
