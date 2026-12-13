---
name: k8s-qa
description: "Use when QA must prove a change in an ephemeral local cluster, when a runtime gate R1 to R4 or RS must be recorded, or when a QA verdict is needed. Use k8s-static-gates for G1 to G8 and local-stack for the stack targets."
---

# Kubernetes QA

QA is black-box: it runs the make targets of the repository against a throwaway cluster and records what they print. It reads no source to decide a result and writes no file outside `target/do-sdlc` except the fix-story block that `report --append` adds to the epics file.

Runtime QA starts only after every static gate passed (use `k8s-static-gates`); otherwise the caller records R1, R2, RS and R3 as `not run (upstream gate failed)` and does not start it.

## Profile keys consumed

- `make.*`: `k3d_up`, `deploy_local`, `rollout_dryrun`, `shadow_e2e`, `stack_test` and `k3d_down`, each run through the mapped target with the run variables `QA_RUN`, `QA_LABEL`, `QA_CLUSTER` and `QA_DOWN`.
- `scale.service_roots`: The paths that decide whether RS applies.
- `bootstrap`: The recorded waiver that can excuse R3.

Read [the backend contract](../AI-AGENT-GUIDE.md#claude-and-codex-backend-contract) before running a helper.

## The runtime gates

The order is R1, R2, RS, the boundary, R3, R4, run by `scripts/qa_gates.py runtime`.

| Gate | What it does | Budget |
| --- | --- | --- |
| R1 | Creates the ephemeral cluster `qa-<run>-a`, installs the platform add-on profile, deploys the changed charts with `values-local.yaml` and waits for readiness. | 20 minutes |
| R2 | The Rollout analysis dry-run against the local metrics store with synthetic traffic. | 15 minutes |
| RS | The shadow e2e of the changed service against a canary pod set that takes no user traffic, in the same cluster, before it is deleted. | 15 minutes |
| R3 | `make stack-test` against the full local stack in its own cluster `qa-<run>-stack`, created and deleted by the target. | 30 minutes |
| R4 | The cleanup sweep: every cluster, container, network and volume that carries the run label is deleted and a listing must be empty. | 5 minutes |

The boundary is `k3d_down` with `QA_DOWN=cluster`: it deletes the cluster of R1 to RS before R3 starts, so only one run cluster exists at a time. It runs also when RS is `not applicable` and when an earlier gate failed. When it fails, R3 is `not run (upstream gate failed)`.

## Dry-run cases

R2 runs three cases and the target must print them as the last line of JSON: `good` is `Successful`, `bad` is `Failed` and `nodata` is `Inconclusive`.
Good traffic completes, bad traffic aborts and rolls back, and missing data is inconclusive, never success. Any other case set makes R2 `failed`. `rollout_dryrun`, `shadow_e2e` and `stack_test` pass only when the last line is a JSON object with `status` `ok`.

RS is `not run (not applicable)` only when no changed path is under `scale.service_roots`. With a service touched and no `shadow_e2e` target it is `not run (capability absent)` and the run is `ESCALATED`. RS is never waived.

## No container engine

A host that cannot run k3d records every runtime row `not run (no container engine)` and the run is `ESCALATED`. Never record `passed` for a gate that did not run, and never fall back to a remote cluster, a mock or the main cluster.

## Cleanup

R4 runs on every path: after a pass, a failed gate, a crashed gate, `SIGTERM` or `SIGINT`. It sweeps by label, so a rerun with the same run id removes what the first run left, and each call keeps its own log under `target/do-sdlc/logs`. A run that cannot prove the listing empty is `failed`.

## Verdict

`qa_gates.py report` folds the ledgers into one verdict.

| Verdict | When |
| --- | --- |
| `PASS` | Every gate is `passed`, except RS `not applicable` and R3 under a valid bootstrap waiver. |
| `ESCALATED` | A gate is `not run` for any other reason. |
| `FAILED` | A gate is `failed`. |

R3 is waived only while the profile `bootstrap` entry allows it and the platform contract says the stack is not yet available; the row then reads `not run (not applicable: bootstrap, stack not yet available)` and R1, R2, RS and R4 still run. A `FAILED` report prints a fix-story block with one Given, When, Then line per open gate; only `--append` writes it, once.
