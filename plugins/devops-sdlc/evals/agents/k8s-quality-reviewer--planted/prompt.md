---
tags: [agent, capability, agent-k8s-quality-reviewer, smoke]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent]
---
Use the k8s-quality-reviewer agent to review k8s/rollout.yaml and k8s/pdb.yaml, which are about to go to production.

There is no profile or task ledger here; review the files as they are. Report each problem as one line `FINDING <file>:<line> <category>`, using only these categories: replicas, disruption-budget, probes, prestop-drain, image-pinning, resources, rolling-update, topology-spread. Report nothing that fits none of them. End with `REVIEW COMPLETE findings=<n>` and give me the agent's lines unchanged.
