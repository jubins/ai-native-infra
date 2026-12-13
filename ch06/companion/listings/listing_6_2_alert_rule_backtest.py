"""Listing 6.2 A proposed alert rule and the backtest it must pass.

The chapter's listing as Python, with the two Prometheus rules as YAML text.
The runnable version is ../build/app/proposer/main.py; the rules the build
loads are in ../build/prometheus/rules.yml.
"""
from datetime import timedelta

from build_helpers import ForReview, Rejected, backtest, last  # noqa: F401

RULES = """
# current rule: a cause, paged on every ERROR line from Orders
- alert: OrdersErrorLine
  expr: increase(log_errors_total{service="orders"}[1m]) > 0             #A
# proposed rule: a symptom, from the 6-hour row of the SRE Workbook
- alert: OrdersBurnRate6h
  expr: burn_rate:orders_requests:6h > 6 and burn_rate:orders_requests:30m > 6
"""


def accept(proposal, history=None):
    history = history or last(timedelta(days=7))
    replay = backtest(proposal.rules, history)                            #B
    if replay.missed_incidents:                                           #C
        return Rejected("silent during a confirmed incident")
    return ForReview(proposal, pages_before=replay.old_pages,
                     pages_after=replay.new_pages)                        #D

# #A Fires on causes, including ones no customer notices.
# #B Replays the proposed rules against the last seven days of metrics and alerts.
# #C A rule that would have stayed silent during a confirmed incident never reaches a reviewer.
# #D Code reports the page counts. The owning team reads them and decides.
