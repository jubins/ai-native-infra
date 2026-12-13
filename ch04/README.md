# Chapter 4 — Semantic Service Discovery and Routing with MCP and A2A

[![ch04_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch04.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch04.yml)

Companion code for chapter 4 of *AI-Native Infrastructure*: a gateway that
keeps its path rules and gains two routes. `/agent/query` matches a text
request against a capability registry and calls the matching services through
their MCP servers. `/mcp` lets agents list and call read-only tools under a
per-caller allowlist.

## What the build adds (section 4.7)

| Piece | Where | Chapter |
| ----- | ----- | ------- |
| Capability registry and routing audit table | `build/db/init.sql` | Listing 4.6 |
| Reviewed registry entries (services, the double-charge joint entry, tools, one A2A skill) | `build/registry/**/*.yaml` | Section 4.2.1, Figure 4.2 |
| Matching: threshold 0.60, margin 0.05, 40 ms embedding budget | `build/app/gateway/routing.py` `match` | Listing 4.1 |
| Decision cache keyed by tenant, normalized text and table version (10 min, routes only) | `routing.py` `cached_route` | Listing 4.3 |
| Circuit breaker (30 s), last good table, stale-table alert after 1 h | `routing.py` `Breaker`, `gateway/main.py` `RouteTables` | Table 4.2 |
| The `/agent/query` handler (audit before any call) | `build/app/gateway/main.py` `agent_query` | Listing 4.7 |
| `/mcp`: header routing, allowlist, read-only flag, per-tool rate limits, one audit row per call | `gateway/main.py` `mcp_call`, `gateway/mcp.py`, `gateway/policy.py` | Section 4.5.3 |
| Orders MCP server | `build/app/mcp_servers/orders.py` | Listing 4.8 |
| Catalog (`search_catalog`, `get_product`) and checkout (`list_charges`) MCP servers | `build/app/mcp_servers/` | Section 4.7.4 |
| Refresher job: propose, validate, embed, publish | `build/app/refresher/main.py` | Listing 4.2 |
| Starting the build and sending a text request | the commands under "Run it" | Listing 4.9 |

Unchanged: the path rules for `/orders`, `/products` and `/checkout`. Nothing in
the gateway calls a language model; its container starts with `MODEL_API_KEY`
blanked. The refresher is the only component of the build that calls one (the
optional support-assistant script also does, outside the build).

`build/app/mcp_servers/framework.py` is a small adapter for the MCP 2026-07-28
revision: JSON-RPC 2.0 over Streamable HTTP, stateless, `Mcp-Method` and
`Mcp-Name` checked against the body, `tools/list` with `ttlMs` and
`cacheScope`, and errors returned as data with `isError`. It implements
nothing else from the specification.

## Run it (section 4.7.5)

Prerequisites: Docker with Compose, a model API key (Claude by default) and an
embedding API key (Voyage AI by default; OpenAI also supported).

```bash
cd ch04/companion/build
./scripts/setup.sh          # creates .env and prints the DEV_TOKEN export line
# add MODEL_API_KEY and EMBEDDING_API_KEY to .env, then run the printed line:
export DEV_TOKEN=...

docker compose up -d --build
./scripts/refresh_route_table.sh
curl -si -X POST localhost:8080/agent/query \
  -H "Authorization: Bearer $DEV_TOKEN" \
  -d '{"text": "Why was I charged twice for order 1234?"}'
```

The response carries `X-Routed-To: orders, checkout` and a body with the order
and its two charges. Then:

```bash
./scripts/show_audit.sh      # routing_audit, tool_call_audit, route tables, proposals
./scripts/measure_run.sh     # tokens and latency of every model call, per-step timings
./scripts/ask_assistant.sh   # optional: Claude writes the reply the customer reads
```

Calls per run: publishing a route table costs one `ask_model` call plus one
embedding call per registry entry (ten entries here). After that, each text
request with an uncached decision costs one embedding call; a cache hit and a
path-routed request cost nothing.

**Fallback check:** set `EMBEDDING_API_KEY` to an invalid value in `.env`, run
`docker compose up -d --force-recreate gateway` and send the question again.
The response asks the caller to clarify (`"kind": "fallback"`, reason
`embedding_timeout`), and `GET /orders/1234` still works. After three failures
in a row the breaker opens and the embedding step is skipped for 30 s
(reason `circuit_open`).

**Rollback:** `./scripts/rollback_route_table.sh 1` moves the current pointer
back to version 1; the gateway picks it up within five seconds.

**One measured run** for the chapter's numbers: `./scripts/measured_run.sh`
starts a fresh stack, publishes version 1, sends the double-charge question
twice (miss, then cache hit), an ambiguous and an unrelated request and one
path request, runs the support assistant, and prints the audit rows and the
report. The `ch04_measured_run` workflow does the same on GitHub with the
repository secrets `MODEL_API_KEY` and `EMBEDDING_API_KEY`; it runs on demand
or on a push whose commit message contains `[measure]`.

## Without keys

```bash
make test     # unit tests, no services
make smoke    # the full stack on the fake model and embedder (what CI runs)
```

The `fake` embedder is a bag-of-words hash and the `fake` model returns an
empty, valid proposal. They keep CI keyless and deterministic; their scores
say nothing about real routing quality.

## Listings

Listings 4.1 to 4.5 are pseudocode in the chapter and live in
`companion/listings/` for reading alongside the text. Listings 4.6 to 4.9 are
the build.

| Listing | File |
| ------- | ---- |
| 4.1 | `listings/listing_4_1_match.txt` (runnable: `build/app/gateway/routing.py`) |
| 4.2 | `listings/listing_4_2_refresh_route_table.txt` (runnable: `build/app/refresher/main.py`) |
| 4.3 | `listings/listing_4_3_cached_route.txt` (runnable: `build/app/gateway/routing.py`) |
| 4.4 | `listings/listing_4_4_agent_card.json.txt` |
| 4.5 | `listings/listing_4_5_delegate.txt` |
| 4.6 | `build/db/init.sql` |
| 4.7 | `build/app/gateway/main.py` |
| 4.8 | `build/app/mcp_servers/orders.py` |
| 4.9 | the commands under "Run it" |

## Dev-stack limits

- A2A (section 4.6) is not part of the build. The fulfillment agent's
  `fulfill_order` skill sits in the registry as a `skill` entry, but no Agent
  Card is fetched or signature-verified, and `/agent/query` never routes to a
  skill.
- `/agent/query` matches `service` entries (services and joint entries). Tool
  entries are in the same table for a tool lookup (section 4.5.4), which this
  build does not include.
- Arguments for a routed tool call are filled deterministically: `order_id`
  from "order 1234" in the text, `customer_id` from the caller.
- The decision cache and the rate limits live in the gateway's memory, so
  they reset on restart and are per instance.
- The triage worker from chapter 2 is not part of this build.
