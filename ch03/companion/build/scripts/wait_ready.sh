#!/usr/bin/env bash
# Wait until the gateway, the catalog behind it and the review UI answer.
set -euo pipefail
for _ in $(seq 1 90); do
  if curl -sf localhost:8080/health >/dev/null \
     && curl -sf localhost:8080/catalog/openapi.json >/dev/null \
     && curl -sf localhost:8090/health >/dev/null; then
    exit 0
  fi
  sleep 2
done
echo "stack did not become ready"; exit 1
