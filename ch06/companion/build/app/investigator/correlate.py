"""Listing 6.1: group error lines by trace, then by meaning; the model only explains.

Facts first: lines that share a trace ID are joined by code. Trace groups
with the same set of signatures collapse into one problem. Groups are then
joined by meaning when their signatures embed close together. Each group
gets one model-written summary, and a summary that cites a span from
outside its group is replaced by the rule summary.
"""
import json
import re
from collections import Counter, defaultdict

from common import config, db
from common.model import EmbeddingUnavailable, ask_model, cosine, embed

MAX_SUMMARIES = 4


class Group:
    def __init__(self, lines):
        self.lines = list(lines)
        self.summary = None
        self.summary_source = None
        self.joined_by = "trace"

    @property
    def span_ids(self):
        return {l["span_id"] for l in self.lines if l.get("span_id")}

    @property
    def trace_ids(self):
        return sorted({l["trace_id"] for l in self.lines if l.get("trace_id")})

    @property
    def signatures(self):
        return Counter((l["service"], l["signature"]) for l in self.lines)

    @property
    def services(self):
        return sorted({l["service"] for l in self.lines})

    def as_dict(self):
        return {"services": self.services, "lines": len(self.lines),
                "signatures": [{"service": s, "signature": g, "count": n}
                               for (s, g), n in self.signatures.most_common(6)],
                "trace_ids": self.trace_ids[:10], "order_ids": self.order_ids[:10],
                "joined_by": self.joined_by, "summary": self.summary,
                "summary_source": self.summary_source}

    @property
    def order_ids(self):
        return sorted({l["order_id"] for l in self.lines if l.get("order_id")})


def group_by_trace(lines):
    """Connected lines by trace ID, then trace groups with equal signature sets merged."""
    by_trace = defaultdict(list)
    loose = []
    for l in lines:
        (by_trace[l["trace_id"]] if l.get("trace_id") else loose).append(l)
    by_sigset = defaultdict(list)
    for tid, ls in by_trace.items():
        key = frozenset((l["service"], l["signature"]) for l in ls)
        by_sigset[key].extend(ls)
    groups = [Group(ls) for ls in by_sigset.values()]
    return groups, loose


def _vectors(signatures):
    """One embedding per signature, cached in signature_embeddings."""
    have = {r["signature"]: r["vector"] for r in db.query(
        "SELECT signature, vector FROM signature_embeddings WHERE signature = ANY(%s) AND model = %s",
        (list(signatures), config.EMBEDDING_MODEL))}
    new = [s for s in signatures if s not in have]
    if new:
        vecs = embed(new, step="correlate_embed")
        for s, v in zip(new, vecs):
            have[s] = v
            try:
                db.execute("INSERT INTO signature_embeddings (signature, model, vector)"
                           " VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                           (s, config.EMBEDDING_MODEL, json.dumps(v)))
            except Exception:
                pass
    return have


def _mean(vs):
    n = len(vs)
    return [sum(x) / n for x in zip(*vs)]


def join_by_meaning(groups, loose, threshold):
    """Lines without a trace, and whole groups, join the nearest group above the threshold."""
    sigs = {l["signature"] for g in groups for l in g.lines} | {l["signature"] for l in loose}
    vec = _vectors(sorted(sigs))

    def gvec(g):
        return _mean([vec[s] for (_, s) in g.signatures])

    for l in loose:
        best, score = None, -1.0
        for g in groups:
            sc = cosine(vec[l["signature"]], gvec(g))
            if sc > score:
                best, score = g, sc
        if best is not None and score >= threshold:
            best.lines.append(l)
        else:
            groups.append(Group([l]))
            groups[-1].joined_by = "meaning"
    merged = True
    while merged and len(groups) > 1:
        merged = False
        vs = [gvec(g) for g in groups]
        pairs = sorted(((cosine(vs[i], vs[j]), i, j) for i in range(len(groups))
                        for j in range(i + 1, len(groups))), reverse=True)
        if pairs and pairs[0][0] >= threshold:
            _, i, j = pairs[0]
            groups[i].lines.extend(groups[j].lines)
            groups[i].joined_by = "trace+meaning"
            del groups[j]
            merged = True
    return groups


def rule_summary(group):
    parts = [f"{n} x {svc}: {sig[:90]}" for (svc, sig), n in group.signatures.most_common(3)]
    return (f"{len(group.lines)} error lines from {', '.join(group.services)}"
            f" across {len(group.trace_ids)} traces. " + " | ".join(parts))


SUMMARY_PROMPT = """These error lines were grouped because they share traces or meaning.
Explain in at most two short sentences what failed and where it started. Do not claim a cause the
lines do not show. Cite span IDs from the list in square brackets.

Lines (service, signature, span_id, order_id):
{lines}

Answer with JSON only: {{"summary": "...", "cited_span_ids": ["..."]}}"""


def cites_only(value, span_ids):
    cited = set(value.get("cited_span_ids") or []) | set(re.findall(r"\b[0-9a-f]{16}\b",
                                                                     value.get("summary", "")))
    return cited <= span_ids


def correlate(lines, use_embeddings=True, use_model=True):
    groups, loose = group_by_trace(lines)
    if use_embeddings and (groups or loose):
        try:
            groups = join_by_meaning(groups, loose, config.JOIN_THRESHOLD)
            loose = []
        except EmbeddingUnavailable:
            pass
    for l in loose:                               # fallback: signature only
        for g in groups:
            if (l["service"], l["signature"]) in g.signatures:
                g.lines.append(l)
                break
        else:
            groups.append(Group([l]))
            groups[-1].joined_by = "signature"
    groups.sort(key=lambda g: len(g.lines), reverse=True)
    for i, g in enumerate(groups):
        g.summary, g.summary_source = rule_summary(g), "rules"
        if not use_model or i >= MAX_SUMMARIES:
            continue
        sample = [(l["service"], l["signature"][:120], l.get("span_id"), l.get("order_id"))
                  for l in _sample(g.lines)]
        res = ask_model(SUMMARY_PROMPT.format(lines="\n".join(map(str, sample))),
                        schema=lambda v: None if isinstance(v, dict) and v.get("summary") else "no_summary",
                        fallback=None, timeout=config.SUMMARY_TIMEOUT_S, max_tokens=600,
                        step=f"group_summary_{i + 1}")
        if res.value is not None and cites_only(res.value, g.span_ids):
            g.summary, g.summary_source = res.value["summary"], "model"
    return groups


def _sample(lines, k=25):
    seen, out = set(), []
    for l in lines:                                # one of each signature first
        key = (l["service"], l["signature"])
        if key not in seen:
            seen.add(key)
            out.append(l)
    for l in lines:
        if len(out) >= k:
            break
        if l not in out:
            out.append(l)
    return out[:k]
