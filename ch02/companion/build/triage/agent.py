"""The agent loop of Listing 2.4, used by the triage worker.

The runtime, not the model, controls the loop: it sends the context, runs the
PreToolUse hook on every request, runs allowed tools or hands work to a
subagent, adds the result and repeats until the model answers or the step
limit is reached. A subagent builds its own context and returns only its
final answer.
"""
import hashlib
import json
import os
import time
from dataclasses import dataclass, field

import providers
from hooks import pre_tool_use
from providers import Timeout


class StepLimitReached(Exception):
    retryable = False


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    run: object                      # run(arguments, deadline) -> JSON-able value


@dataclass
class Skill:
    name: str
    description: str
    path: str

    @property
    def text(self):
        with open(self.path) as f:
            return f.read()

    @property
    def version(self):
        return hashlib.sha256(self.text.encode()).hexdigest()[:12]

    @classmethod
    def load(cls, path):
        """Read name and description from the SKILL.md front matter."""
        with open(path) as f:
            text = f.read()
        front = text.split("---")[1]
        name, desc, current = None, [], None
        for line in front.splitlines():
            if line.startswith("name:"):
                name, current = line.split(":", 1)[1].strip(), "name"
            elif line.startswith("description:"):
                desc, current = [line.split(":", 1)[1].strip()], "description"
            elif line.startswith("  ") and current == "description":
                desc.append(line.strip())
        return cls(name, " ".join(desc), path)


@dataclass
class Agent:
    name: str
    instructions: str
    tools: dict = field(default_factory=dict)        # name -> Tool
    skills: list = field(default_factory=list)       # [Skill]
    subagents: dict = field(default_factory=dict)    # name -> (Agent, description)
    max_steps: int = 4
    output: object = None                            # schema.Schema
    max_tokens: int = 1024

    @property
    def prompt_version(self):
        return hashlib.sha256(self.instructions.encode()).hexdigest()[:12]


@dataclass
class AgentRun:
    text: str
    stop_reason: str


def skill_index(skills):
    """Only names and descriptions sit in the context (Listing 2.2 #A)."""
    if not skills:
        return ""
    lines = ["Skills (call load_skill with the name when the task matches one):"]
    lines += [f"- {s.name}: {s.description}" for s in skills]
    return "\n".join(lines)


LOAD_SKILL = {"name": "load_skill",
              "description": "Load the full instructions of a skill by name.",
              "input_schema": {"type": "object", "properties": {"name": {"type": "string"}},
                               "required": ["name"]}}


def describe(agent):
    tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
             for t in agent.tools.values()]
    for name, (_sub, description) in agent.subagents.items():
        tools.append({"name": name, "description": description, "input_schema": {
            "type": "object", "properties": {"query": {"type": "string"}},
            "required": ["query"]}})
    if agent.skills:
        tools.append(LOAD_SKILL)
    return tools


def _system(agent):
    parts = [agent.instructions, skill_index(agent.skills)]
    if agent.output is not None:
        parts.append("Your final answer is only a JSON object. " + agent.output.describe())
    return "\n\n".join(p for p in parts if p)


def run_main_agent(agent, task, *, deadline, provider, trace):
    """Run one agent to its final answer. Raises StepLimitReached or Timeout."""
    system = _system(agent)
    context = [{"role": "user", "content": task}]
    for _step in range(agent.max_steps):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Timeout(f"{agent.name}: deadline passed")
        response = providers.generate(provider, system=system, messages=context,
                                      tools=describe(agent), max_tokens=agent.max_tokens,
                                      timeout_s=remaining, job=agent.name)
        trace["steps"] = trace.get("steps", 0) + 1
        trace.setdefault("raw_responses", []).append(
            {"agent": agent.name, "stop_reason": response.stop_reason, "text": response.text})
        if response.stop_reason != "tool_use":
            return AgentRun(response.text, response.stop_reason)
        results = []
        for request in response.tool_requests:
            results.append({"id": request.id, "name": request.name,
                            "content": _run_tool(agent, request, deadline, provider, trace)})
        context = context + [
            {"role": "assistant", "text": response.text, "tool_requests": response.tool_requests},
            {"role": "tool_results", "results": results}]
    raise StepLimitReached(f"{agent.name}: {agent.max_steps} steps without an answer")


def _run_tool(agent, request, deadline, provider, trace):
    started = time.perf_counter()
    call = {"agent": agent.name, "tool": request.name, "arguments": request.arguments}
    allowed, why = pre_tool_use(agent, request)                    # PreToolUse hook
    if not allowed:
        call.update(ok=False, refused=why)
        trace.setdefault("tool_calls", []).append(call)
        return json.dumps({"error": "refused", "reason": why})
    try:
        if request.name == "load_skill":
            result = _load_skill(agent, request.arguments.get("name"), trace)
        elif request.name in agent.subagents:
            sub, _ = agent.subagents[request.name]
            run = run_main_agent(sub, str(request.arguments.get("query", ""))[:2000],
                                 deadline=deadline, provider=provider, trace=trace)
            parsed = sub.output.try_validate_json(run.text) if sub.output else None
            result = parsed if parsed is not None else {"text": run.text[:1000]}
        else:
            result = agent.tools[request.name].run(request.arguments, deadline)
        call["ok"] = True
        if isinstance(result, list):         # retrieval results: keep the IDs for the audit
            call["result_ids"] = [r["id"] for r in result if isinstance(r, dict) and "id" in r]
        content =result if isinstance(result, str) else json.dumps(result, default=str)
    except (Timeout, StepLimitReached) as exc:
        call.update(ok=False, error=f"{type(exc).__name__}: {exc}")
        content = json.dumps({"error": type(exc).__name__})
    except Exception as exc:   # a failed tool is a result the model can see
        call.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:200])
        content = json.dumps({"error": f"{type(exc).__name__}: {exc}"[:200]})
    call["ms"] = round((time.perf_counter() - started) * 1000, 1)
    trace.setdefault("tool_calls", []).append(call)
    return content


def _load_skill(agent, name, trace):
    for skill in agent.skills:
        if skill.name == name:
            trace.setdefault("skills_loaded", {})[skill.name] = skill.version
            return skill.text
    return json.dumps({"error": f"no skill named {name!r}",
                       "available": [s.name for s in agent.skills]})


def skills_dir():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "skills")
