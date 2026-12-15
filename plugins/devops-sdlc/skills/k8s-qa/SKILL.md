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
- The `quality` keys `max_qa_minutes` and `conditional_gates`: the minutes limit and the conditional rows that a run may require.
- The `make` keys `host_static`, `addon_proof`, `datatier_proof` and `pipeline_proof`: the targets of the conditional proofs G7-host, R5 and R5-cluster, R6 and R7; DE reads the drill records through `drill_evidence.py`.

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
A capture above 4,000,000 bytes is replaced whole by a note, so its last line is lost and the last-line check of R2, RS and R3 fails closed; keep the make output short.
Good traffic completes, bad traffic aborts and rolls back, and missing data is inconclusive, never success. Any other case set makes R2 `failed`. `rollout_dryrun`, `shadow_e2e` and `stack_test` pass only when the last line is a JSON object with `status` `ok`.

RS is `not run (not applicable)` only when no changed path is under `scale.service_roots`. With a service touched and no `shadow_e2e` target it is `not run (capability absent)` and the run is `ESCALATED`. RS is never waived.

## No container engine

A host that cannot run k3d records every runtime row `not run (no container engine)` and the run is `ESCALATED`. Never record `passed` for a gate that did not run, and never fall back to a remote cluster, a mock or the main cluster.

## Cleanup

R4 runs on every path: after a pass, a failed gate, a crashed gate, `SIGTERM` or `SIGINT`. It sweeps by label, so a rerun with the same run id removes what the first run left, and each call keeps its own log under `target/do-sdlc/logs`. A run that cannot prove the listing empty is `failed`.

## Verdict

`qa_gates.py report --selection FILE` folds the ledgers into one verdict, where FILE is the `component_catalog.py select` output that the run used.

Always pass it. A conditional gate that the selection requires and no ledger holds is recorded `not run (upstream gate failed)`, so a missing `conditional.json` ends the run `ESCALATED` and never `PASS`. Without `--selection` the report cannot know what is owed.

| Verdict | When |
| --- | --- |
| `PASS` | Every gate is `passed`, except RS `not applicable`, R3 under a valid bootstrap waiver, a conditional row that a proof reports `not run (not applicable)` and G7-host `not run (no hosting layer)`. |
| `ESCALATED` | A gate is `not run` for any other reason. |
| `FAILED` | A gate is `failed`. |

R3 is waived only while the profile `bootstrap` entry allows it and the platform contract says the stack is not yet available; the row then reads `not run (not applicable: bootstrap, stack not yet available)` and R1, R2, RS and R4 still run. A `FAILED` report prints a fix-story block with one Given, When, Then line per open gate; only `--append` writes it, once.

## Conditional proof rows

`qa_gates.py conditional --selection FILE` runs the rows that a selected component lists, in the order `G7-host`, R5, R5-cluster, R6, R7, DE, one after the other so that one cluster exists at a time. The sum of their seconds is held to the QA minutes limit of the profile; a row reached above it is `not run (timeout)` and is not started.

- R5: `addon_proof.py` installs each changed add-on pin in k3d, then upgrades from the previous pin; the pin list comes from the diff of the versions file.
- R5-cluster: the multi-server steps, a snapshot restore and a one-minor upgrade, in a cluster of their own.
- R6: `datatier_proof.py` proves the data tier against a local S3 store: a restore, a synchronous standby, minimum in-sync replicas above one and a Valkey with a replica.
- R7: `pipeline_proof.py` fires a test alert end to end and runs the pipeline unit test, inside a budget of 12 minutes.
- DE: `drill_evidence.py check` reads the drill records for the hosted target. A missing or stale record is `not run (drill evidence missing)`; the worker never restores on a hosted target.
- R5, R5-cluster, R6, R7 and DE may read `not run (not applicable)` when a proof reports that it does not apply, and G7-host reads `not run (no hosting layer)` outside the host globs; neither ends the run `ESCALATED`. Every other `not run` ends the run `ESCALATED`, and a `failed` row ends it `FAILED`.

## MCP rules

The guarded MCP servers (Argo CD, Kubernetes, Cloudflare) are read-only helpers; no gate depends on an MCP result and every step keeps its make or helper path.

- Read tools against `local` and the shared targets (`rehearsal`, `main`, `cloudflare-account`) as the contract lists per tool; the Kubernetes read tools never read the kind `Secret` and the Cloudflare tools send GET only.
- Write tools against `local` only, with the isolated k3d kubeconfig. A write against `rehearsal`, `main`, or a test or prod namespace is refused.
- The target comes from the instance name `<id>-<target>`, never from an argument. An unknown tool, an undeclared instance or a call with no derivable target is denied.
- Every decided call is appended to `target/do-sdlc/mcp-calls.jsonl` first, as a hash and a size of the arguments, never a value or a result; an unwritable log denies the call.
- A refusal is recorded with its reason and the step continues by its allowlisted command path. Never retry a refused call through another instance, never read a credential file and never work around the guard.
