---
tags: [trigger, capability, skill-aria-label-split-text-rendering]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
In our search dropdown the part the user typed is bold and the rest of the suggestion is grey, two spans inside the `li`. Now `getByRole('option', { name: 'Lviv' })` can't find anything, the name comes out as "Lv iv". Why?
