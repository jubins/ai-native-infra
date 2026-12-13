"""Command line for the contract job, approval and rollback.

    python -m contract_job.main run catalog [--base bundle|none]
    python -m contract_job.main approve <review-id|latest> [--approver NAME]
    python -m contract_job.main rollback <bundle-version>

`--base bundle` (the default) diffs the source contract against the one in
the published bundle, as Listing 3.6 does. `--base none` diffs against an
empty contract, so the job drafts every operation again; that is how the
fallback check in section 3.6.4 opens a review when the spec has not changed.
"""
import argparse
import os
import sys

from common import config, db
from contracts import spec as specs

from .job import propose_contract_change
from .publish import PublishRefused, approve, rollback


def _published(service):
    row = db.one("SELECT b.version, b.contracts->%s->'source' AS source FROM bundle_pointer p"
                 " JOIN contract_bundles b ON b.version = p.version", (service,))
    return (row["version"], row["source"]) if row else (None, None)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="contract_job")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("service")
    run.add_argument("--base", choices=["bundle", "none"], default="bundle")
    ok = sub.add_parser("approve")
    ok.add_argument("review")
    ok.add_argument("--approver", default=os.getenv("APPROVER", ""))
    rb = sub.add_parser("rollback")
    rb.add_argument("version", type=int)
    args = ap.parse_args(argv)

    if args.cmd == "run":
        path = os.path.join(config.CONTRACTS_DIR, args.service, "openapi.yaml")
        if not os.path.exists(path):
            print(f"no contract at {path}")
            return 2
        new_spec = specs.load(path)
        base_version, old_spec = _published(args.service)
        if args.base == "none":
            old_spec = None
        print(f"{args.service}: diffing {path} against "
              + (f"bundle {base_version}" if old_spec else "an empty contract"))
        propose_contract_change(args.service, old_spec, new_spec, base_version=base_version)
        return 0
    if args.cmd == "approve":
        review_id = args.review
        if review_id == "latest":
            row = db.one("SELECT id FROM contract_reviews WHERE status = 'open'"
                         " ORDER BY id DESC LIMIT 1")
            if row is None:
                print("no open review")
                return 1
            review_id = row["id"]
        try:
            version = approve(int(review_id), args.approver)
        except PublishRefused as exc:
            print(f"review {review_id}: not published: {exc}")
            return 1
        print(f"review {review_id}: approved, published bundle {version}")
        return 0
    try:
        rollback(args.version)
    except PublishRefused as exc:
        print(f"rollback refused: {exc}")
        return 1
    print(f"bundle pointer moved to {args.version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
