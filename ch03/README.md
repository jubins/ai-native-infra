# Chapter 3 — API Design and Contract Evolution

[![ch03_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch03.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch03.yml)

Companion code for chapter 3 of *AI-Native Infrastructure*: a semantic
contract for the catalog service. A contract job in the control plane drafts
the agent-facing overlay with one model call, code checks the draft, a person
approves it, and the gateway enforces the published contract bundle on every
request with no model call on the way.

## What the build adds

| Piece | Where | Chapter |
| ----- | ----- | ------- |
| Catalog contract (OpenAPI 3.1): `search_catalog`, `get_product`, shared `Error` | `build/contracts/catalog/openapi.yaml` | Listing 3.12 |
| Gateway handler: bundle lookup, validation, mapping, shared errors | `build/app/gateway/handler.py` | Listing 3.1 |
| Shared error format and recovery table | `build/app/contracts/errors.py` | Listing 3.5, Table 3.3 |
| Field mappings with a safe transform evaluator | `build/app/contracts/mapping.py` | Listing 3.2 |
| Overlay merge step (text only, constraints in text must match the schema) | `build/app/contracts/overlay.py` | Section 3.3.2, Listing 3.4 |
| Change classes computed by code | `build/app/contracts/diff.py` | Table 3.4 |
| Contract job: diff, `ask_model`, `check_draft`, replay, `open_review` | `build/app/contract_job/job.py` | Listing 3.6 |
| Replay of recorded requests (7 days, personal data removed) | `build/app/contract_job/replay.py`, `build/app/gateway/recorder.py` | Section 3.4.3 |
| Approval, publish, rollback; last good bundle | `build/app/contract_job/publish.py`, `build/app/contracts/bundle.py` | Section 3.4.3 |
| Local review UI (stands in for the pull request) | `build/app/review/main.py`, port 8090 | Section 3.6.4 |
| Search by meaning with a keyword fallback and the `decision` block | `build/app/catalog/main.py` | Sections 3.3.4, 3.6.2 |
| Agent client that reads the contract and acts on structured errors | `build/app/client/agent_client.py` | Listing 3.8 |
| Decision record and guardrails | `build/adr/ADR-008-contract-evolution.md` | Table 3.6 |

Unchanged: checkout and orders run as they did in chapter 2. Until the first
bundle is published, the gateway forwards every request without checks, as
the chapter 2 gateway did.

## Run it (section 3.6.4)

Prerequisites: Docker with Compose, a model API key (Claude by default) and an
embedding API key (Voyage AI by default; OpenAI also supported).

```bash
cd ch03/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY

docker compose up -d --build
./scripts/run_contract_job.sh catalog
curl -si "localhost:8080/catalog/search?q=a"
```

The contract job prints a review link. Open http://localhost:8090, approve the
review to publish bundle 1 (or run `./scripts/approve_review.sh latest`), and
wait a few seconds for the gateway's next refresh. The curl then returns a 422
with `type: validation_error`, `field: q` and a hint that names the
two-character minimum, and the catalog service never sees the request.

For a query with a space, let curl encode it:

```bash
curl -s -G localhost:8080/catalog/search --data-urlencode "q=wool jacket"
```

The answer carries results and a `decision` block. Then:

```bash
./scripts/agent_call.sh search_catalog q=a --goal "warm wool jacket"   # Listing 3.8
./scripts/show_audit.sh      # reviews, bundles and the bundle pointer
./scripts/measure_run.sh     # tokens and latency of every model call, gateway timings
```

Calls per run:

- Stack start: one embedding call (index-catalog embeds every product).
- Each contract job run: one `ask_model` call.
- Each catalog search: one embedding call for the query.
- Each agent self-correction: one `ask_model` call.
- The gateway makes no model calls. Its container, the catalog's and the
  review UI's all start with `MODEL_API_KEY` blanked.

**Fallback check:** set `MODEL_API_KEY` to an invalid value in `.env` and run
`./scripts/run_contract_job.sh catalog --base none`. The review opens with the
note "no draft, write by hand", and the gateway keeps serving bundle 1. Without
`--base none` the job diffs against bundle 1, finds no change and opens nothing,
as Listing 3.6 does for an empty diff.

**Measured run** for the chapter's numbers: `./scripts/measured_run.sh` starts
a fresh stack, runs and approves the contract job, sends 200 valid and 50
invalid searches through the gateway, makes one agent call, and prints the audit
trail and the usage report. The usage report includes the gateway's
contract-check time (p50 and p95) for section 3.2.1. The `ch03_measured_run`
workflow does the same on GitHub with the repository secrets `MODEL_API_KEY` and
`EMBEDDING_API_KEY`; it runs on demand or on a push whose commit message contains
`[measure]`.

## Without keys

```bash
make test     # unit tests, no services
make smoke    # the full stack on the deterministic fake model and embedder (what CI runs)
```

The `fake` model returns a deterministic draft built from the diff, and the
`fake` embedder is a bag-of-words hash. They keep CI keyless and repeatable, and
their output says nothing about real draft or search quality.

## Standalone listings

Every numbered listing in chapter 3 has a file in `companion/listings/`, for
reading alongside the text. The Python files compile on their own:
`build_helpers.py` holds a placeholder for each name they use. The files in
`companion/build/` are the ones that run.

| Listing | File in `companion/listings/` | Runnable version |
| ------- | ----------------------------- | ---------------- |
| 3.1 A gateway handler that checks each request against the published contract | `listing_3_1_gateway_handle.py` | `build/app/gateway/handler.py` |
| 3.2 A published field mapping between two contract versions | `listing_3_2_field_mapping.yaml` | `build/app/contracts/mapping.py` |
| 3.3 The same orders parameter written loosely and as a semantic contract | `listing_3_3_status_parameter.yaml` | in the unit-test orders contract |
| 3.4 An overlay that adds agent-facing text to the orders contract | `listing_3_4_orders_overlay.yaml` | `build/app/contracts/overlay.py` |
| 3.5 The shared error format for a validation failure and a transient failure | `listing_3_5_error_format.http` | `build/app/contracts/errors.py` |
| 3.6 The contract job that drafts, checks and stages a contract change | `listing_3_6_contract_job.py` | `build/app/contract_job/job.py` |
| 3.7 Deprecation headers on a response and the changelog entry they link to | `listing_3_7_deprecation_signals.http` | not in the build |
| 3.8 An agent client that reads the contract and acts on structured errors | `listing_3_8_agent_client.py` | `build/app/client/agent_client.py` |
| 3.9 Claiming the idempotency key in the same transaction as the order | `listing_3_9_idempotent_create_order.py` | not in the build |
| 3.10 A bulk cancel that waits for a person to approve it | `listing_3_10_bulk_cancel.http` | not in the build |
| 3.11 Approval, reversibility and idempotency declared in the Orders contract | `listing_3_11_orders_contract_approval.yaml` | not in the build |
| 3.12 The catalog search operation in the semantic contract (abridged) | `listing_3_12_catalog_contract.yaml` | `build/contracts/catalog/openapi.yaml` |
| 3.13 Starting the build and checking the contract at the gateway | `listing_3_13_run_it.sh` | `build/scripts/run_contract_job.sh` |

## Patterns and maturity (Table 3.7)

| Pattern | Maturity | In this build |
| ------- | -------- | ------------- |
| Complete contract with what, when and what-not descriptions | Proven | `contracts/catalog/openapi.yaml` |
| Shared structured errors | Proven | gateway and catalog |
| Idempotency keys and soft, approved bulk writes | Proven | Listings 3.9 and 3.10 only |
| Overlay drafted by a model | Emerging | contract job, merge-step checks, review |
| Mapping drafted by a model, checked by replay | Emerging | contract job and replay; exercised in unit tests |
| `decision` block on probabilistic endpoints | Emerging | `search_catalog` |
| Intent operations described for agents | Experimental | not in the build |

## Values the chapter leaves open

These have defaults here and can be changed in `.env`:

| Setting | Default | Why it is needed |
| ------- | ------- | ---------------- |
| `BUNDLE_REFRESH_S` | 5 | how often the gateway checks the bundle pointer |
| `SEARCH_EMBED_TIMEOUT_MS` | 300 | how long a search waits for the query embedding before keyword search answers |
| Error codes for each validation failure | `VALUE_TOO_SHORT`, `VALUE_TOO_LONG`, `MISSING_PARAMETER`, `INVALID_ENUM_VALUE`, `OUT_OF_RANGE`, `INVALID_TYPE`, `MISSING_FIELD`, `INVALID_FORMAT`, `UNKNOWN_OPERATION` | the chapter names `INVALID_DATE_FORMAT`, which is used as written |

The search confidence threshold is the caller's: the catalog reports the
score, and a caller compares it with a threshold set from its own labeled
examples.

## Dev-stack limits

- The review UI stands in for a pull request: approving a review is the
  merge. Breaking changes need a named approver; additive ones are recorded
  as `checks-passed` when no name is given.
- Replay sends recorded requests to the running service, not to a separate
  test environment holding the new version.
- The gateway reads bundles from the same Postgres instance the services use,
  as the `platform` user.
- The bulk-cancel approval flow, idempotent `POST /orders` and deprecation
  headers (Listings 3.7, 3.9, 3.10) belong to orders, which this build does
  not change.
