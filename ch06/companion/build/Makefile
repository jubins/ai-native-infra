.PHONY: help up down clean logs ps exhaust send candidates query measure propose smoke test

help:
	@echo "make up          # docker compose up -d --build"
	@echo "make exhaust     # 25 long transactions against the Orders pool of 20"
	@echo "make send        # send order 5521 as Checkout would"
	@echo "make candidates  # incident candidates, pages and replays"
	@echo "make query       # ask /ops/query why /orders requests are failing"
	@echo "make measure     # tokens and latency of every model call so far"
	@echo "make propose     # run the rule proposer once"
	@echo "make smoke       # keyless CI checks"
	@echo "make test        # unit tests, no services needed"
	@echo "make down / clean / logs / ps"

up:
	docker compose up -d --build

down:
	docker compose down

clean:
	docker compose down -v

logs:
	docker compose logs -f --tail=200 investigation-agent orders-replay ops-query alerthooks

ps:
	docker compose ps

exhaust:
	./scripts/exhaust_orders_pool.sh

send:
	./scripts/send_order_confirmed.sh 5521 --shipping-tier standard

candidates:
	./scripts/show_incident_candidates.sh

query:
	curl -s localhost:8090/ops/query \
	  -d '{"question": "Why are /orders requests failing in the last 15 minutes?"}'

measure:
	./scripts/measure_run.sh

propose:
	./scripts/propose_rules.sh

smoke:
	./ci_smoke.sh

test:
	cd app && EMBEDDING_PROVIDER=fake python -m pytest ../tests -q
