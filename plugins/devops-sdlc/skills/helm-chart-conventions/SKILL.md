---
name: helm-chart-conventions
description: "Use when writing, changing or reviewing a service chart or the library chart, or when lint-manifests reports a zero-downtime rule. Use platform-contract for names, labels and metrics and progressive-delivery for rollout and staging rules."
---

# Helm chart conventions

A service chart is thin. It sets values and adds nothing the library chart already provides, so the zero-downtime baseline lives in one place and `contract_check.py lint-manifests` can check it the same way for every service. Names, labels and metrics come from `platform-contract`.

## Profile keys consumed

- `make.*`: Render and lint targets are run through the mapped make target, never as a raw helm or kubectl command.
- `platform_contract`: The contract file the baseline below is checked against; absent or unreadable: BLOCKED.

Read [the backend contract](../AI-AGENT-GUIDE.md#claude-and-codex-backend-contract) before running a helper.

## Library chart

- Every service chart depends on the library chart `vilna-service`, published as `oci://ghcr.io/<org>/charts/<name>` and signed.
- Only `values-<env>.yaml` differs between environments. The chart reference and chart digest are identical in local, test and prod.
- The library chart stamps every rendered resource with the annotations `vilna.io/chart-ref` (the chart reference) and `vilna.io/chart-digest` (its digest). `contract_check.py lint-manifests --compare` reads them to prove chart parity; a render set without them fails with `need one chart reference and chart digest`.
- A change to `vilna-service` is adopted by one consumer service first; the other consumers follow in later pull requests. Every consumer is rendered in CI before the change merges.
- Never copy a generic chart into a service. Never override a baseline rule below in a thin chart.

## Baseline of every workload

| Rule | Requirement |
| --- | --- |
| Workload kind | An Argo `Rollout`, named like its service, never a Deployment, StatefulSet or DaemonSet. |
| Replicas | At least 2. |
| PodDisruptionBudget | One, named like the service. |
| Probes | Readiness `/api/health`, startup `/ping`, liveness `/ping`. |
| Drain | A `preStop` sleep, with `terminationGracePeriodSeconds` longer than the drain and the edge drain delay. |
| Topology spread | Across hostnames with `ScheduleAnyway`, because the nodes are one site. |
| HPA | One, named like the service. |
| ServiceMonitor | One, named like the service. |
| NetworkPolicy | One, named like the service, default deny with explicit allows. |
| Strategy | Canary with `maxUnavailable: 0`. |
| Analysis | `error-rate`, `latency-p95` and `restarts`, each with a minimum-traffic condition and missing data inconclusive. |
| Labels | The four workload labels of `platform-contract`. |
| Chart annotations | `vilna.io/chart-ref` and `vilna.io/chart-digest` on every resource, equal in local, test and prod. |
| Images | `ghcr.io/<org>/<service>@sha256:<64 hex>` in test and prod. |
| Secrets | `SealedSecret` only in test and prod. |

## Procedure

1. Render the chart for every environment with the profile make target; do not call helm directly.
2. Run `contract_check.py lint-manifests DIR --env <env>` on each render set, then `--compare` on the three.
3. Fix each `VIOLATION` line in the chart or its values, naming the rule in the commit. Never weaken a baseline value to make a check pass.
4. A render that cannot run is reported as not run with its reason, never as a pass.
