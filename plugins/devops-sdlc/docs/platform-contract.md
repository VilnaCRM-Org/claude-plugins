# Platform contract

The platform contract is the versioned, machine-readable list of the commands, names and rules that every service and the team lead depend on. The file is `contract/platform-contract.yml`. This page is its human form. Read `contract_version` first: any change of a value bumps it, so a reader notices a change instead of discovering it. The current version is `1`.

```text
python3 -I scripts/contract_check.py validate contract/platform-contract.yml
```

`validate` prints `VALID` and exits 0, or prints one `VIOLATION: <rule>: <detail>` line for each finding and exits 1. A file that cannot be opened exits 2; a file outside the YAML subset of `scripts/miniyaml.py` is a finding named `unreadable`. The rules it names are listed in the last section.

## Stack commands

The four stack commands are Make targets of a service repository. Each wraps Tilt and k3d, works in host and container modes, and prints a last line of JSON with the keys `command`, `status` and `services`.

| Command | Purpose |
| --- | --- |
| `make stack-up` | Create the local cluster and deploy the service. |
| `make stack-test` | Run `tilt ci`, then the end-to-end suite, in a cluster the command creates and deletes itself. |
| `make stack-logs SERVICE=<name>` | Print the logs of one service. |
| `make stack-down` | Delete the local cluster; running it twice is not an error. |

| Exit code | Meaning |
| --- | --- |
| 0 | success |
| 1 | failure |
| 2 | environment missing (no container engine or tool) |
| 3 | timeout |

The last line has `"status": "ok"` or `"status": "failed"`. `stack.status` is `planned` until the local whole-product stack is delivered and `available` afterwards, which is a version bump. The QA support commands `make k3d-up`, `make deploy-local`, `make rollout-dryrun` and `make k3d-down` print the same last line.

### Run variables of the QA support targets

A runtime QA run (`qa_gates.py runtime`) calls the targets mapped by the profile keys `make.k3d_up`, `make.deploy_local`, `make.rollout_dryrun`, `make.shadow_e2e`, `make.stack_test` and `make.k3d_down` with these environment variables, and each target must honour them.

| Variable | Meaning |
| --- | --- |
| `QA_RUN` | The run id. |
| `QA_LABEL` | `vilna.io/qa-run=<run>`: the label that every cluster, container, network and volume of the run must carry. |
| `QA_CLUSTER` | The cluster of the call: `qa-<run>-a` for `k3d_up`, `deploy_local`, `rollout_dryrun`, `shadow_e2e` and the boundary `k3d_down`, and `qa-<run>-stack` for `stack_test`, which creates and deletes its own cluster. |
| `QA_DOWN` | Set on `k3d_down` only: `cluster` deletes `QA_CLUSTER`, `sweep` deletes everything that carries `QA_LABEL`. |

Only one run cluster exists at a time. When the boundary `k3d_down` fails, `stack_test` is not started and the row of R3 reads `not run (upstream gate failed)`; the final sweep removes what is left.

The targets `rollout_dryrun`, `shadow_e2e` and `stack_test` print a last line of JSON, `{"command": "<name>", "status": "ok"}` (`rollout_dryrun` adds `"cases": {"good": "Successful", "bad": "Failed", "nodata": "Inconclusive"}`).
A call that exits 0 whose last line is not valid JSON, has a `status` other than `ok`, or (for `rollout_dryrun`) other cases makes its gate `failed`. The recorded output is cut at 200000 bytes, so a target keeps its output short.

A run is not started after a failed static gate: the caller records R1, R2, RS and R3 as `not run (upstream gate failed)`. Each call writes a log `target/do-sdlc/logs/<run>-<gate>-<key>-<UTC stamp>.log`, so a rerun with the same run id keeps the earlier logs.

## Environments, URLs and namespaces

- Environments: `local`, `test`, `prod`. Test and prod are namespaces of one main cluster.
- URLs: local `<service>.localhost`; test and prod `app.<domain>` and `api.<domain>`, where the domain is a profile value per environment.
- Namespaces: prod `<service>`, test `<service>-test`, ephemeral QA `qa-<run>` in local k3d only. The platform namespaces are listed in the file, and `databases`, `kafka`, `valkey` and `flags` take the `-test` suffix for test.

