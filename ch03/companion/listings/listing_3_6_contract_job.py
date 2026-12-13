"""Listing 3.6 The contract job that drafts, checks and stages a contract change.

The runnable version is ../build/app/contract_job/job.py.
"""
from build_helpers import (ContractChangeDraft, ask_model, check_draft,  # noqa: F401
                           describe_change, open_review, recorded_requests, replay,
                           spec_diff)


def propose_contract_change(service, old_spec, new_spec):
    diff = spec_diff(old_spec, new_spec)                        #A
    if diff.is_empty():
        return
    draft = ask_model(
        prompt=describe_change(diff, old_spec, new_spec),
        schema=ContractChangeDraft,       # mapping, overlay, changelog
        timeout_s=120,
        fallback=None)                                          #B
    if draft is None:
        return open_review(service, diff, note="no draft, write by hand")
    errors = check_draft(draft, diff, new_spec)                 #C
    report = replay(draft.mapping, recorded_requests(service, days=7))    #D
    open_review(service, diff, draft, errors, report,
                needs_approval=diff.is_breaking())              #E

# #A The diff is computed by code. The model never decides whether a change is
#    breaking.
# #B Without a draft, the change still goes to review. The model saves time but is not
#    required.
# #C Deterministic checks: every mapped field exists in both specs, overlay actions
#    touch text only, and constraints in text match the schema.
# #D The replay passes a week of recorded requests through the mapping and compares
#    results with the old version.
# #E Breaking changes need a named approver. Additive ones merge once the checks pass
#    and a reviewer accepts the pull request.
