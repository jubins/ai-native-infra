.PHONY: help up down clean logs ps exhaust decisions consume measure measured tokens smoke test

help:
	@echo "make up         # docker compose up -d --build (needs .env)"
	@echo "make exhaust    # ./scripts/exhaust_orders_pool.sh"
	@echo "make consume    # read triage.decisions from the beginning"
	@echo "make decisions  # newest rows of the triage_decisions audit table"
	@echo "make measure    # tokens and latency of every model call so far"
	@echo "make measured   # one fresh, complete measured run (real keys)"
	@echo "make tokens     # Table 2.2 token counts (o200k_base)"
	@echo "make test       # unit tests, no services needed"
	@echo "make smoke      # keyless CI checks on the fake provider"
	@echo "make down / clean / logs / ps"

up:
	@test -f .env || (echo "cp .env.example .env and add your keys" && exit 1)
	docker compose up -d --build

down:
	docker compose down

clean:
	docker compose down -v --remove-orphans

logs:
	docker compose logs -f --tail=200 triage orders

ps:
	docker compose ps

exhaust:
	./scripts/exhaust_orders_pool.sh

consume:
	docker compose exec kafka kafka-console-consumer.sh \
	  --bootstrap-server kafka:9092 --topic triage.decisions --from-beginning

decisions:
	./scripts/show_decisions.sh

measure:
	./scripts/measure_run.sh

measured:
	./scripts/measured_run.sh

tokens:
	./scripts/count_tokens.sh

smoke:
	./ci_smoke.sh

test:
	python -m pytest tests -q
