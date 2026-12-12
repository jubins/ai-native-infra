# ADR-007: an agent for first-pass triage of error logs

Table 2.3 from chapter 2, with the code that enforces each guardrail row.

| Field | Content |
| ----- | ------- |
| Context | Alert rules page on any ERROR line with the raw text, and lines repeat one failure many times during an incident. |
| Decision | A triage agent in the control plane writes one structured decision per distinct signature. Medium model, low effort, from the labeled-set grid. |
| Alternatives | More regular-expression rules: exact, and blind to messages they were not written for. A model call per line: more than a thousand times the tokens. |
| AI MAY | Assign severity, owning service and category; write a one-sentence summary; call recent_deploys and pool_metrics; attach up to three confirmed incidents. |
| AI MAY NOT | Page anyone, open a ticket or call a tool that changes state. Return less than SEV1 for a line a rule marks SEV1. Name a service other than the emitter. Write to incidents. |
| FALLBACK | The existing regular-expression rules. Alerting keeps paging from them, so a triage outage changes nothing for on-call. |
| AUDIT | Each decision with its signature, retrieved incident IDs, tool calls, prompt and skill versions, model, raw response, source and reason. |

## Where the build enforces it

| Rule | Mechanism | Code |
| ---- | --------- | ---- |
| May call `recent_deploys` and `pool_metrics` | The agent's tool list | `triage/triage_agent.py` |
| May not call a tool that changes state, page anyone or open a ticket | PreToolUse hook: only `READ_ONLY_TOOLS`, the `incident-search` subagent and `load_skill` run; anything else is refused and recorded | `triage/hooks.py` `pre_tool_use` |
| May not return less than SEV1 for a line a rule marks SEV1 | SEV1 hook after `ask_model`, before the write | `triage/hooks.py` `sev1_rule_check` |
| May not name a service other than the emitter | Domain check in `ask_model`; the answer becomes the fallback | `triage/rules.py` `matches_emitting_service` |
| May not write to incidents | The `triage` database role has `SELECT` only on `incidents` | `init.sql` (grants at the end) |
| Up to three confirmed incidents, one-sentence summary | `TriageDecision` validation (`similar_incidents` max 3, `summary` max 200 characters) | `triage/schema.py` |
| Fallback | `rule_based_triage` runs on every line; its answer is the fallback | `triage/rules.py`, `triage/worker.py` |
| Audit | One `triage_decisions` row per decision | `triage/worker.py` `audit_record`, `init.sql` |

The decision itself only annotates: it goes to `triage.decisions` and the
audit table. Nothing in the build pages, opens tickets or restarts anything.
