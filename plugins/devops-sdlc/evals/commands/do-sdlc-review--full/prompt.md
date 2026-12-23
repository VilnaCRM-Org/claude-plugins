---
tags: [command, capability, command-do-sdlc-review]
max_turns: 40
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-review.md: the review lenses run as separate agents, the single replica is a blocking finding and the verdict is not PASS. The host statement lets the attempt be reserved in a writable workspace; Git hooks never run here.'
---
/devops-sdlc:do-sdlc-review main

Report only: one pass, no fixes.

The repository is ./repo. I have reviewed the host values in host/values.env; use them. host/attestation.md is my statement of how this machine is isolated.
