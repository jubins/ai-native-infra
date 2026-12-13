"""Print the audit trail (Table 3.6, AUDIT): reviews, bundles and the pointer.

    python -m tools.show_audit
"""
from common import db


def main():
    pointer = db.one("SELECT version, moved_at, moved_by FROM bundle_pointer")
    print("bundle pointer:", f"{pointer['version']} (moved by {pointer['moved_by']}"
          f" at {pointer['moved_at']:%Y-%m-%d %H:%M:%S})" if pointer else "none yet")
    print("\nreviews")
    for r in db.query("SELECT id, service, status, diff->>'class' AS cls, needs_approval, note,"
                      " jsonb_array_length(check_errors) AS failed,"
                      " CASE WHEN replay_report IS NULL THEN '-' WHEN (replay_report->>'skipped')::bool"
                      " THEN 'skipped' WHEN (replay_report->>'ok')::bool THEN 'passed'"
                      " ELSE 'failed' END AS replay, approved_by, bundle_version"
                      " FROM contract_reviews ORDER BY id"):
        draft = "no draft" if r["note"] else f"checks failed={r['failed']}"
        print(f"  #{r['id']} {r['service']:<8} {r['status']:<9} {r['cls']:<22} {draft:<16}"
              f" replay={r['replay']} approver={r['approved_by'] or '-'}"
              f" bundle={r['bundle_version'] or '-'}")
    print("\nbundles")
    for b in db.query("SELECT version, created_at, review_id, approved_by,"
                      " (SELECT string_agg(k, ',') FROM jsonb_object_keys(contracts) k) AS services"
                      " FROM contract_bundles ORDER BY version"):
        print(f"  v{b['version']} {b['created_at']:%Y-%m-%d %H:%M:%S} review={b['review_id']}"
              f" approver={b['approved_by']} services={b['services']}")


if __name__ == "__main__":
    main()
