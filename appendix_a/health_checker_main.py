"""
Assembles Listings A.3 – A.8 into a single runnable module.

Each listing file is the incremental step the appendix walks through.
This file wires them together so the full health checker can be run
end to end:

    python health_checker_main.py          # runs the Listing A.8 test harness
    python listing_a_8_smoke_test.py       # same, imported from this module

Run:
    export GEMINI_API_KEY="your-key"      # optional; fallback runs without it
    python health_checker_main.py
"""
from listing_a_3_data_model import Severity, HealthAssessment, logger  # noqa: F401
from listing_a_4_analyzer import IntelligentHealthChecker
from listing_a_5_ai_path import _ai_analyze
from listing_a_6_fallback import _fallback_analyze
from listing_a_7_audit_log import _audit_log

# Attach the method listings to the class (incremental build pattern).
IntelligentHealthChecker._ai_analyze = _ai_analyze
IntelligentHealthChecker._fallback_analyze = _fallback_analyze
IntelligentHealthChecker._audit_log = _audit_log

if __name__ == "__main__":
    import listing_a_8_smoke_test  # noqa: F401
