.PHONY: help up down clean logs ps refresh send measure audit smoke test

help:
	@echo "make up        # docker compose up -d --build"
	@echo "make refresh   # publish a route-table version (refresher job)"
	@echo "make send      # send order 5521 with the flat 12B note"
	@echo "make audit     # newest routing_audit rows and processed orders"
	@echo "make measure   # tokens and latency of every model call so far"
	@echo "make smoke     # keyless CI checks (fake embedder)"
	@echo "make test      # unit tests, no services needed"
	@echo "make down / clean / logs / ps"

up:
	docker compose up -d --build

down:
	docker compose down

clean:
	docker compose down -v

logs:
	docker compose logs -f --tail=200 event-router route-retry orders fulfillment-agent

ps:
	docker compose ps

refresh:
	./scripts/refresh_route_table.sh

send:
	./scripts/send_order_confirmed.sh 5521 --shipping-tier standard \
	    --note "Wrong flat number on my account, it is 12B."

audit:
	./scripts/show_audit.sh

measure:
	./scripts/measure_run.sh

smoke:
	./ci_smoke.sh

test:
	EMBEDDING_PROVIDER=fake python -m pytest tests -q
