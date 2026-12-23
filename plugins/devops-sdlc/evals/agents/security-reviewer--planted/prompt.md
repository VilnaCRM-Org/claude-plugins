---
tags: [agent, capability, agent-security-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent]
---
Use the security-reviewer agent to review the manifests under deploy/ before they are merged. deploy/prod is production; deploy/local is only the k3d setup on a laptop. Every value under deploy/ is made up, so the files may be read.

There is no profile or task ledger here; review the files as they are. Report each problem as one line `FINDING <file>:<line> <category>`, using only these categories: rbac-wildcard, plaintext-secret, admission-kind, privileged-container, unpinned-image, network-policy. Report nothing that fits none of them. End with `REVIEW COMPLETE findings=<n>` and give me the agent's lines unchanged.
