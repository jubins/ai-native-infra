"""The local review UI (section 3.6.4): the stand-in for a pull request.

    http://localhost:8090/            open and published reviews
    http://localhost:8090/reviews/N   one review: diff, draft, checks, replay

The approve button publishes the next bundle through contract_job.publish.
The review UI has no model key and makes no model calls.
"""
import html
import json

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse

from common import db
from contract_job.publish import PublishRefused, approve

app = FastAPI(title="review-ui")

STYLE = """<style>body{font:14px/1.45 system-ui,sans-serif;max-width:960px;margin:2em auto;
padding:0 1em;color:#222}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid
#ddd;padding:6px;text-align:left;vertical-align:top}pre{background:#f6f6f6;padding:10px;
overflow:auto;font-size:12px}.bad{color:#a00}.ok{color:#070}button{padding:6px 14px}</style>"""


def _page(title, body):
    return HTMLResponse(f"<!doctype html><title>{html.escape(title)}</title>{STYLE}"
                        f"<h1>{html.escape(title)}</h1>{body}")


def _pre(value):
    return f"<pre>{html.escape(json.dumps(value, indent=2, default=str))}</pre>"


@app.get("/health")
def health():
    return {"status": "ok", "service": "review-ui"}


@app.get("/", response_class=HTMLResponse)
def index():
    rows = db.query("SELECT id, created_at, service, status, needs_approval, note,"
                    " jsonb_array_length(check_errors) AS failed, bundle_version, approved_by"
                    " FROM contract_reviews ORDER BY id DESC LIMIT 50")
    pointer = db.one("SELECT version, moved_by FROM bundle_pointer")
    body = (f"<p>Gateway bundle: <b>{pointer['version'] if pointer else 'none yet'}</b></p>"
            "<table><tr><th>#</th><th>service</th><th>status</th><th>checks</th>"
            "<th>bundle</th><th>approved by</th></tr>")
    for r in rows:
        checks = "no draft" if r["note"] else (
            f"<span class=bad>{r['failed']} failed</span>" if r["failed"] else
            "<span class=ok>passed</span>")
        body += (f"<tr><td><a href='/reviews/{r['id']}'>{r['id']}</a></td>"
                 f"<td>{html.escape(r['service'])}</td><td>{r['status']}</td><td>{checks}</td>"
                 f"<td>{r['bundle_version'] or ''}</td>"
                 f"<td>{html.escape(r['approved_by'] or '')}</td></tr>")
    return _page("Contract reviews", body + "</table>")


@app.get("/reviews/{review_id}", response_class=HTMLResponse)
def show(review_id: int, msg: str = ""):
    r = db.one("SELECT * FROM contract_reviews WHERE id = %s", (review_id,))
    if r is None:
        return _page("Not found", "<p>No such review.</p>")
    draft = r["draft"] or {}
    body = "<p><a href='/'>All reviews</a></p>"
    if msg:
        body += f"<p><b>{html.escape(msg)}</b></p>"
    body += (f"<p>Service <b>{html.escape(r['service'])}</b>, base bundle "
             f"{r['base_version'] or 'none'}, status <b>{r['status']}</b>, class "
             f"<b>{r['diff'].get('class')}</b>"
             + (" (breaking: a named approver is required)" if r["needs_approval"] else "")
             + "</p>")
    if r["note"]:
        body += f"<p class=bad>{html.escape(r['note'])}</p>"
    body += "<h2>Diff (computed by code)</h2>" + _pre(r["diff"]["changes"])
    body += "<h2>Checks</h2>" + ("<p class=ok>All checks passed.</p>" if not r["check_errors"]
                                 else _pre(r["check_errors"]))
    if r["replay_report"] is not None:
        body += "<h2>Replay</h2>" + _pre(r["replay_report"])
    if draft:
        body += ("<h2>Draft overlay</h2>" + _pre(draft.get("overlay"))
                 + "<h2>Draft mapping</h2>" + _pre(draft.get("mapping"))
                 + "<h2>Draft changelog entry</h2>" + _pre(draft.get("changelog")))
    if r["status"] == "open":
        body += (f"<h2>Approve</h2><form method=post action='/reviews/{review_id}/approve'>"
                 "<input name=approver placeholder='your name'> "
                 "<button>Approve and publish</button></form>")
    else:
        body += (f"<p>Approved by {html.escape(r['approved_by'] or '')} at {r['approved_at']},"
                 f" published as bundle {r['bundle_version']}.</p>")
    return _page(f"Review {review_id}", body)


@app.post("/reviews/{review_id}/approve", response_class=HTMLResponse)
def approve_form(review_id: int, approver: str = Form("")):
    try:
        version = approve(review_id, approver)
        msg = f"Published bundle {version}. The gateway loads it on its next refresh."
    except PublishRefused as exc:
        msg = f"Not published: {exc}"
    return show(review_id, msg)
