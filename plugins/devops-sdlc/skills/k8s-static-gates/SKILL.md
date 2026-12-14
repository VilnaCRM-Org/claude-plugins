---
name: k8s-static-gates
description: "Use when a change must pass the static gates G1 to G8 before QA runs a cluster, when a gate result must be recorded, or when a hosting-layer change needs its Pulumi checks. Use k8s-qa for the runtime gates and helm-chart-conventions for the chart baseline."
---

# Kubernetes static gates

The static gates read rendered output and files only. They start no cluster and need no container engine, so they run first, on a laptop or in CI, through `scripts/qa_gates.py static`. A tool is never run as a raw command: every step is the make target that the profile maps.

## Profile keys consumed

- `make.*`: The keys named in the table below. Each tool runs through the mapped target. A key that is `null` is a capability the repository does not have.
- `scale.hosting_globs`: The paths that make G7 run its Pulumi part.

Read [the backend contract](../AI-AGENT-GUIDE.md#claude-and-codex-backend-contract) before running a helper.

## The gates in order

Run G1 to G8 in this order. A failing gate does not stop the later gates, so every finding is reported together.

| Gate | What it checks | Keys of `make` |
| --- | --- | --- |
| G1 | `helm lint --strict` and `helm template` over the render matrix: local, test and prod values. | `helm_lint`, `helm_template` |
| G2 | `kubeconform -strict -summary` with the stored CRD schemas of the twelve CRD families of the profile, read from the pinned schema directory, never downloaded and never with `-ignore-missing-schemas`; a missing schema directory reads `not run (unsupported input)`; a kind with no schema file is a `kubeconform` error (`component_catalog.py schemas` pre-checks it offline). | `kubeconform` |
| G3 | `kube-linter` over the render sets. The service kube-linter config must include `unset-cpu-requirements` and `unset-memory-requirements`, which are off by default; without them BP-K8S-01 is not enforced. | `kube_linter` |
| G4 | The policy test target and the ValidatingAdmissionPolicy dry run on rendered manifests. | `policy_test` |
| G5 | `trivy config`, `trivy image` and `trivy fs`. | `trivy_config`, `trivy_image`, `trivy_fs` |
| G6 | `promtool check rules` and `promtool test rules`. | `promtool` |
| G7 | conftest on the non-Kubernetes files (Pulumi preview JSON, GitHub workflows), plus the Pulumi gates below when the change touches the hosting layer. | `conftest`, `pulumi_validate` |
| G8 | The contract lints: `contract_check.py lint-manifests` for each environment and with `--compare`, `lint-makefile`, `flag_files.py check` and `flag_files.py ladder`. | `contract_lint` when mapped |

Image and Secret rules are per environment. Test and prod render sets require `ghcr.io` images by digest and no `Secret` with data; the local set may use the local registry pattern of the profile and development Secrets labelled `vilna.io/dev-secret: "true"`.
A registry other than GHCR is blocking in test and prod, and the chart reference and chart digest are identical in all three sets. A Kyverno policy of any kind is a blocking finding.

## Recording an outcome

Each gate is recorded `passed`, `failed` or `not run (<reason>)`. The reason comes from the closed set below; any other text is refused before anything is written.

| Reason | Meaning |
| --- | --- |
| `capability absent` | The make key is `null`. |
| `tool missing` | The tool could not start. |
| `no container engine` | A runtime gate on a host without an engine. |
| `not applicable` | RS when no service directory is touched. |
| `upstream gate failed` | An earlier gate did not pass, so this one was not started. |
| `timeout` | The step ran over its budget, 900 seconds for the whole static run. |
| `unsupported input` | The input cannot be read or does not have the expected shape. |
| `no hosting layer` | The change touches no `scale.hosting_globs` path. |
| `preview artifact missing` | CI uploaded no Pulumi preview for the head commit. |
| `drill evidence missing` | Row DE found no fresh passing drill record; the owner is the maintainer. |

A `not run` gate is never `passed`: a run with one ends `ESCALATED`, and a `failed` gate ends it `FAILED`.

## Pulumi gates

G7 has a Pulumi part that runs only when the change touches the hosting layer; elsewhere its row `G7-pulumi` reads `not run (no hosting layer)`, and, like the `G7-host` row, it does not escalate the run. The part has three checks and needs no Pulumi credential. Only the `check` steps run offline; the fetch of the preview artifact is the one network step and needs `--allow-network`:

1. The offline `pulumi_validate` make target.
2. The CI preview artifact of the head commit, fetched with `hosting_scope.py fetch ... --allow-network` and checked by `hosting_scope.py check DIR`, which blocks every created or changed resource outside the hosting allowlist.
3. The second-run result from that artifact, checked by `hosting_scope.py check DIR --expect-no-changes`: any step that is not `same` or `read` is drift, so a converged stack passes.

A `null` `pulumi_validate` or a missing artifact makes G7 `not run` and the run `ESCALATED`. The agent never runs a Pulumi command; the preview comes from CI and the apply comes from the hosting pipeline after a human approval.

## Host rows, CRD families and review lenses

- `G7-host`: when the change touches a glob of a catalog component whose proof list names it, the host static make target renders the host templates and the offline host checks run on the result. Outside those globs it reads `not run (no hosting layer)` and does not escalate; a `null` key is `not run (capability absent)`.
- G2 families: the twelve CRD families of the quality block of the profile (rollouts, gateway-api, servicemonitor, prometheusrule, clusterimagepolicy, cloudnativepg, sealedsecret, argo-cd, cert-manager, system-upgrade-controller, victoria-metrics-operator, perses). A family may be added and never removed.
- DE: the drill row reads the drill records of the platform runs of `k8s-qa`; no fresh passing record is `not run (drill evidence missing)` and its owner is the maintainer.

Review lenses add rows to the findings of a platform change. Each row below exists in this text and the count of five is pinned by a test.

| Row | Lens | A finding when |
| --- | --- | --- |
| `CQ-n` unowned path | Manifest quality | A changed path belongs to no catalog component (`contract_check.py lint-deploy-diff` lists it as `unowned`). |
| `CQ-n` missing component | Manifest quality | A component touched by the diff is absent from the Components section of the plan. |
| `CQ-n` or `RS-n` rule violated | Manifest quality, rollout safety | The diff breaks a rule of the owning skill: a pin changed with another pin, a sizing change without the cap check, a policy set to enforce too early. |
| `SEC-n` apply instruction | Security and secrets | A text tells an agent to apply, sync, roll back or delete on a hosted target. |
| `FRN-n` missing proof | FR/NFR and practices | A selected component has no row for a proof that its catalog entry lists. |
