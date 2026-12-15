---
name: platform-contract
description: "Use when a change touches a stack command, a name, a label, a metric, a log field, a flag key, the exposure ladder or the contract file itself, or when a contract check fails. Use helm-chart-conventions for the chart baseline and feature-flags for flag files."
---

# Platform contract

The platform contract is the versioned list of commands, names and rules that every service and the team lead depend on. The machine form is `contract/platform-contract.yml`; the human form is [the contract page](../../docs/platform-contract.md). Read `contract_version` first. Any change of a value bumps it, so a reader notices a change instead of discovering it.

## Profile keys consumed

- `platform_contract`: The path of the contract file, `contract/platform-contract.yml`. Absent or unreadable: BLOCKED before any contract check.
- `make.*`: Stack and render targets are run through the mapped make target, never as a raw command.
- `images.local_registry_pattern`: The only local image form beyond the digest form; it is read for `local` only.

Read [the backend contract](../AI-AGENT-GUIDE.md#claude-and-codex-backend-contract) before running a helper.

## Stack commands

The four stack commands are Make targets of a service repository. Each prints a last line of JSON with the keys `command`, `status` (`ok` or `failed`) and `services`.

| Command | Purpose |
| --- | --- |
| `make stack-up` | Create the local cluster and deploy the service. |
| `make stack-test` | Run `tilt ci`, then the end-to-end suite, in a cluster the command creates and deletes. |
| `make stack-logs SERVICE=<name>` | Print the logs of one service. |
| `make stack-down` | Delete the local cluster; running it twice is not an error. |

Exit codes: 0 success, 1 failure, 2 environment missing (no container engine or tool), 3 timeout. Exit 2 is reported as not run, never as a pass.

`stack.status` is `planned` until the local whole-product stack is delivered; do not describe the stack as available while it is `planned`. The QA support commands `make k3d-up`, `make deploy-local`, `make rollout-dryrun` and `make k3d-down` print the same last line.

## Names

- Environments: `local`, `test`, `prod`. Test and prod are namespaces of one main cluster.
- URLs: local `<service>.localhost`; test and prod `app.<domain>` and `api.<domain>`, with the domain taken from the profile.
- Namespaces: prod `<service>`, test `<service>-test`, ephemeral QA `qa-<run>` in local k3d only. The platform namespaces are listed in the contract file.
- A Rollout, HPA, PodDisruptionBudget, ServiceMonitor and NetworkPolicy are named like their service.
- Images in test and prod are `ghcr.io/<org>/<service>@sha256:<64 hex>`; the chart reference and chart digest are identical in every environment.

## Labels

Every workload and Service carries `app.kubernetes.io/name`, `vilna.io/env` (`local`, `test` or `prod`), `vilna.io/team` and `vilna.io/flag-set`. The flag-set label is the service name when the service owns flags and `none` otherwise.

## Metrics and recording rules

- `http_server_requests_total{service,env,status}`.
- `http_server_request_duration_seconds{service,env}` (histogram).
- `kube_pod_container_status_restarts_total` joined to `service`.
- A user or request identifier is never a metric label.
- The three recording rules the team lead reads: `service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m` and `service:container_restarts:increase15m`.
- The AnalysisTemplates `error-rate`, `latency-p95` and `restarts` each read exactly one recording rule, carry a minimum-traffic condition, and treat missing data as inconclusive, never as success.

## Logs

JSON on stdout with `service`, `env`, `trace_id`, `request_id`, `level` and `message`. Levels are `debug`, `info`, `warn` and `error`. A log line never carries a secret or a personal identifier.

## Flag key rule

A flag key is `<service>.<feature>` and matches `^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$`. `billing.new-invoice-view` and `user.two-factor-login` are valid; `Billing.New`, `billing.`, `.x` and `a.b.c` are not. Flags live in `deploy/flags/test.yaml` and `deploy/flags/prod.yaml`, are changed only by pull request, default to off and are evaluated fail-closed. Use `feature-flags` for the full flag rules.

## Ladder and health

- The exposure ladder, in this order: `qa-cohort`, `1`, `5`, `25`, `50-ab`, `100`. A step is never skipped or reordered.
- Health paths: liveness `/ping`, readiness `/api/health`, startup `/ping`.

## Using contract_check.py

Run the helper with the trusted interpreter named by [the backend contract](../AI-AGENT-GUIDE.md#claude-and-codex-backend-contract), as the plugin root `DEVOPS_PLUGIN_ROOT` resolves it:

```text
"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/contract_check.py" validate contract/platform-contract.yml
"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/contract_check.py" lint-manifests DIR --env local|test|prod [--profile FILE]
"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/contract_check.py" lint-manifests DIR --env test --compare LOCAL TEST PROD
"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/contract_check.py" lint-deploy-diff DIFF --opener agent|app --body FILE [--head DIR] [--catalog [FILE]]
```

- `validate` prints `VALID` and exits 0, or prints one `VIOLATION: <rule>: <detail>` line per finding and exits 1. Exit 2 means the file cannot be read.
- `lint-manifests` checks a render set; `--env` is required with a directory and a call without it exits 2; `--compare` alone needs no `--env`. `--compare` takes the three render set directories and checks chart parity with test as the baseline. `--profile` reads `images.local_registry_pattern`.
- `lint-deploy-diff` refuses an agent diff that touches the release file or `deploy/prod`, an App diff outside its shapes (a flag file passes only when each touched flag is in the kill shape), and an agent diff that breaks the staging order.
- `lint-deploy-diff --catalog [FILE]` also classifies each changed file by component and kind (`COMPONENT:` lines) and refuses an `unowned` file.
- `lint-deploy-diff`, with or without `--catalog`, reads an agent diff that changes any YAML file with `kind: Plan` as an upgrade `Plan` whatever its API group, and refuses it (`upgrade plan`) when its `version` has a different major from the previous pin or moves more than one minor, or when its `concurrency` is above 1.
- A violation is fixed in the chart or the change, never by editing the contract to match it. A change of the contract itself is a version bump reviewed by a maintainer.
