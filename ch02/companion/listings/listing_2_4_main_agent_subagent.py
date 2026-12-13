"""Listing 2.4 A main agent that hands test runs to a subagent.

The runnable version is ../build/triage/agent.py.
"""
from build_helpers import (SYSTEM_INSTRUCTIONS, StepLimitReached, describe, error,  # noqa: F401
                           model_client, repo, sandbox, skill_index)


def run_main_agent(task, tools, skills=[], max_steps=10):
    context = [SYSTEM_INSTRUCTIONS, skill_index(skills), task]       #A
    for step in range(max_steps):
        response = model_client.generate(input=context, tools=describe(tools))
        if response.stop_reason != "tool_use":
            return response.text
        request = response.tool_request
        run = tools.get(request.name)                               #B
        result = run(request.arguments) if run else error("refused")
        context = context + [request, result]
    raise StepLimitReached(task)

def run_test_subagent(args):                                        #C
    return run_main_agent(
        task="Run the test suite. Reply only with the failing tests.",
        tools={"shell": sandbox.run})

run_main_agent("Open a PR for the current branch.",                  #D
    tools={"read_file": repo.read_file, "run_tests": run_test_subagent},
    skills=["create-pr"])

# #A Each agent builds its own context. The subagent does not inherit the main agent's
#    history.
# #B The available tools form an allowlist. Requests for unavailable tools are
#    refused.
# #C The test subagent runs its own agent loop with shell access and returns only its
#    final response.
# #D The main agent can read files and run tests through the subagent, but never gets
#    direct shell access or sees the full test log.
