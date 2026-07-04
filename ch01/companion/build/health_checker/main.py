"""
Assembles Listings 1.4 – 1.9 into a single runnable module.

Each listing file is the incremental step the chapter walks through.
This file wires them together so the full health checker can be run
end to end:

    python main.py                        # runs the Listing 1.9 test harness
    python listing_1_9_smoke_test.py      # same, imported from this module

Run:
    export GEMINI_API_KEY="your-key"      # optional; fallback runs without it
    python main.py
"""
from listing_1_4_data_model import Severity, HealthAssessment, logger  # noqa: F401
from listing_1_5_analyzer import IntelligentHealthChecker
from listing_1_6_ai_path import _ai_analyze
from listing_1_7_fallback import _fallback_analyze
from listing_1_8_audit_log import _audit_log

# Attach the method listings to the class (incremental build pattern).
IntelligentHealthChecker._ai_analyze = _ai_analyze
IntelligentHealthChecker._fallback_analyze = _fallback_analyze
IntelligentHealthChecker._audit_log = _audit_log

if __name__ == "__main__":
    import listing_1_9_smoke_test  # noqa: F401
