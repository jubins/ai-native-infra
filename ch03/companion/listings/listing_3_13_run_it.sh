# Listing 3.13 Starting the build and checking the contract at the gateway.
# The runnable version is ../build/scripts/run_contract_job.sh.

docker compose up -d --build
./scripts/run_contract_job.sh catalog                           #A
curl -si "localhost:8080/catalog/search?q=a"                    #B

# #A Drafts the overlay, runs the checks and prints the review link. Approve it in the
#    local review UI to publish bundle 1.
# #B A one-character query breaks minLength. The gateway answers with the shared error
#    format.
