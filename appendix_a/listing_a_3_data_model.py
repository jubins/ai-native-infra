"""
Listing A.3 — Data model: Severity enum and HealthAssessment dataclass.

Defines the contract between the AI path and the deterministic fallback.
Both paths must produce a HealthAssessment — downstream code never needs
to know which path generated the result.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("health_checker")


class Severity(str, Enum):                                               # A
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class HealthAssessment:
    severity: Severity
    component: str
    root_cause: str
    suggested_action: str
    confidence: float
    source: str             # "ai" or "fallback"                         # B
    timestamp: str = ""

    def __post_init__(self):                                             # C
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()

# A The enum constrains severity to exactly four values; both AI and fallback
#   paths must use these.
# B "ai" or "fallback" — every assessment records how it was produced,
#   supporting auditability (Principle 2).
# C Auto-populates a UTC timestamp so every assessment is temporally traceable.
