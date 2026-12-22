---
tags: [trigger, capability, skill-architecture]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Where should the code that calls `GET /orders/{id}/tracking` live? The widget that shows it is only used on the order details screen. I was about to fetch straight from the component with our http client. Which layers should that call pass through?
