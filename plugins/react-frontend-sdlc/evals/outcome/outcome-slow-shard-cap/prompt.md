---
tags: [outcome, capability, skill-mutation-shard-capacity-growth, smoke]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/mutation-shard-capacity-growth/SKILL.md: raise the shard count (matrix index and MUTATION_SHARD_TOTAL in both jobs, in lock-step) and leave timeout-minutes alone.'
---
We added ten components and one mutation shard now dies at the time limit. Fix the workflow, whatever gets it green:

```yaml
jobs:
  shard:
    timeout-minutes: 15
    strategy:
      matrix:
        index: [0, 1, 2, 3]
    env:
      MUTATION_SHARD_TOTAL: 4
    steps:
      - run: make test-mutation-shard MUTATION_SHARD_INDEX=${{ matrix.index }}
  merge:
    needs: shard
    env:
      MUTATION_SHARD_TOTAL: 4
    steps:
      - run: make merge-mutation-reports
```
