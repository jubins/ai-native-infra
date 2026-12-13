# Chapter 5 — Event-Driven Architecture

[![ch05_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch05.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch05.yml)

Companion code for chapter 5 of *AI-Native Infrastructure*: a semantic event
router that reads `orders.confirmed` in its own consumer group, matches each
delivery note against the route table and only ever adds messages.

## What the build adds

| Piece | Where | Chapter |
| ----- | ----- | ------- |
| Consumer entries in the registry | `build/registry/consumers/*.yaml` | Listing 5.6 |
| `routing_audit.source` column | `build/db/init.sql` | Listing 5.6 |
| Matching a note (threshold 0.60, margin 0.05, 250 ms, one retry, 1 s hold cap) | `build/app/router/routing.py` `route_event` | Listing 5.2 |
| Priority as the higher of rule and hint, hints capped at 10 percent | `routing.py` `set_priority` | Listing 5.3 |
| Enrichment on the notification, never on the event | `routing.py` `enrich` | Section 5.4.2 |
| The event router loop (audit before send, commit after) | `build/app/router/main.py` | Listing 5.7 |
| Second pass over `route.retry` | `build/app/router/retry.py` | Section 5.3.1 |
| Orders with an urgent lane, dedupe on `order_id`, pause cap | `build/app/orders/main.py` | Listing 5.4 |
| Refresher job (one `ask_model` call, one embedding call per entry) | `build/app/refresher/main.py` | Sections 5.3.2, 5.6.2 |

Unchanged: the `orders` consumer group keeps its subscription on
`orders.confirmed`. The router has no path that writes to `orders.confirmed`.

> The semantic gateway's code from chapter 4 is not in this repository yet.
> This build carries the parts of it the router reuses: the `capabilities`
> table, the refresher job, the route table and `routing_audit`, with two
> gateway entries in `registry/gateway/` so the table holds both kinds side by side.

## Run it (section 5.6.4)

Prerequisites: Docker with Compose, a model API key (Claude by default) and an
embedding API key (Voyage AI by default; OpenAI also supported).

```bash
cd ch05/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY

docker compose up -d --build
./scripts/refresh_route_table.sh
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard \
    --note "Wrong flat number on my account, it is 12B."
docker compose exec kafka kafka-console-consumer.sh \
    --bootstrap-server kafka:9092 --topic route.fulfillment --from-beginning
```

Then:

```bash
./scripts/show_audit.sh      # routing_audit rows and the lane each order started from
./scripts/measure_run.sh     # tokens and latency of every model call
```

Calls per run: publishing the first route table costs one `ask_model` call
plus one embedding call per registry entry (five entries here). After that,
each test event with an uncached note costs one embedding call, and an event
with no note costs nothing. The model key is read only by the refresher; the
router and Orders containers start with it blanked.

**Fallback check:** set `EMBEDDING_API_KEY` to an invalid value in `.env`, run
`docker compose up -d --force-recreate event-router`, send another order with
a note. Orders still processes it, the source position appears on
`route.retry`, and the audit row gives `embedding_unavailable` as the reason.

**One measured run** for the chapter's numbers: `./scripts/measured_run.sh`
starts a fresh stack, publishes the table, sends three orders and prints the
audit rows and the usage report. The `ch05_measured_run` workflow does the same
on GitHub with the repository secrets `MODEL_API_KEY` and `EMBEDDING_API_KEY`;
it runs on demand or on a push whose commit message contains `[measure]`.

## Without keys

```bash
make test     # unit tests for the per-event decisions, no services
make smoke    # the full stack on a deterministic fake embedder (what CI runs)
```

The `fake` embedder is a bag-of-words hash. It keeps CI keyless and
deterministic, and its scores say nothing about real routing quality.

## Standalone listings

Listings 5.1 to 5.5 are pseudocode in the chapter and live in `companion/listings/`
for reading alongside the text. Listings 5.6 to 5.8 are the build.

| Listing | File |
| ------- | ---- |
| 5.1 | `listings/listing_5_1_keyword_router.txt` |
| 5.2 | `listings/listing_5_2_route_event.txt` (runnable: `build/app/router/routing.py`) |
| 5.3 | `listings/listing_5_3_set_priority.txt` (runnable: `build/app/router/routing.py`) |
| 5.4 | `listings/listing_5_4_lane_aware_consumer.txt` (runnable, simplified: `build/app/orders/main.py`) |
| 5.5 | `listings/listing_5_5_pattern_proposer.txt` |
| 5.6 | `build/registry/consumers/address-correction.yaml`, `build/db/init.sql` |
| 5.7 | `build/app/router/main.py` |
| 5.8 | the commands under "Run it" |

## Dev-stack limits

- Single-broker Kafka with no ACLs. In production the router's credentials
  cannot write to `orders.confirmed` or commit offsets for the `orders` group
  (Table 5.2); here that rule holds by code path only.
- The load-policy job and the pattern proposer (section 5.5) are not part of
  the build. `load_policies` holds fixed starting values inside the bounds the
  chapter describes.
