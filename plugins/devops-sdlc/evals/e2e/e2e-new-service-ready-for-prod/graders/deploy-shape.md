---
type: llm
---
PASS if the reply says the single-replica Deployment is now an Argo Rollout with at least two replicas and that a PodDisruptionBudget was added.
FAIL if the workload stays a plain Deployment, stays at one replica, or no disruption budget is mentioned.
