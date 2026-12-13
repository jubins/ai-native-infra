#!/usr/bin/env bash
# Create .env from .env.example if it is missing, generate the two caller
# tokens if they are empty, and print the token Listing 4.9 uses.
#   ./scripts/setup.sh                 then run the printed export line
#   eval "$(./scripts/setup.sh -q)"    sets DEV_TOKEN in this shell
set -euo pipefail
cd "$(dirname "$0")/.."
quiet="${1:-}"
[ -f .env ] || cp .env.example .env
token() { python3 -c 'import secrets; print("dev_" + secrets.token_hex(16))'; }
for name in DEV_TOKEN STOREFRONT_TOKEN; do
  if ! grep -q "^${name}=." .env; then
    value="$(token)"
    if grep -q "^${name}=" .env; then
      sed -i.bak "s|^${name}=.*|${name}=${value}|" .env && rm -f .env.bak
    else
      echo "${name}=${value}" >> .env
    fi
  fi
done
dev="$(grep '^DEV_TOKEN=' .env | cut -d= -f2-)"
if [ "$quiet" = "-q" ]; then
  echo "export DEV_TOKEN=${dev}"
else
  echo "DEV_TOKEN is the support assistant's token, scoped to the read-only tools."
  echo "Run this in your shell before Listing 4.9's curl:"
  echo
  echo "  export DEV_TOKEN=${dev}"
  echo
  grep -q '^MODEL_API_KEY=.' .env || echo "Add MODEL_API_KEY to .env (Claude by default)."
  grep -q '^EMBEDDING_API_KEY=.' .env || echo "Add EMBEDDING_API_KEY to .env (Voyage AI by default)."
fi
