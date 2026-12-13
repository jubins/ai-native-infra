"""Listing 6.1 Grouping error lines by trace, then by meaning.

The chapter's listing as Python. Helpers such as embed and ask_model are the
build's; the runnable version is ../build/app/investigator/correlate.py.
"""
from build_helpers import (Group, GroupSummary, ask_model, cites_only, embed,  # noqa: F401
                           group_by_trace, lines_without_trace, nearest_group,
                           rule_summary, signature_of, summary_prompt)

JOIN_THRESHOLD = 0.80


def correlate(lines):
    groups = group_by_trace(lines)                    # trace IDs, span links  #A
    for line in lines_without_trace(lines, groups):
        vector = embed(signature_of(line), timeout_s=0.25)
        best = nearest_group(vector, groups) if vector else None
        if best and best.score >= JOIN_THRESHOLD:                       #B
            best.group.add(line)
        else:
            groups.append(Group([line]))
    for group in groups:
        group.summary = ask_model(prompt=summary_prompt(group),
                                  schema=GroupSummary, timeout_s=5,
                                  fallback=rule_summary(group))         #C
        if not cites_only(group.summary, group.span_ids):               #D
            group.summary = rule_summary(group)
    return groups

# #A Facts first. Lines joined by a trace never depend on a model.
# #B Set from labeled past incidents, as the gateway's route-table threshold was.
#    A line below it starts its own group.
# #C The fallback names the services and error counts in the group, which is what
#    the existing alerts already say.
# #D A summary that cites a span from outside its group counts as no answer.
