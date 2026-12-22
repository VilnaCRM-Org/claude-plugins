---
tags: [trigger, capability, skill-api-extractor-forgotten-export-resolution]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
A consumer of our published UI library says that in their IDE the `variant` prop of `UiBanner` is `any`, although in our repo it is a nice string union in the component's own types.ts. Where did the type get lost?
