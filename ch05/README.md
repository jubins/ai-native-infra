# Chapter 5 — Event-Driven Architecture

[![ch05_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch05.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch05.yml)

Companion code for chapter 5 of *AI-Native Infrastructure*. When a customer places
an order, Checkout publishes an event to `orders.confirmed` and goes back to taking
orders. Any service that cares about confirmed orders reads the event when it is ready.
This build adds two readers to that flow: a semantic event router and a fulfillment agent.

## What the build adds

Checkout still chooses the topic, and each reader still chooses its subscriptions. The
router reads the free-text `delivery_note` on `orders.confirmed` in its own consumer
group. When a note matches a reviewed event type, the router publishes a new, derived
event to that type's topic, and the fulfillment agent subscribes to that topic like any
other reader. The original event is never changed, and if the router stops, every reader
still receives every event.

| Piece | Where | Chapter |
| ----- | ----- | ------- |
| Matching a note to an event type (threshold 0.60, margin 0.05, 250 ms, one retry, 1 s hold cap) | `build/app/router/routing.py` `route_event` | Listing 5.1 |
| The fulfillment agent: idempotent, reads the order, publishes results | `build/app/agent/main.py` | Listing 5.2 |
| Priority as the higher of rule and hint, hints capped at 10 percent | `routing.py` `set_priority` | Listing 5.3 |
| Context on the derived event, never on the original | `routing.py` `enrich` | Section 5.4.2 |
| Event-type entries in the registry, and `routing_audit.source` | `build/registry/event-types/*.yaml`, `build/db/init.sql` | Listing 5.4 |
| The event router loop (audit before publish, commit after) | `build/app/router/main.py` | Listing 5.5 |
| Second pass over `orders.notes.retry` | `build/app/router/retry.py` | Listing 5.1, #C |
| Orders with an urgent lane and a start-once check | `build/app/orders/main.py` | Section 5.4.1 |
| Refresher job (one `ask_model` call, one embedding call per entry) | `build/app/refresher/main.py` | Section 5.3.2 |

Derived topics: `orders.address_correction_requested`, `orders.return_requested`,
`orders.billing_issue_reported`, plus `orders.note_needs_review` for two close matches.
Unchanged: the `orders` consumer group keeps its subscription on `orders.confirmed`, and
the router has no path that writes to it.

> The semantic gateway's code from chapter 4 is not in this repository yet.
> This build carries the parts of it the router reuses: the `capabilities`
> table, the refresher job, the route table and `routing_audit`, with two
> gateway entries in `registry/gateway/`. The fulfillment agent reads the order
> from the source event and Orders' processing record, where the full platform
> uses the orders MCP server.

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
    --bootstrap-server kafka:9092 --topic orders.address_correction_requested --from-beginning
```

Then:

```bash
./scripts/show_audit.sh      # routing_audit rows and the lane each order started from
./scripts/measure_run.sh     # tokens and latency of every model call
```

Calls per run: publishing the first route table costs one `ask_model` call
plus one embedding call per registry entry (five entries here). After that,
each event with an uncached note costs one embedding call, and an event with
no note costs nothing. Each address-correction event costs the fulfillment
agent one `ask_model` call. The router and Orders containers start with the
model key blanked.

**Fallback check:** set `EMBEDDING_API_KEY` to an invalid value in `.env`, run
`docker compose up -d --force-recreate event-router`, send another order with
a note. Orders still processes it, the source position appears on
`orders.notes.retry`, and the audit row gives `embedding_unavailable` as the reason.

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

Every numbered listing in chapter 5 has a file in `companion/listings/`, for
reading alongside the text. The Python files compile on their own:
`build_helpers.py` holds a placeholder for each name they use. The files in
`companion/build/` are the ones that run.

| Listing | File in `companion/listings/` | Runnable version |
| ------- | ----------------------------- | ---------------- |
| 5.1 Matching a delivery note to an event type | `listing_5_1_derive_event.py` | `build/app/router/routing.py` |
| 5.2 An agent that consumes a derived event | `listing_5_2_fulfillment_agent.py` | `build/app/agent/main.py` |
| 5.3 A priority that a derived event can raise and never lower | `listing_5_3_set_priority.py` | `build/app/router/routing.py` |
| 5.4 An event-type entry and the audit column | `listing_5_4_event_type_entry.py` | `build/registry/event-types/address-correction.yaml`, `build/db/init.sql` |
| 5.5 The event router | `listing_5_5_event_router.py` | `build/app/router/main.py` |
| 5.6 Starting the build and sending a confirmation with a note | `listing_5_6_run_commands.sh` | `build/scripts/send_order_confirmed.sh` |

## Dev-stack limits

- Single-broker Kafka with no ACLs. In production the router's credentials
  cannot write to `orders.confirmed` or commit offsets for the `orders` group
  (Table 5.2); here that rule holds by code path only.
- The load-policy job and the pattern proposer (section 5.5) are not part of
  the build. `load_policies` holds fixed starting values inside the bounds the
  chapter describes.
