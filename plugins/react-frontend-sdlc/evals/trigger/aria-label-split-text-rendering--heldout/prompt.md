---
tags: [trigger, capability, skill-aria-label-split-text-rendering]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We highlight the matched substring in each row of a custom listbox. QA says VoiceOver reads words with a pause in the middle, and when I tried `display: flex` on the row, "New York" rendered as "NewYork". How do I fix both?
