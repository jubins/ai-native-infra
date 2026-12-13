# Chapter 6 — Observability and AIOps

[![ch06_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch06.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch06.yml)

Companion code for chapter 6 of *AI-Native Infrastructure*. The platform already
writes logs, metrics and traces, and Alertmanager already decides who is paged.
This build keeps all of that and adds an investigation agent that reads across
the telemetry, explains what it finds and requests the next step as an event.

## What the build adds

When the Orders connection pool runs out, the platform pages exactly as before.
The Orders engineer also gets an incident candidate that names the cause, cites
its evidence and, for an order that failed only because of the pool, requests a
replay. The Orders replay job decides whether the replay happens.

| Piece | Where | Chapter |
| ----- | ----- | ------- |
| OpenTelemetry Collector, Prometheus, Alertmanager and Jaeger in their traditional jobs | `build/otel/`, `build/prometheus/`, `build/alertmanager/` | Section 6.1, figure 6.8 |
| Trace context in Kafka headers; order ID on spans and log lines | `build/app/common/telemetry.py` | Sections 6.2.1, 6.3.1 |
| Burn-rate rules (SRE Workbook rows) beside the older cause rules | `build/prometheus/rules.yml` | Section 6.2.2, listing 6.2 |
| Grouping error lines by trace, then by meaning; summaries checked for citations | `build/app/investigator/correlate.py` | Listing 6.1 |
| Rule proposer with a backtest | `build/app/proposer/main.py` | Listing 6.2 |
| The investigation loop: eight steps, three minutes, read-only tools | `build/app/investigator/main.py`, `tools.py` | Listing 6.3 |
| Severity floor, owners from the registry, notified teams checked against traces | `build/app/investigator/rules.py` | Section 6.5.3 |
| `/ops/query` and `ask_telemetry`: drafted queries checked before they run | `build/app/opsquery/` | Listing 6.4 |
| `ask_model` with a GenAI span and a `model_usage` row per call | `build/app/common/model.py` | Listing 6.5 |
| The Orders replay job (no model) | `build/app/replay/main.py` | Listing 6.6 |
| Decision guardrails: the agent's database role cannot write to `incidents` | `build/db/init.sql` | Table 6.2 (ADR-011) |

New topics: `alerts.firing`, `triage.incidents`, `orders.reprocess_requested` and
`orders.confirmed.dlq`. New ops-database tables: `error_logs`, `model_usage`,
`incident_candidates`, `pages`, `alert_history`, `replays`, `ops_queries`.

> The triage worker in this build uses its rules only, and the fulfillment agent
> is a stand-in that calls `get_order` on Orders. The gateway service here
> generates steady customer reads of `/orders/{id}`; the SLO is measured on them.

## Run it (section 6.7.4)

Prerequisites: Docker with Compose, a model API key (Claude by default) and an
embedding API key (Voyage AI by default; OpenAI also supported).

| Component | Reads |
| --------- | ----- |
| Investigation agent | `MODEL_API_KEY` (steps and group summaries), `EMBEDDING_API_KEY` (correlation) |
| `/ops/query`, rule proposer | `MODEL_API_KEY` |
| Collector, Prometheus, Alertmanager, Jaeger, Orders, replay job | neither |

```bash
cd ch06/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY

docker compose up -d --build
./scripts/exhaust_orders_pool.sh                                       # 25 transactions, pool of 20
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard
./scripts/show_incident_candidates.sh
curl -s localhost:8090/ops/query \
  -d '{"question": "Why are /orders requests failing in the last 15 minutes?"}'
./scripts/measure_run.sh                                               # tokens and latency per call
```

Wait a minute or two after sending the order: the burn-rate rule pages first,
and the investigation starts from that page. `./scripts/wait_for_candidate.sh`
waits for it. Jaeger is on <http://localhost:16686>, Prometheus on
<http://localhost:9090> and Alertmanager on <http://localhost:9093>.

Model calls: each investigation makes at most eight language-model calls for its
steps plus one per group summary (at most four). New error signatures are embedded
once, in one call per investigation. Each `/ops/query` question makes two calls,
and the rule proposer one (`./scripts/propose_rules.sh`).

**Fallback.** Set `MODEL_API_KEY=invalid`, run
`docker compose up -d --force-recreate investigation-agent ops-query` and run the
pool script again. Pages still arrive, the candidate's source is `fallback` with
groups from traces and signatures only, no reprocess request is published, and
`/ops/query` returns a dashboard link with the reason `model_unavailable`.

`./scripts/measured_run.sh` runs the whole sequence on a fresh stack and writes
`results/measured_run.txt`. The `ch06_measured_run` workflow runs it with the
repository secrets on a push whose commit message contains `[measure]`.

## Screenshots from the measured run

Taken at the end of `measured_run.sh`, from the run whose numbers appear in section 6.7.4,
in a 700-pixel browser window rendered at 300 dpi, so the UI text prints at about 7 pt.
The Jaeger traces are saved in `companion/screenshots/traces/`; the `ch06_screenshots`
workflow re-renders figures 6.4 and 6.10 from them without running the stack.
`companion/screenshots/figures/` holds the book versions: a clean PNG, a PNG with the
A/B/C annotations beside the image, and an SVG whose annotations are editable text.

| Screenshot | What it shows | Chapter |
| ---------- | ------------- | ------- |
| [Order 5521 in Jaeger](companion/screenshots/jaeger_order_5521.png) | One trace from Checkout's publish through Orders and the fulfillment agent, the 503 from the exhausted pool, then the replayed confirmation succeeding | Figure 6.4 |
| [The investigation in Jaeger](companion/screenshots/jaeger_investigation.png) | The agent's steps: chat spans, the tool each step chose, the model call inside `ask_telemetry`, and the replay job's span | Figure 6.10 |
| [Burn rate and pool usage in Prometheus](companion/screenshots/prometheus_burn_rate.png) | `burn_rate:orders_requests:5m` passing 150 while `orders_pool_in_use` sits at 20 | Section 6.7.4 |
| [Firing alerts in Alertmanager](companion/screenshots/alertmanager_alerts.png) | Both burn-rate alerts routed to `alerts-firing` and `orders-oncall` | Section 6.7.4 |

## Tests

```bash
make test     # unit tests for the code that checks model output, no services
make smoke    # the stack with no keys: every model call falls back
```

## Listings

Each listing is the chapter's code as a Python file that compiles on its own; the
names it uses come from `build_helpers.py`, which points to the module in `build/app/`
that implements each one.

| Listing | File |
| ------- | ---- |
| 6.1 Grouping error lines by trace, then by meaning | `companion/listings/listing_6_1_correlate.py` |
| 6.2 A proposed alert rule and the backtest it must pass | `companion/listings/listing_6_2_alert_rule_backtest.py` |
| 6.3 The investigation loop | `companion/listings/listing_6_3_investigate.py` |
| 6.4 ask_telemetry: a drafted query, checked before it runs | `companion/listings/listing_6_4_ask_telemetry.py` |
| 6.5 ask_model with a GenAI span and a usage row | `companion/listings/listing_6_5_ask_model_genai_span.py` |
| 6.6 The Orders replay job | `companion/listings/listing_6_6_orders_replay_job.py` |
| 6.7 Starting the stack and investigating a failed order | `companion/listings/listing_6_7_run_commands.sh` |
