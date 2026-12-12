"""Listing 1.3: an autoscaler that reasons over context, with the static
rule as its floor.

static_rule      scale up when CPU utilization exceeds 70 percent
should_scale_up  ask_model with schema ScaleDecision (scale_up, reason,
                 confidence), timeout 2 s, min_confidence 0.6, and the
                 static decision as the fallback. A timeout, a malformed
                 answer or a low-confidence answer all return static_rule.
"""
from dataclasses import asdict, dataclass

from common import config
from common.model import ask_model


@dataclass(frozen=True)
class Metrics:
    cpu_percent: float
    request_rate_rps: float
    request_rate_change_pct: float     # versus ten minutes ago
    queue_depth: int                   # requests waiting on the database pool
    p95_latency_ms: float


@dataclass(frozen=True)
class Context:
    time_of_day: str
    pods: int
    notes: str = ""


@dataclass(frozen=True)
class ScaleDecision:
    scale_up: bool
    reason: str
    confidence: float | None = None

    @classmethod
    def parse(cls, obj):
        if not isinstance(obj, dict) or set(obj) != {"scale_up", "reason", "confidence"}:
            raise ValueError("answer must have exactly scale_up, reason, confidence")
        if not isinstance(obj["scale_up"], bool) or not isinstance(obj["reason"], str):
            raise ValueError("scale_up must be a boolean and reason a string")
        c = obj["confidence"]
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 1:
            raise ValueError("confidence must be a number from 0 to 1")
        return cls(obj["scale_up"], obj["reason"], float(c))


def static_rule(metrics):                                                     #A
    return ScaleDecision(scale_up=metrics.cpu_percent > config.CPU_THRESHOLD,
                         reason=f"static rule: cpu_percent > {config.CPU_THRESHOLD:g}")


def should_scale_up(metrics, context):
    return ask_model(
        describe(metrics, context),                                           #B
        schema=ScaleDecision,              # scale_up, reason, confidence
        timeout=config.SCALE_TIMEOUT_S,
        min_confidence=config.SCALE_MIN_CONFIDENCE,                           #C
        fallback=static_rule(metrics),                                        #D
        job="should_scale_up",
        max_tokens=300,
        fake=lambda _p: fake_decision(metrics),
    )


def describe(metrics, context):
    return "\n".join([
        "You decide whether a web service needs one more pod right now.",
        f"Metrics: {asdict(metrics)}",
        f"Context: {asdict(context)}",
        "Scale up only when demand on the service is rising or requests are queueing.",
        "CPU from background work alone is not a reason to scale up.",
        'Answer with JSON only: {"scale_up": true|false, "reason": "<one sentence>",'
        ' "confidence": <0..1>}',
    ])


def fake_decision(metrics):
    """Deterministic stand-in for the model (MODEL_PROVIDER=fake)."""
    queueing = metrics.queue_depth > 100
    rising = metrics.request_rate_change_pct > 20
    return {"scale_up": queueing or rising,
            "reason": ("requests are queueing" if queueing else
                       "request rate is rising" if rising else
                       "demand is flat; the CPU is busy with something else"),
            "confidence": 0.85}
