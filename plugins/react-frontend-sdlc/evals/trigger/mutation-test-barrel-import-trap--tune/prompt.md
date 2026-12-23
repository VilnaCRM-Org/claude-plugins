---
tags: [trigger, capability, skill-mutation-test-barrel-import-trap]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Why does the `UiDataGrid` spec run for practically every mutant, even ones in the footer and the avatar? The grid itself does `import { UiTypography } from '@/components';`.
