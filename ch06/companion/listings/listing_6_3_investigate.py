"""Listing 6.3 The investigation loop.

The chapter's listing as Python. The runnable version is
../build/app/investigator/main.py (investigate), with its tools in tools.py.
"""
import time

from build_helpers import (NextStep, READ_ONLY_TOOLS, Stop, ask_model,  # noqa: F401
                           build_candidate, next_step_prompt, platform_context)


def investigate(alert, max_steps=8, deadline_s=180):
    deadline = time.monotonic() + deadline_s
    context = platform_context(alert.service)                          #A
    evidence = [alert]
    for step in range(max_steps):
        plan = ask_model(prompt=next_step_prompt(context, evidence),
                         schema=NextStep, timeout_s=20,
                         fallback=Stop(reason="model_unavailable"))
        if plan.done or time.monotonic() > deadline:
            break
        evidence.append(READ_ONLY_TOOLS[plan.tool](**plan.args))       #B
    return build_candidate(alert, evidence)                             #C

# #A Owners, Does NOT sentences, callers and recent incidents, loaded before the first question.
# #B The allowlist holds read-only tools only. A tool name the model invents fails here.
# #C Code fills in the severity and owners from rules and the registry.
