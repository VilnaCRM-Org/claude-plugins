---
tags: [trigger, capability, skill-cloudflare-edge]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
admin.example.org opens straight to the login form of the dashboard for anyone on the internet. I want it behind SSO for the ops group only.
