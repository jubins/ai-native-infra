"""
Listing A.6 — Regex-based deterministic fallback (Principle 1).

_fallback_analyze() uses keyword matching to produce a coarse severity
estimate and extract a service name by naming convention. It is fast,
always returns, and signals low confidence so downstream consumers know
the assessment requires human review.
"""
import re

from listing_a_3_data_model import HealthAssessment, Severity


def _fallback_analyze(self, log_line: str) -> HealthAssessment:
    severity = Severity.MEDIUM                                           # A
    if re.search(r"CRITICAL|FATAL|OOM|panic", log_line, re.IGNORECASE):
        severity = Severity.CRITICAL                                     # B
    elif re.search(r"ERROR|Exception|refused", log_line, re.IGNORECASE):
        severity = Severity.HIGH                                         # B
    elif re.search(r"WARN|timeout|slow", log_line, re.IGNORECASE):
        severity = Severity.MEDIUM                                       # B

    comp = re.search(r"(\w+Service|\w+Worker)", log_line)
    component = comp.group(1) if comp else "unknown"                     # C

    return HealthAssessment(
        severity=severity,
        component=component,
        root_cause="Determined by pattern matching",
        suggested_action="Review logs manually",                         # D
        confidence=0.3,
        source="fallback")

# A Default to MEDIUM when no keyword matches — a safe middle ground.
# B Keyword-based severity: simple but reliable when the LLM is unavailable.
# C Extracts the service name by convention (e.g., PaymentService,
#   OrderWorker).
# D Low confidence signals to downstream consumers that the assessment
#   requires human review.
