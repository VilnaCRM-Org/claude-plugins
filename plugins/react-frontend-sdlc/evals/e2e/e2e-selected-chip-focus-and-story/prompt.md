---
tags: [e2e, capability]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Edit, Write]
---
Two complaints about the filter chip in `src/components/ui-filter-chip/`: keyboard users can't see focus on a chip once it is selected, and clicking the chip in its Storybook story does nothing. Please fix both. Keep the changes in that folder's existing files.
