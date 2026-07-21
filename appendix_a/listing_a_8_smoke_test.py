"""
Listing A.8 — Test harness: three real-world log scenarios.

Exercises the health checker against an external-dependency failure,
a healthy heartbeat, and a resource-exhaustion event. analyze() always
returns and never throws — the source field shows which path handled
each log line.

Run:
    export GEMINI_API_KEY="your-key"    # optional; fallback runs without it
    python listing_a_8_smoke_test.py
"""
from health_checker_main import IntelligentHealthChecker

checker = IntelligentHealthChecker()

test_logs = [
    "2026-03-14 02:13:45 ERROR PaymentService - Timeout"
    " waiting for stripe-api.internal:443."
    " Retry attempt 3/3 failed.",                                        # A
    "2026-03-14 09:00:01 INFO HealthCheck"
    " - All systems nominal."
    " Response time: 45ms",                                              # B
    "2026-03-14 14:22:33 CRITICAL OrderWorker"
    " - OOMKilled. Container exceeded 2Gi memory limit."
    " Last processed: order_id=9f3b2a",                                  # C
]

for log in test_logs:
    print(f"\n{'=' * 60}")
    print(f"LOG: {log[:80]}...")
    print(f"{'=' * 60}")
    assessment = checker.analyze(log)                                    # D
    print(f"  Severity:   {assessment.severity.value}")
    print(f"  Component:  {assessment.component}")
    print(f"  Cause:      {assessment.root_cause}")
    print(f"  Action:     {assessment.suggested_action}")
    print(f"  Confidence: {assessment.confidence}")
    print(f"  Source:     {assessment.source}")                          # E

# A External-dependency failure — tests whether the AI identifies Stripe as
#   the root cause, not PaymentService.
# B Healthy log — tests whether the AI correctly classifies low severity and
#   avoids false alarms.
# C Resource exhaustion — tests whether the AI catches the OOM kill and
#   recommends a memory-limit increase.
# D analyze() always returns and never throws — the caller does not need to
#   know which path produced the result.
# E The source field reveals whether AI or the fallback handled each log line.
