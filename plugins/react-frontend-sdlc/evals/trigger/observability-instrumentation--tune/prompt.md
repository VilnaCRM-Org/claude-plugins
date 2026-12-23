---
tags: [trigger, capability, skill-observability-instrumentation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Users are hitting a white screen somewhere in checkout and we only hear about it from support. I want render crashes caught and reported, with a fallback UI. We use Sentry. How should this be wired in?
