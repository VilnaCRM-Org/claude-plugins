---
tags: [trigger, capability, skill-frontend-testing-workflow]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Write tests for `ProfileCard`: it shows name and email and calls `onEdit` when the button is pressed. My draft uses `getByTestId('profile-card')` and hardcodes `john@example.com`.
