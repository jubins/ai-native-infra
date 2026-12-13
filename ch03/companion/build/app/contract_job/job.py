"""Listing 3.6: the contract job that drafts, checks and stages a contract change.

    def propose_contract_change(service, old_spec, new_spec):
        diff = spec_diff(old_spec, new_spec)                        #A
        if diff.is_empty():
            return
        draft = ask_model(
            prompt   = describe_change(diff, old_spec, new_spec),
            schema   = ContractChangeDraft,   # mapping, overlay, changelog
            timeout  = 120 s,
            fallback = None)                                        #B
        if draft is None:
            return open_review(service, diff, note = "no draft, write by hand")
        errors = check_draft(draft, diff, new_spec)                 #C
        report = replay(draft.mapping, recorded_requests(service, days = 7))  #D
        open_review(service, diff, draft, errors, report,
                    needs_approval = diff.is_breaking())            #E

The job runs in the control plane, outside the request path. Its output is a
review; nothing reaches the gateway until a person approves it and the job
publishes a bundle (contract_job/publish.py).
"""
from datetime import date

from common import config
from common.model import ask_model
from contracts.diff import MAPPABLE, spec_diff
from contracts.mapping import Mapping, MappingError
from contracts.overlay import apply_overlay

from . import draft as drafts
from .replay import recorded_requests, replay
from .review import open_review


def _field_names(spec):
    """Every property and parameter name in a contract."""
    names = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in (node.get("properties") or {}).items():
                names.add(k)
            if "name" in node and "in" in node:
                names.add(node["name"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(spec or {})
    return names


def check_draft(draft, diff, new_spec, old_spec=None):
    """Deterministic checks (Listing 3.6 #C). Returns a list of problems."""
    errors = []
    if draft.mapping:
        try:
            m = Mapping.from_dict(draft.mapping)
        except (MappingError, KeyError) as exc:
            errors.append(f"mapping: {exc}")
        else:
            old_names, new_names = _field_names(old_spec), _field_names(new_spec)
            for f in m.fields:
                if f.source not in old_names:
                    errors.append(f"mapping: {f.source} does not exist in the old contract")
                if f.target not in new_names:
                    errors.append(f"mapping: {f.target} does not exist in the new contract")
    elif any(c.cls == MAPPABLE for c in diff.changes):
        errors.append("mapping: the diff has a rename or unit change but the draft has no mapping")
    _, overlay_errors = apply_overlay(new_spec, draft.overlay)
    errors.extend(f"overlay: {e}" for e in overlay_errors)
    want = str(new_spec.get("info", {}).get("version", ""))
    if str(draft.changelog.get("version")) != want:
        errors.append(f"changelog: version {draft.changelog.get('version')} is not {want}")
    if not draft.changelog.get("changes"):
        errors.append("changelog: no changes listed")
    return errors


def propose_contract_change(service, old_spec, new_spec, *, base_version=None, send=None):
    diff = spec_diff(old_spec, new_spec)                                    # A: code decides
    if diff.is_empty():
        print(f"{service}: no change since bundle {base_version}; nothing to review")
        return None
    answer = ask_model(
        drafts.describe_change(diff, old_spec, new_spec, service),
        schema=drafts.ContractChangeDraft,
        timeout=config.CONTRACT_JOB_TIMEOUT_S,
        fallback=None,                                                      # B
        job="contract_job",
        system=drafts.SYSTEM,
        fake=lambda _prompt: drafts.fake_draft(new_spec, diff, service, date.today().isoformat()))
    common = {"base_version": base_version, "old_spec": old_spec, "new_spec": new_spec}
    if answer is None:
        return open_review(service, diff, note="no draft, write by hand", **common)
    draft = drafts.Draft.from_answer(answer)
    errors = check_draft(draft, diff, new_spec, old_spec)                   # C
    report = replay(draft.mapping, recorded_requests(service, days=config.REPLAY_DAYS),
                    send=send)                                              # D
    return open_review(service, diff, draft, errors, report,
                       needs_approval=diff.is_breaking(), **common)        # E
