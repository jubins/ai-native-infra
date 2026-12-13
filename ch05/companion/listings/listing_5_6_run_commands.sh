# Listing 5.6 Starting the build and sending a confirmation with a note.
# The runnable version is ../build/scripts/send_order_confirmed.sh.

docker compose up -d --build
./scripts/refresh_route_table.sh                                    #A
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard \
    --note "Wrong flat number on my account, it is 12B."            #B
./scripts/show_audit.sh
./scripts/measure_run.sh                                            #C

# #A Publishes the first route table. The router needs one before the first event
#    arrives.
# #B Publishes to orders.confirmed exactly as Checkout would.
# #C Prints the tokens and latency of every model call in the run.
