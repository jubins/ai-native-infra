# Chapter 2 — AI Primitives and Your First AI-Native Component

[![ch02_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch02.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch02.yml)

Companion code for chapter 2 of *AI-Native Infrastructure*: the platform
skeleton (gateway, catalog, checkout, orders, Postgres, Redis, Kafka) and a
triage worker in the control plane that turns error log lines into one
structured decision per signature, inside a safety envelope.

## What the build adds

| Piece | Where | Chapter |
| ----- | ----- | ------- |
| Services that log JSON to stdout and publish every ERROR line to `logs.errors` | `build/app/` | Section 2.7.2 |
| Orders with a pool of 20 and a read-only `/pool` endpoint | `build/app/orders/main.py` | Sections 2.7.4, 2.7.5 |
| `ask_model`: one deadline, one retry for 429/5xx/resets, validation, confidence floor, domain check, fallback, source and reason | `build/triage/envelope.py` | Listing 2.5, Table 2.1 |
| The agent loop with a step limit, the `incident-search` subagent and skill loading | `build/triage/agent.py` | Listing 2.4, section 2.2.5 |
| `normalize`, `signature_of`, `build_triage_prompt` with `INPUT_BUDGET = 1200` | `build/triage/normalize.py` | Listing 2.6, section 2.4.2 |
| `incidents` with `vector(1024)` and HNSW, the `triage` role, the audit table | `build/init.sql` | Listing 2.7, Table 2.3 |
| `recent_deploys`, `pool_metrics`, `search_incidents` (read-only) | `build/triage/tools.py` | Listing 2.8, Table 2.3 |
| The three hooks: trigger, PreToolUse allowlist, SEV1 rule | `build/triage/hooks.py` | Figure 2.10 |
| `skills/pool-exhaustion/SKILL.md` | `build/triage/skills/` | Listing 2.11 |
| The triage worker (rules, trigger, `ask_model`, SEV1 check, send, audit, commit) | `build/triage/worker.py` | Listing 2.12 |
| ADR-007 and where each guardrail row is enforced | `build/adr/ADR-007-triage-agent.md` | Table 2.3 |

The gateway and the three services never call a model. The triage container
is the only one with model credentials.

## Run it (section 2.7.5)

Prerequisites: Docker with Compose, about 4 GB of memory for the containers,
a model API key (Claude by default) and an embedding API key (Voyage AI by
default; OpenAI also supported).

```bash
cd ch02/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY

docker compose up -d --build
./scripts/exhaust_orders_pool.sh
docker compose exec kafka kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 --topic triage.decisions --from-beginning
```

Then:

```bash
./scripts/show_decisions.sh  # the triage_decisions audit rows
./scripts/measure_run.sh     # tokens and latency of every model and embedding call
```

On first start the `seed-incidents` job embeds the twelve confirmed incidents
in one embedding call. After that, each new signature costs one agent run: the
triage agent (usually two model calls) plus the `incident-search` subagent (two
model calls and one embedding call). Repeats of the same signature within ten
minutes cost nothing.

**Fallback check:** set `MODEL_API_KEY` to an invalid value in `.env`, run
`docker compose up -d --force-recreate triage`, then run the script again
after the ten-minute cache expires (or `docker compose exec redis redis-cli FLUSHALL`).
Decisions now have `"source": "fallback"`, a `reason` with the authentication
error, and a category from the regular-expression rules. Fallback decisions are
not cached, so every line of the signature writes one.

**One measured run** for the chapter's numbers: `./scripts/measured_run.sh`
starts a fresh stack, runs the commands above, then prints the decision, the
audit rows and the usage report. `./scripts/measured_run.sh --fallback` adds
the invalid-key check at the end. `./scripts/count_tokens.sh` prints the
Table 2.2 token counts with the o200k_base tokenizer (`--claude` adds Claude's
counts).

## Without keys

```bash
make test     # unit tests for normalize, rules, hooks, ask_model and the agent loop
make smoke    # the full stack on the deterministic fake providers (what CI runs)
```

`MODEL_PROVIDER=fake` plays the agent and the subagent from the tools it is
offered, and `EMBEDDING_PROVIDER=fake` is a bag-of-words hash. They keep CI
keyless and deterministic, and their answers say nothing about real triage
quality. `FAKE_MODEL_BEHAVIOR` (`malformed`, `truncated`, `low_confidence`,
`wrong_service`, `slow`, `error_429`, `error_401`) reproduces the rows of Table 2.1.

## Providers

| Setting | Default | Also |
| ------- | ------- | ---- |
| `MODEL_PROVIDER` | `anthropic` (Claude, `TRIAGE_MODEL=claude-sonnet-5-5`, `TRIAGE_EFFORT=low` sent as `output_config.effort`) | `openai` (effort sent as `reasoning_effort`), `fake` |
| `EMBEDDING_PROVIDER` | `voyage` (`voyage-4-lite`, 1,024 dimensions) | `openai` (asked for 1,024 dimensions), `fake` |

Switching providers changes `.env` and nothing else. Rerun your labeled set
before trusting the 0.6 confidence floor on a new model (section 2.7.1).

## Listings

Every numbered listing in chapter 2 has a file in `companion/listings/`, for
reading alongside the text. The Python files compile on their own:
`build_helpers.py` holds a placeholder for each name they use. The files in
`companion/build/` are the ones that run.

| Listing | File in `companion/listings/` | Runnable version |
| ------- | ----------------------------- | ---------------- |
| 2.1 Asking for a structured answer | `listing_2_1_message_classification.py` | not in the build |
| 2.2 skills/create-pr/SKILL.md | `listing_2_2_create_pr_skill.md` | not in the build |
| 2.3 A hook that runs checks before any PR is opened | `listing_2_3_pre_pr_hook.yaml` | not in the build |
| 2.4 A main agent that hands test runs to a subagent | `listing_2_4_main_agent_subagent.py` | `build/triage/agent.py` |
| 2.5 ask_model: a model call inside the safety envelope | `listing_2_5_ask_model.py` | `build/triage/envelope.py` |
| 2.6 Normalizing the log line and fitting the prompt to a token budget | `listing_2_6_normalize_token_budget.py` | `build/triage/normalize.py` |
| 2.7 An incidents table with a vector column | `listing_2_7_incidents_table.sql` | `build/init.sql` |
| 2.8 Retrieval feeding the triage prompt | `listing_2_8_retrieval_triage.py` | `build/triage/tools.py`, `rules.py` |
| 2.9 Model configuration in .env | `listing_2_9_model_config.env` | `build/.env.example` |
| 2.10 Compose entries for Postgres and the triage worker | `listing_2_10_compose_entries.yaml` | `build/compose.yaml` |
| 2.11 skills/pool-exhaustion/SKILL.md | `listing_2_11_pool_exhaustion_skill.md` | `build/triage/skills/pool-exhaustion/SKILL.md` |
| 2.12 The triage worker | `listing_2_12_triage_worker.py` | `build/triage/worker.py` |
| 2.13 Starting the platform and triggering a pool exhaustion | `listing_2_13_run_commands.sh` | `build/scripts/exhaust_orders_pool.sh` |

## Dev-stack limits

- `init.sql` creates the incidents table; the `seed-incidents` job fills it on
  first start, because the vectors depend on your embedding provider. If the
  embedding key is missing or invalid, the job logs it and the worker runs
  without history.
- `count_tokens` in `build_triage_prompt` is an estimate (about 3.5 characters
  per token), not a tokenizer. Exact counts come from `scripts/count_tokens.sh`.
- Single-broker Kafka, no ACLs. Postgres roles are the only access control.
- The worker processes `logs.errors` with one consumer, which is what makes
  every repeat of a signature wait for the first decision and reuse it.
