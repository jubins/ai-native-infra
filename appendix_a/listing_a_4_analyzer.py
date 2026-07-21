"""
Listing A.4 — Class setup and the analyze() entry point.

IntelligentHealthChecker is the bounded-intelligence envelope.
analyze() always returns a HealthAssessment — it never throws.
Any failure in the AI path is caught and routed to the deterministic fallback.
"""
import os

import google.generativeai as genai

from listing_a_3_data_model import HealthAssessment, Severity, logger


class IntelligentHealthChecker:
    """AI-native health checker with governance guardrails."""

    LLM_TIMEOUT = 5.0                                                    # A
    ANALYSIS_PROMPT = """Analyze this log entry and return
JSON with exactly these fields:
- severity: one of "low","medium","high","critical"
- component: the service or component name
- root_cause: one-sentence root cause summary
- suggested_action: one-sentence remediation
- confidence: float from 0.0 to 1.0

Log entry: {log_line}
Return only valid JSON."""                                               # B

    def __init__(self):
        genai.configure(api_key=os.environ["GEMINI_API_KEY"])
        self.model = genai.GenerativeModel("gemini-3.1-flash-lite")

    def analyze(self, log_line: str) -> HealthAssessment:
        """Main entry point. Always returns."""
        try:
            return self._ai_analyze(log_line)                            # C
        except Exception as e:                                           # D
            logger.warning(f"AI failed ({e}), using fallback")
            return self._fallback_analyze(log_line)

# A Hard ceiling — if the LLM takes longer than 5 seconds, treat it as
#   a failure.
# B Prompt constrains LLM output to a specific JSON schema; structured
#   output is critical for machine consumption.
# C Happy path: attempt AI-powered analysis first.
# D Principle 1 in action — any AI failure (timeout, malformed JSON,
#   API error) falls through to the deterministic path. The caller never
#   sees an exception.
