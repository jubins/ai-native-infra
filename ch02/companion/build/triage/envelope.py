"""Listing 2.5: ask_model, a model call inside the safety envelope.

Two forms, as in the chapter:
  ask_model(prompt, schema, ...)            one call, Listing 2.5
  ask_model(agent=..., task=..., ...)       an agent run, Listing 2.12

Either way one deadline covers the whole call, retries included; provider
errors get one retry for 429, 5xx and resets while time remains; a truncated,
malformed, low-confidence or domain-contradicting answer becomes the fallback;
and every result carries its source and reason (Table 2.1).
"""
import time
from dataclasses import dataclass, field

import config
import providers
import usage
from agent import StepLimitReached, run_main_agent
from providers import ProviderError, Timeout


@dataclass
class Result:
    value: dict
    source: str                       # model | fallback
    reason: str = None
    usage: dict = field(default_factory=dict)
    trace: dict = field(default_factory=dict)
    model: str = ""


def _fallback(fallback, reason, collected, trace, model):
    return Result(dict(fallback), "fallback", reason, collected.totals(), trace, model)


def ask_model(prompt=None, schema=None, *, agent=None, task=None, timeout, fallback,
              min_confidence=0.0, domain_check=None, retries=1, provider=None,
              job="ask_model"):
    provider = provider or providers.get_provider()
    model = "fake" if provider.name == "fake" else f"{provider.name}:{config.TRIAGE_MODEL}"
    if agent is not None:
        schema = agent.output
    deadline = time.monotonic() + timeout                                   # #A
    trace = {}
    with usage.collect() as collected:
        response = None
        for attempt in range(retries + 1):
            try:
                if agent is not None:
                    response = run_main_agent(agent, task, deadline=deadline,
                                              provider=provider, trace=trace)
                else:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise Timeout()
                    response = providers.generate(
                        provider, system=schema.describe(),
                        messages=[{"role": "user", "content": prompt}],
                        max_tokens=1024, timeout_s=remaining, job=job)
                    trace.setdefault("raw_responses", []).append(
                        {"agent": job, "stop_reason": response.stop_reason,
                         "text": response.text})
                break
            except (Timeout, ProviderError, StepLimitReached) as error:
                trace.setdefault("errors", []).append(f"{type(error).__name__}: {error}")
                if (not getattr(error, "retryable", False) or attempt == retries
                        or time.monotonic() >= deadline):
                    return _fallback(fallback, f"{type(error).__name__}: {error}",
                                     collected, trace, model)
            except Exception as error:     # a bug in the model path is a fallback, not a crash
                return _fallback(fallback, f"error: {type(error).__name__}: {error}",
                                 collected, trace, model)
        answer = schema.try_validate_json(response.text)                     # #B
        if response.stop_reason == "max_tokens" or answer is None:
            return _fallback(fallback, "invalid", collected, trace, model)
        if answer.get("confidence", 1.0) < min_confidence:
            return _fallback(fallback, "low_confidence", collected, trace, model)
        if domain_check and not domain_check(answer):                       # #C
            return _fallback(fallback, "domain_check", collected, trace, model)
        return Result(answer, "model", None, collected.totals(), trace, model)  # #D
