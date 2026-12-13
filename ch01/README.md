# Chapter 1 — The AI-Native Paradigm Shift

[![ch01_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml)

Companion code for chapter 1 of *AI-Native Infrastructure*. The build is the
gateway from section 1.4 and figure 1.3. The model sits in the control plane
and proposes a routing table every five minutes. Deterministic code checks
each proposal against the guardrail specification in Table 1.2 before it is
published. The gateway serves every request by table lookup and never waits
on a model.

## What the build adds

| Piece | Where | Chapter |
| ----- | ----- | ------- |
| Fast path: table lookup and forward, reload in the background, keep the last good table | `build/app/gateway/main.py` `handle_request` | Listing 1.2, figure 1.3 |
| Control plane: `refresh_routing_table` (schema `RoutingTable`, 30 s timeout, no fallback) | `build/app/control_plane/routing.py` | Listing 1.2 |
| `valid()`: only moves between registered backends; no new or removed backends; auth and rate limits unchanged; `/checkout` needs the checkout team; at most 10 percent of routes per step | `routing.py` `validate` | Table 1.2, AI MAY / AI MAY NOT |
| Last table stays active; on-call alerted after 30 minutes with no valid proposal | `routing.py` `check_stale`, `alerts` table | Table 1.2, FALLBACK |
| Every proposal logged with sample, full table, validation result and published version; 13-month retention | `routing_audit` table, `routing.py` `purge_audit` | Table 1.2, AUDIT |
| Versioned table store; rollback is a pointer change | `build/app/common/table.py`, `scripts/rollback_table.sh` | Listing 1.2 #C |
| `ask_model` with timeout, schema validation, confidence threshold and fallback | `build/app/common/model.py` | Section 1.5.4, the NOTE in section 1.4 |
| A model call on every request, for comparison only | `gateway-in-path` service (`GATEWAY_MODE=model_in_path`) | Listing 1.1 |
| Autoscaler that reasons over context, static rule as its floor | `build/app/autoscaler/decide.py` | Listing 1.3 |
| Ranker that learns from its own decisions, and the fix | `build/app/ranker/loop.py` | Listing 1.4 |
| Catalog, Checkout and Orders behind one gateway, on Postgres | `compose.yaml`, `build/app/services/main.py` | Section 1.7 |

Version 1 of the routing table (`db/init.sql`) sends `/payments` to Orders.
Payment records live in Checkout, so those requests come back 404. That is the
misrouting the control plane is there to fix.

## Run it

Prerequisites: Docker with Compose, and a model API key (Claude by default;
OpenAI also supported). Chapter 1 makes no embedding calls.

```bash
cd ch01/companion/build
cp .env.example .env              # set MODEL_API_KEY

docker compose up -d --build
./scripts/send_requests.sh        # /payments/1234 -> orders, HTTP 404
./scripts/send_requests.sh --count 100 --quiet
./scripts/refresh_routing_table.sh
./scripts/send_requests.sh        # /payments/1234 -> checkout, HTTP 200, table v2
```

Then:

```bash
./scripts/show_table.sh           # active version, routes and every version
./scripts/show_audit.sh           # routing_audit rows and on-call alerts
./scripts/rollback_table.sh 1     # back to v1; the gateway picks it up within 2 s
./scripts/measure_run.sh          # tokens, model latency and gateway overhead
```

The control-plane container also runs the refresh on its own every five
minutes (`REFRESH_INTERVAL_S=300`).

Model calls per run: each control-plane run makes one `ask_model` call,
whatever the traffic. The table-lookup gateway is started with the model key
blanked and makes none. The `gateway-in-path` service exists only to measure
Listing 1.1. It starts only with `--profile anti-pattern` and makes one call
per request.

**Fallback checks:**
- Stop Postgres (`docker compose stop postgres`). The gateway keeps routing on
  the last table it loaded.
- Set `MODEL_API_KEY` to an invalid value and run the refresh. The audit row
  shows no answer and the active version does not change.
- Leave the control plane without a valid proposal for 30 minutes, and
  `show_audit.sh` lists the on-call alert.

**Changes under `/checkout`** need a row from the checkout team, for example:

```bash
docker compose exec postgres psql -U platform -c \
  "INSERT INTO route_approvals (path, team, approved_by, expires_at)
   VALUES ('/checkout/confirm', 'checkout', 'checkout-oncall', now() + interval '1 day')"
```

## One measured run

`./scripts/measured_run.sh` runs these steps:

1. Starts a fresh stack, including the Listing 1.1 gateway.
2. Sends 500 requests through the table gateway on version 1.
3. Runs the control plane once.
4. Sends 500 more requests on the new table.
5. Sends 50 requests through the model-in-path gateway.
6. Runs the autoscaler cases.
7. Prints the table, the audit log and the report.

The report has:

- tokens and latency (p50, p95, max) for each model job: `refresh_routing_table`,
  `gateway_in_path` and `should_scale_up`
- the gateway's own overhead per request (total time minus the upstream call),
  for the table gateway and for the model-in-path gateway
- calls and tokens per day at 4,000 requests per second, computed from the
  measured averages

The same run can be started from GitHub Actions: the **ch01_measured_run**
workflow (manual trigger) reads the `MODEL_API_KEY` repository secret.

## Without keys

```bash
make test     # unit tests: Table 1.2 validation, ask_model's envelope, Listings 1.3 and 1.4
make smoke    # the full stack on the deterministic fake provider (what CI runs)
```

The `fake` provider returns deterministic answers: it moves a misrouted path
to the backend whose description names it, and scales up when requests queue.
It keeps CI keyless. Its answers say nothing about how a real model behaves,
and its latencies are not model latencies.

## Listings

Every numbered listing in chapter 1 has a file in `companion/listings/`, for
reading alongside the text. The Python files compile on their own:
`build_helpers.py` holds a placeholder for each name they use. The files in
`companion/build/` are the ones that run.

| Listing | File in `companion/listings/` | Runnable version |
| ------- | ----------------------------- | ---------------- |
| 1.1 A model in the request path | `listing_1_1_model_in_path.py` | `build/app/gateway/main.py` `handle_request_in_path` (`gateway-in-path` service) |
| 1.2 The same decision, moved into the control plane | `listing_1_2_control_plane_routing.py` | `build/app/control_plane/routing.py` `refresh_routing_table`; `build/app/gateway/main.py` `handle_request` |
| 1.3 An autoscaler that reasons over context, with the static rule as its floor | `listing_1_3_contextual_autoscaler.py` | `build/app/autoscaler/decide.py`; run `./scripts/run_autoscaler.sh` |
| 1.4 Anti-pattern: a ranker that learns from its own decisions | `listing_1_4_self_reinforcing_ranker.py` | `build/app/ranker/loop.py`; run `./scripts/run_ranker.sh` |

`./scripts/calls_per_day.sh` prints section 1.4's call counts: 345,600,000
model calls a day for Listing 1.1 at 4,000 requests per second, against 288
for Listing 1.2.

## Dev-stack limits

- The table carries each route's `auth` and `rate_limit_rps`, and the control
  plane may not change them. The dev gateway does not enforce them.
- The gateway routes by path prefix, as Listing 1.2 does. Matching a request
  by intent, as in the double-charge example of section 1.1, is chapter 4.
- Kafka and Redis from section 1.7 are not part of this build; nothing in
  chapter 1 uses them.
- Gateway overhead is measured inside the gateway process: the time from
  receiving a parsed request to having the response ready, minus the upstream
  call. It is a dev-stack number, not a production gateway's.

The intelligent health checker that used to live here is in
[appendix_a/](../appendix_a/README.md).
