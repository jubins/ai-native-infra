.PHONY: help up down clean logs ps job job-fresh approve audit agent measure measured smoke test

help:
	@echo "make up         # docker compose up -d --build"
	@echo "make job        # run the contract job for catalog (Listing 3.6)"
	@echo "make job-fresh  # same, diffed against an empty contract (--base none)"
	@echo "make approve    # approve the newest open review and publish a bundle"
	@echo "make audit      # reviews, bundles and the bundle pointer"
	@echo "make agent      # one agent call that corrects itself (Listing 3.8)"
	@echo "make measure    # tokens and latency of every model call, gateway timings"
	@echo "make measured   # one fresh, complete measured run (needs keys in .env)"
	@echo "make smoke      # keyless CI checks (fake providers)"
	@echo "make test       # unit tests, no services needed"
	@echo "make down / clean / logs / ps"

up:
	docker compose up -d --build

down:
	docker compose down

clean:
	docker compose down -v

logs:
	docker compose logs -f --tail=200 gateway catalog review-ui

ps:
	docker compose ps

job:
	./scripts/run_contract_job.sh catalog

job-fresh:
	./scripts/run_contract_job.sh catalog --base none

approve:
	./scripts/approve_review.sh latest

audit:
	./scripts/show_audit.sh

agent:
	./scripts/agent_call.sh search_catalog q=a --goal "warm wool jacket"

measure:
	./scripts/measure_run.sh

measured:
	./scripts/measured_run.sh

smoke:
	./ci_smoke.sh

test:
	MODEL_PROVIDER=fake EMBEDDING_PROVIDER=fake python -m pytest tests -q
