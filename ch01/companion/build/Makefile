.PHONY: help up up-all down clean logs ps refresh send table audit rollback measure measured calls autoscaler ranker smoke test

help:
	@echo "make up          # docker compose up -d --build"
	@echo "make up-all      # also start the Listing 1.1 gateway on :8081"
	@echo "make send        # one request per route through the gateway"
	@echo "make refresh     # one control-plane run (Listing 1.2)"
	@echo "make table       # active routing table and versions"
	@echo "make audit       # routing_audit rows and on-call alerts"
	@echo "make rollback    # back to the previous table version"
	@echo "make measure     # tokens, model latency and gateway overhead so far"
	@echo "make measured    # one fresh measured run (needs MODEL_API_KEY in .env)"
	@echo "make calls / autoscaler / ranker"
	@echo "make smoke       # keyless CI checks (fake provider)"
	@echo "make test        # unit tests, no services needed"
	@echo "make down / clean / logs / ps"

up:
	docker compose up -d --build

up-all:
	docker compose --profile anti-pattern up -d --build

down:
	docker compose --profile anti-pattern down

clean:
	docker compose --profile anti-pattern down -v

logs:
	docker compose logs -f --tail=200 gateway control-plane

ps:
	docker compose ps

send:
	./scripts/send_requests.sh

refresh:
	./scripts/refresh_routing_table.sh

table:
	./scripts/show_table.sh

audit:
	./scripts/show_audit.sh

rollback:
	./scripts/rollback_table.sh

measure:
	./scripts/measure_run.sh

measured:
	./scripts/measured_run.sh

calls:
	./scripts/calls_per_day.sh

autoscaler:
	./scripts/run_autoscaler.sh

ranker:
	./scripts/run_ranker.sh

smoke:
	./ci_smoke.sh

test:
	python -m pytest tests -q
