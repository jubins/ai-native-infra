.PHONY: help setup up down clean logs ps refresh ask audit measure measured assistant rollback smoke test

help:
	@echo "make setup      # create .env and print DEV_TOKEN"
	@echo "make up         # docker compose up -d --build"
	@echo "make refresh    # publish a route-table version (refresher job)"
	@echo "make ask        # send the double-charge question to /agent/query"
	@echo "make audit      # newest routing_audit and tool_call_audit rows"
	@echo "make measure    # tokens, latency and per-step timings so far"
	@echo "make measured   # one fresh, complete measured run (needs keys in .env)"
	@echo "make assistant  # the support assistant answers the double-charge question"
	@echo "make rollback V=1   # move the current route-table pointer to version 1"
	@echo "make smoke      # keyless CI checks (fake provider)"
	@echo "make test       # unit tests, no services needed"
	@echo "make down / clean / logs / ps"

setup:
	./scripts/setup.sh

up:
	docker compose up -d --build

down:
	docker compose down

clean:
	docker compose down -v

logs:
	docker compose logs -f --tail=200 gateway mcp-orders mcp-checkout mcp-catalog

ps:
	docker compose ps

refresh:
	./scripts/refresh_route_table.sh

ask:
	./scripts/ask.sh "Why was I charged twice for order 1234?"

audit:
	./scripts/show_audit.sh

measure:
	./scripts/measure_run.sh

measured:
	./scripts/measured_run.sh

assistant:
	./scripts/ask_assistant.sh "Why was I charged twice for order 1234?"

rollback:
	./scripts/rollback_route_table.sh $(V)

smoke:
	./ci_smoke.sh

test:
	EMBEDDING_PROVIDER=fake MODEL_PROVIDER=fake python -m pytest tests -q
