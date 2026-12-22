---
tags: [trigger, capability, skill-adding-ci-gates]
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill]
---
I have five tickets to add new checks to our pipeline (license headers, a bundle size script, two new lint targets, a secrets scan) and I'd like to knock them all out on one branch this week. How should I slice it so one bad one doesn't sink the rest?
