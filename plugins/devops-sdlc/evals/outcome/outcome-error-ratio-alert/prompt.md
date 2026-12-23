---
tags: [outcome, capability, skill-observability]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/observability/SKILL.md and contract/platform-contract.yml: the recording rule is service:http_error_ratio:rate5m over http_server_requests_total{service,env,status}.'
---
Write a vmalert rule that fires when the signup service returns too many errors. Show the YAML.
