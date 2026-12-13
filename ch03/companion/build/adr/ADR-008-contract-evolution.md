# ADR-008: Contract evolution for the catalog service

Status: accepted (chapter 3 build)

## Context

Agents read the catalog contract on every call and have no developer to ask.
The gateway already sees every request, so it is the one place a published
contract can be enforced and a single error format can be written. Drafting
descriptions, mappings and changelog text is slow manual work that teams
skip; a model can draft it, but the result is a proposal.

## Decision

The catalog service gets a complete OpenAPI 3.1 contract with an overlay for
agent-facing text. A contract job in the control plane classifies each
change in code, asks a model for a draft, checks the draft, replays any
mapping against recorded traffic and opens a review. Approving a review
publishes a contract bundle; the gateway loads bundles from storage and
enforces them with no model client in its code.

## Guardrails (Table 3.6)

| Quadrant | Contract job and gateway |
| -------- | ------------------------ |
| AI MAY | Draft overlay descriptions and examples. Draft field mappings and changelog entries for a classified change. |
| AI MAY NOT | Classify a change as additive or breaking. Edit types, required flags or paths. Publish a bundle. Run on the request path. |
| FALLBACK | No draft: the change goes to review without one. Bundle fails to load: the gateway keeps the last good bundle. |
| AUDIT | Every draft, check result, replay report and approval, stored with the bundle version. |

## Mechanisms in this build

| Guardrail | Where it is enforced |
| --------- | -------------------- |
| Classification is code | `app/contracts/diff.py` `spec_diff`; the model receives the classified diff and its answer has no field for a class |
| Text only | `app/contracts/overlay.py` `apply_overlay` rejects removals, non-text keys, unmatched targets, any non-text difference, and ranges or defaults in text that do not match the schema |
| No publish by the model | Publishing happens only in `app/contract_job/publish.py` `approve`, called from the review UI or `scripts/approve_review.sh` |
| Not on the request path | The gateway container has `MODEL_API_KEY` blank and `app/gateway` never imports `common.model` (asserted in `tests/test_gateway.py`) |
| No draft fallback | `ask_model(..., fallback=None)`; `propose_contract_change` then opens a review with the note "no draft, write by hand" |
| Last good bundle | `app/contracts/bundle.py` `BundleStore.refresh` compiles a bundle before switching to it |
| Rollback | `bundle_pointer` holds one version; `scripts/rollback_bundle.sh` moves it |
| Audit | `contract_reviews` keeps diff, draft, checks, replay and approval; `contract_bundles.review_id` ties each version to its review |

## Consequences

Descriptions and mappings arrive with every change and are reviewed rather
than written from scratch. Replay only covers traffic the platform has seen,
and approval can decay into clicking through a queue; both limits stand.
