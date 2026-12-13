---
# Listing 2.11 skills/pool-exhaustion/SKILL.md.
# The runnable version is ../build/triage/skills/pool-exhaustion/SKILL.md.
name: pool-exhaustion
description: Triage database connection pool errors, such as timeouts
  acquiring a connection or "remaining connection slots are reserved".
---
1. Call pool_metrics. waiting > 50 with idle = 0 is SEV2; on checkout it
   is SEV1, because checkout failures lose orders.             #A
2. Call recent_deploys for the last 2 hours. Name a deploy within 30
   minutes of the first error in the summary.
3. Name a long-running query as the cause only if pool_metrics shows one.  #B

<!--
#A A severity rule the team agreed on. The SEV1 hook enforces the hard floor; the
   skill teaches the reasoning behind it.
#B The agent states a cause only when a tool result supports it.
-->
