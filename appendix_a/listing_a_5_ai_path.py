"""
Listing A.5 — The AI analysis path with timeout enforcement.

_ai_analyze() calls Gemini, enforces a latency ceiling, strips markdown
fences if present, parses JSON, and audit-logs the result before returning.
Three failure modes route to the fallback: timeout, malformed JSON, missing
fields.
"""
import json
import time

from listing_a_3_data_model import HealthAssessment, Severity


def _ai_analyze(self, log_line: str) -> HealthAssessment:
    start = time.time()
    prompt = self.ANALYSIS_PROMPT.format(log_line=log_line)
    response = self.model.generate_content(prompt)
    elapsed = time.time() - start

    if elapsed > self.LLM_TIMEOUT:                                       # A
        raise TimeoutError(f"LLM took {elapsed:.1f}s")

    text = response.text.strip()
    if text.startswith("```"):                                           # B
        text = text.split("\n", 1)[1]
        text = text.rsplit("```", 1)[0]

    data = json.loads(text)                                              # C

    assessment = HealthAssessment(
        severity=Severity(data["severity"]),
        component=data["component"],
        root_cause=data["root_cause"],
        suggested_action=data["suggested_action"],
        confidence=float(data["confidence"]),
        source="ai")

    self._audit_log(log_line, prompt, text, assessment)                  # D
    return assessment

# A Post-hoc timeout — the SDK lacks a native timeout, so we enforce our
#   own SLA after the call completes.
# B Gemini occasionally wraps JSON in Markdown fences; strip them
#   defensively.
# C Raises ValueError if the response is not valid JSON — caught by
#   analyze() and rerouted to fallback.
# D Every AI decision is audit-logged before returning (Principle 2).
