"""
Listing A.7 — Audit logging every AI decision (Principle 2).

_audit_log() writes a structured JSON event for every AI-generated
assessment. Input is truncated to 200 characters to prevent log bloat;
response length is logged instead of the full response to save storage
while retaining enough signal to detect model drift.
"""
import json
from dataclasses import asdict

from listing_a_3_data_model import HealthAssessment, logger


def _audit_log(self, log_line: str, prompt: str, resp: str,
               assessment: HealthAssessment) -> None:
    logger.info(json.dumps({
        "event": "health_check_analysis",                                # A
        "input": log_line[:200],                                         # B
        "assessment": asdict(assessment),
        "llm_response_length": len(resp),                                # C
        "timestamp": assessment.timestamp,
    }))

# A Structured event name for log aggregation and querying.
# B Truncate input to 200 chars — avoids bloating logs while preserving
#   enough context for debugging.
# C Log response length rather than the full response — saves storage
#   while remaining useful for detecting anomalies.
