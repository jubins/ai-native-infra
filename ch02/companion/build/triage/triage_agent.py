"""TRIAGE_AGENT: the agent definition in the comment of Listing 2.12.

  model and effort from .env, max_steps 4, output TriageDecision,
  tools [recent_deploys, pool_metrics], skills [pool-exhaustion],
  subagents [incident-search]
"""
import os

import config
import tools
from agent import Agent, Skill, Tool, skills_dir
from schema import IncidentSearchResult, TriageDecision

TRIAGE_INSTRUCTIONS = """\
You triage one error log line from an e-commerce platform for the on-call engineer.
Your answer annotates an alert that already pages on-call. You advise; you act on nothing.
- Assign severity (SEV1 highest), the owning service, and a category.
- The owning service is the service that emitted the line.
- Write a one-sentence summary. State a cause only when a tool result supports it.
- Use the tools to check pool metrics, recent deploys and confirmed past incidents.
- similar_incidents lists up to three incident IDs returned by incident-search.
- confidence is how likely your severity and category are to be correct, from 0 to 1."""

INCIDENT_SEARCH_INSTRUCTIONS = """\
You search confirmed past incidents for ones that match an error log line.
Call search_incidents once with the log line. Keep only incidents that describe
the same kind of failure. Reply with incident_ids, most similar first, and short notes."""

INCIDENT_SEARCH = Agent(
    name="incident-search",
    instructions=INCIDENT_SEARCH_INSTRUCTIONS,
    tools={"search_incidents": Tool(
        "search_incidents",
        "Find the three confirmed incidents closest in meaning to a query (pgvector).",
        {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        tools.search_incidents)},
    max_steps=3,
    output=IncidentSearchResult,
    max_tokens=512,
)

TRIAGE_AGENT = Agent(
    name="triage",
    instructions=TRIAGE_INSTRUCTIONS,
    tools={
        "recent_deploys": Tool(
            "recent_deploys",
            "Deploys in the last N hours (default 2), optionally for one service. Read-only.",
            {"type": "object", "properties": {
                "service": {"type": "string"}, "hours": {"type": "integer"}}},
            tools.recent_deploys),
        "pool_metrics": Tool(
            "pool_metrics",
            "Connection pool state for a service: size, in_use, idle, waiting and "
            "long-running queries. Read-only.",
            {"type": "object", "properties": {"service": {"type": "string"}},
             "required": ["service"]},
            tools.pool_metrics),
    },
    skills=[Skill.load(os.path.join(skills_dir(), "pool-exhaustion", "SKILL.md"))],
    subagents={"incident-search": (
        INCIDENT_SEARCH,
        "Hand off a search of confirmed past incidents; returns up to three incident IDs.")},
    max_steps=config.MAX_STEPS,
    output=TriageDecision,
    max_tokens=config.MAX_OUTPUT_TOKENS,
)