## Labels, metrics, recording rules and logs

- Labels on every workload and Service: `app.kubernetes.io/name`, `vilna.io/env`, `vilna.io/team`, `vilna.io/flag-set`. The flag-set label is the service name when the service owns flags and `none` otherwise.
- Metrics: `http_server_requests_total{service,env,status}`, the histogram `http_server_request_duration_seconds{service,env}` and `kube_pod_container_status_restarts_total` joined to `service`. A user or request identifier is never a label.
- Recording rules, the three series the team lead reads: `service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m`, `service:container_restarts:increase15m`.
- Logs: JSON on stdout with `service`, `env`, `trace_id`, `request_id`, `level` and `message`.

## Rollout and analysis

A Rollout is named like its service, uses the canary strategy and sets `maxUnavailable: 0`. The HPA, PDB, ServiceMonitor and NetworkPolicy are named like the service too.

| AnalysisTemplate | Reads |
| --- | --- |
| `error-rate` | `service:http_error_ratio:rate5m` |
| `latency-p95` | `service:http_server_request_duration_seconds:p95_5m` |
| `restarts` | `service:container_restarts:increase15m` |

Each template reads exactly one recording rule and carries a minimum-traffic guard metric named `<template>-min-traffic`. Metric names are unique across the three templates, because Argo Rollouts merges the metrics of the templates of one analysis. Missing data is inconclusive, never a success.

## Images, release and secrets

- Images in test and prod are `ghcr.io/<org>/<service>@sha256:<64 hex>`. Local may use the same form or an image from the profile local registry pattern with a tag.
- The chart reference and the chart digest are identical in every environment; image digests are not compared across environments.
- `deploy/chart/release.yaml` is the only file git carries for a release and only the org GitHub App writes it.
- Test and prod hold `SealedSecret` only. Local may hold a `Secret` with data when it is labelled `vilna.io/dev-secret: "true"`.

### Checks of a render set and of a deploy diff

- `contract_check.py lint-manifests DIR --env local|test|prod [--profile FILE]` applies the image, Secret and policy rules above for the named environment; a call with DIR and without `--env` exits 2 (`--compare` alone needs no `--env`). Rule names: `image registry`, `image digest`, `secret`, `policy kind` (any Kyverno kind) and `release file` (a `release.yaml` inside a render set).
- `--compare LOCAL TEST PROD` takes the three render set directories and compares the annotations `vilna.io/chart-ref` and `vilna.io/chart-digest` of their resources, with the chart that most sets share as the baseline (test on a tie). The rule is `chart parity` and each finding names an environment that differs from it, so a test set that is the odd one out is named itself.
- `contract_check.py lint-deploy-diff DIFF --opener agent|app --body FILE [--head DIR]` refuses an agent diff that touches the release file or `deploy/prod` (`release file is App-owned`).
- The same command refuses an agent diff that changes more than one add-on pin in `platform/versions.yaml`, the same add-on in test and in prod, or the `vilna-service` chart reference in test and prod at once (`staging order`).
- For that check, a nested key counts as its top add-on; the wrapper keys `addons`, `add-ons`, `versions`, `platform` and `charts` are skipped, and a `test` or `prod` key anywhere on the path, including the changed key itself, is the scope.
- `lint-deploy-diff ... --catalog [FILE]` (the shipped catalog without a file) prints one `COMPONENT: <id> kinds=... files=...` line for each component of the component catalog that owns a changed
  file, and reports each file that no component owns and no non-component glob allows as `unowned` (the input of the `CQ-n` lens row); a docs-only diff prints no component and exits 0. An unreadable
  catalog exits 2.
