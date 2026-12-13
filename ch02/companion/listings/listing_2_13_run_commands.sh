# Listing 2.13 Starting the platform and triggering a pool exhaustion.
# The runnable version is ../build/scripts/exhaust_orders_pool.sh.

docker compose up -d --build
./scripts/exhaust_orders_pool.sh                                    #A
docker compose exec kafka kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 --topic triage.decisions --from-beginning

# #A Opens 25 long-running transactions against the orders database, more than its
#    pool of 20 allows.
