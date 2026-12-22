---
tags: [trigger, capability, skill-mui-autocomplete-freesolo-ghost-text]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Typing "ky" in our search box and picking the suggestion gives "kyKyiv". It's an `<Autocomplete freeSolo>` where I set `inputValue` to the suggested completion on every keystroke.
