# Listing 4.9 Starting the build and sending a text request.
# The runnable version is ../build/scripts/ask.sh.

docker compose up -d --build
./scripts/refresh_route_table.sh                                #A
curl -si -X POST localhost:8080/agent/query \
  -H "Authorization: Bearer $DEV_TOKEN" \
  -d '{"text": "Why was I charged twice for order 1234?"}'      #B

# #A Runs the refresher once so the gateway has a table before the first request.
# #B Use the token printed by the setup script. It is scoped to the read-only tools.
