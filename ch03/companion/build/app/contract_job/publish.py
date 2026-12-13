"""Approval, publish and rollback (section 3.4.3).

approve() is what the review UI's button and scripts/approve_review.sh call.
It refuses to publish a review whose checks failed, a mapping whose replay
did not pass, or a breaking change with no named approver. Publishing writes
a new contract_bundles row with the next version and moves bundle_pointer to
it; rollback() moves the pointer back. The gateway picks up either on its next
refresh. Nothing here calls a model.
"""
import copy

from common import db
from contracts.bundle import Bundle


class PublishRefused(Exception):
    pass


def approve(review_id, approver=""):
    review = db.one("SELECT * FROM contract_reviews WHERE id = %s", (review_id,))
    if review is None:
        raise PublishRefused(f"no review {review_id}")
    if review["status"] != "open":
        raise PublishRefused(f"review {review_id} is {review['status']}")
    if review["check_errors"]:
        raise PublishRefused("checks failed; fix the draft and run the job again")
    draft = review["draft"] or {}
    replay = review["replay_report"] or {}
    if draft.get("mapping") and not replay.get("ok"):
        raise PublishRefused("the mapping has not passed replay")
    approver = (approver or "").strip()
    if review["needs_approval"] and not approver:
        raise PublishRefused("a breaking change needs a named approver")
    approver = approver or "checks-passed"

    current = db.one("SELECT b.version, b.contracts FROM bundle_pointer p"
                     " JOIN contract_bundles b ON b.version = p.version")
    contracts = copy.deepcopy(current["contracts"]) if current else {}
    service = review["service"]
    previous = contracts.get(service, {})
    mappings = list(previous.get("mappings", []))
    if draft.get("mapping"):
        mappings.append(draft["mapping"])
    contracts[service] = {
        "prefix": f"/{service}",
        "contract_version": str(review["new_spec"].get("info", {}).get("version", "")),
        "source": review["new_spec"],
        "merged": review["merged_spec"],
        "mappings": mappings,
        "changelog": previous.get("changelog", []) + ([draft["changelog"]]
                                                      if draft.get("changelog") else []),
        "review_id": review_id,
    }
    Bundle(0, contracts)            # compiles every contract; raises before anything is written

    with db.connect() as conn:
        with conn.transaction():
            version = conn.execute(
                "INSERT INTO contract_bundles (review_id, approved_by, contracts)"
                " VALUES (%s,%s,%s) RETURNING version",
                (review_id, approver, db.jsonb(contracts))).fetchone()["version"]
            conn.execute("INSERT INTO bundle_pointer (id, version, moved_by) VALUES (true,%s,%s)"
                         " ON CONFLICT (id) DO UPDATE SET version = EXCLUDED.version,"
                         " moved_at = now(), moved_by = EXCLUDED.moved_by",
                         (version, f"approve review {review_id}"))
            conn.execute("UPDATE contract_reviews SET status = 'published', approved_by = %s,"
                         " approved_at = now(), bundle_version = %s WHERE id = %s",
                         (approver, version, review_id))
    return version


def rollback(version, who="rollback"):
    if db.one("SELECT version FROM contract_bundles WHERE version = %s", (version,)) is None:
        raise PublishRefused(f"no bundle {version}")
    db.execute("UPDATE bundle_pointer SET version = %s, moved_at = now(), moved_by = %s",
               (version, who))
    return version
