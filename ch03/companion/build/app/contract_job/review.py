"""open_review: stages a contract change for a person (Listing 3.6 #E).

A review row stands in for the pull request: it holds the diff, the draft,
the check results and the replay report, and the review UI shows it. Every
one of those is kept with the bundle version it produces (Table 3.6, AUDIT).
"""
from common import config, db
from contracts.overlay import apply_overlay


def open_review(service, diff, draft=None, errors=None, report=None, needs_approval=None,
                note=None, *, base_version=None, old_spec=None, new_spec=None):
    if needs_approval is None:
        needs_approval = diff.is_breaking()
    merged = new_spec
    if draft is not None:
        candidate, overlay_errors = apply_overlay(new_spec, draft.overlay)
        if not overlay_errors:
            merged = candidate
    row = db.one(
        "INSERT INTO contract_reviews (service, base_version, diff, draft, check_errors,"
        " replay_report, needs_approval, note, old_spec, new_spec, merged_spec)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (service, base_version, db.jsonb(diff.to_dict()),
         db.jsonb(draft.to_dict()) if draft is not None else None,
         db.jsonb(errors or []), db.jsonb(report.to_dict()) if report is not None else None,
         needs_approval, note, db.jsonb(old_spec), db.jsonb(new_spec), db.jsonb(merged)))
    review_id = row["id"]
    status = "checks passed" if draft is not None and not errors else (
        note or f"{len(errors or [])} check(s) failed")
    print(f"{service}: review {review_id} opened ({diff.worst()}; {status})")
    if errors:
        for e in errors:
            print(f"  check failed: {e}")
    if report is not None:
        print(f"  replay: {report.to_dict()}")
    print(f"  review: {config.REVIEW_UI_URL}/reviews/{review_id}")
    return {"id": review_id, "status": status, "needs_approval": needs_approval}
