---
tags: [trigger, capability, skill-rca-component-structuring]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I'm about to write a `UiRatingStars` component with hover preview, keyboard support and inline SVG stars. Our metrics gate is strict and I'd rather not refactor it three times. How should I lay out the files before writing any code?