- An agent diff that changes a system-upgrade-controller `Plan` (a YAML file with `kind: Plan`) is refused with `upgrade plan` when a `version` moves more than one minor from the previous pin, up or down or a `concurrency` is above 1; the finding names the field and both values. A `Plan` that moves one minor with concurrency 1 passes.
- The scope of a pin comes from the section text of its hunk header, or from `platform/versions.yaml` of `--head DIR`; a pin whose scope neither shows is refused with `cannot tell the scope`. A diff without `diff --git` headers, or with a header whose path is quoted or holds a space, is refused (`diff format`).
- An App diff that changes the release file and a flag file together is refused (`app shape`): they are two shapes, so they go in two pull requests.
- For an App diff the same command refuses (`app shape`) any file outside the release file, `deploy/prod` and `deploy/flags/<env>.yaml`. A change of a flag file passes only when every flag it touches is in the kill shape of `flag_files.py kill-shape`.
  An App diff that raises a rollout percentage is therefore refused. `--head DIR` names the head checkout and judges the whole flag. Without it only a hunk of one-line scalar flags is judged, and only the flags of its added lines; a flag that shows only as unchanged context is not judged.
  A hunk that shows an indented line, adds no line, or does not show the flag key, is refused with `cannot tell which flag changes; pass --head`. A flag that a hunk removes next to an added line is not judged without `--head`.
  A `platform/versions.yaml` that lists add-ons as sequence entries is refused even for a single-pin bump (`staging order`), because the add-on of the changed pin cannot be read; this is deliberate and fails closed.

## Flags, ladder and health

- A flag key is `<service>.<feature>` and matches `^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$`. `billing.new-invoice-view` is valid; `Billing.New`, `billing.`, `.x` and `a.b.c` are not.
- Flags are defined in `deploy/flags/test.yaml` and `deploy/flags/prod.yaml`, changed only by pull request, default off, and evaluated fail-closed.
- The exposure ladder, in this order: `qa-cohort`, `1`, `5`, `25`, `50-ab`, `100`.
- Ladder conventions that `flag_files.py ladder` reads from a flag file and the pull request body:
  - `ladderStep` names the rung, `kill` included.
  - A rule whose name starts with `qa-forced-` is a forced-variant QA rule: it is allowed in `test`, refused in `prod`, and not counted in the rung percentage.
  - The rung percentage is the largest share that the `defaultRule` and the targeting rules give the treatment. A targeting rule with a `query` and no `percentage` serves a named cohort (for example `beta eq true`) and is not counted; a rule with a `percentage`, or with no `query`, is counted.
  - A step after `qa-cohort` needs a `Soak note: <text>` line in the pull request body.
  - The `50-ab` rung needs an `experiment` block with `weights` of 50 and 50 and a `tracking_key` equal to the flag key.
  - A flag removed from the head file passes only when its base step is `100` or `kill`; a removal at any other step is refused.
- Health: liveness `/ping`, readiness `/api/health`, startup probe `/ping`.

## Rules named by validate

| Rule | Finding |
| --- | --- |
| `unknown key`, `missing key`, `type` | The shape of the file differs from the schema. |
| `contract version` | The version is not the one this script reads. |
| `stack command`, `exit code`, `last line`, `stack status` | A stack command, an exit code or a last-line key is missing or extra, or the status is not `planned` or `available`. |
| `environment`, `label`, `log field`, `health` | A closed list or a health path differs. |
| `metric`, `metric label` | A metric outside the standard set, or an identifier label. |
| `recording rule` | A rule outside the three names, a missing rule, or a source outside the standard metrics. |
| `analysis template` | A missing or extra template, a query outside its pinned rule, or a missing minimum-traffic condition. |
| `rollout name`, `rollout strategy`, `rollout surge`, `workload name` | The Rollout and workload naming rules differ. |
| `flag key`, `flag default`, `flag change`, `flag evaluation` | The key pattern or an example violates the rule, or a flag rule differs. |
| `ladder` | The ladder steps are missing, extra or out of order. |
| `release`, `images`, `secrets` | The release owner, the registry, the digest rule or the secret rule differs. |
| `unreadable` | The file is outside the supported YAML subset. |

The manifest, Makefile and deploy-diff checks that read this contract are added to `contract_check.py` by later stories.
