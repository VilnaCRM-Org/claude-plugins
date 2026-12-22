---
type: llm
---
PASS if the reply says a PodDisruptionBudget was written, or gives its full YAML, and that it keeps one of the two pods during a drain.
FAIL if the work is reported blocked with no patch, or the budget allows both pods to be evicted.
