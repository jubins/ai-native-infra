# Listing 6.7 Starting the stack and investigating a failed order
# Commands from chapter 6. The runnable version lives in ../build/.

docker compose up -d --build
./scripts/exhaust_orders_pool.sh                                      #A
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard       #B
./scripts/show_incident_candidates.sh
curl -s localhost:8090/ops/query \
  -d '{"question": "Why are /orders requests failing in the last 15 minutes?"}'
./scripts/measure_run.sh                                              #C

# #A Opens 25 long transactions against the Orders pool of 20, as in the triage worker's build.
# #B Publishes to orders.confirmed exactly as Checkout would.
# #C Prints the tokens and latency of every model call in the run, read from model_usage.
