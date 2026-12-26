---
tags: [trigger, capability, skill-ci-operations]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our release bot pushed its version commit and got `remote: error: GH006: Protected branch update failed for refs/heads/main. 13 of 13 required status checks are expected.` The bot's app is already on the allow list for pull requests. What do we have to change?
