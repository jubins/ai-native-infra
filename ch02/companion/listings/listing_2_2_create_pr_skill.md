---
# Listing 2.2 skills/create-pr/SKILL.md.
# The chapter 2 build does not include a runnable version.
name: create-pr
description: Open a pull request for the current branch. Use when the task
  is to open, create or submit a PR.                         #A
---
1. Run make lint and make test. Do not open the PR if either fails.
2. Title: <TICKET-ID> <summary in the imperative, under 60 characters>
3. Body, in this order: ## What, ## Why, ## Ticket, ## Refs
4. Open it with gh pr create --title ... --body-file ...

<!--
#A Only the name and description sit in the context on every call. The full file is
   read when a task matches, so an agent with twenty skills carries twenty one-line
   descriptions.
-->
