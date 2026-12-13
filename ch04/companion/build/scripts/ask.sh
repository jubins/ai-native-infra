#!/usr/bin/env bash
# Send one text request to /agent/query as the support assistant (Listing 4.9, #B).
#   ./scripts/ask.sh "Why was I charged twice for order 1234?"
set -euo pipefail
cd "$(dirname "$0")/.."
token="${DEV_TOKEN:-$(grep '^DEV_TOKEN=' .env | cut -d= -f2-)}"
text="${1:-Why was I charged twice for order 1234?}"
body="$(python3 -c 'import json,sys; print(json.dumps({"text": sys.argv[1]}))' "$text")"
curl -si -X POST localhost:8080/agent/query \
  -H "Authorization: Bearer ${token}" \
  -d "$body"
echo
