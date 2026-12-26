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
- Do not swap a working template for a library chart that you cannot resolve and render here: keep the workload, bring it to the baseline below (a `Rollout`, two replicas, a disruption budget) and name the move to `vilna-service` as a remaining step.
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

## Applicability and apply owner

A component section below applies only when the catalog `state` of the component is `defined` (an `after-spike` component only once `select` no longer reports it `blocked_by_spike`) and the profile `components.phase` includes a phase of the component (`contract/component-catalog.yml`). A component outside the declared phases is reported `not applicable (phase)`, never as a pass.

Apply owner: the agent applies nothing outside a local k3d cluster. For C-18 the agent renders and tests in the local cluster through the mapped make targets and opens a pull request. For C-35 CI applies the image build and the chart-profile render; Argo CD applies the cluster change after a human
merge. The agent never seals a secret, never merges and never dispatches a workflow. An issue that asks for any of these ends in a pull request plus the human step of the component table.

## Values contract and Job templates

The library chart exposes one values contract and nothing else. A consumer chart sets values in `values-<env>.yaml`; it adds no template that the library chart already provides.

| Part of the contract | Rule |
| --- | --- |
| Workload | Image by digest, a replica count per environment, requests and limits, the probe paths of the baseline above, the `preStop` sleep and the grace period. |
| Policy objects | PodDisruptionBudget, HPA bounds, ServiceMonitor and NetworkPolicy allows. A value may tighten a baseline rule and never loosen it. |
| Jobs | One block for each Job template, off by default: the PreSync migration, `kafka-provision` and `route-register`. |
| Schema | `charts/vilna-service/values.schema.json` rejects an unknown key, so a misspelled value fails `helm lint` and is not ignored. |

The three Job templates share rules: a Job is idempotent, runs as an Argo CD hook (PreSync for the migration), has a `backoffLimit` and an `activeDeadlineSeconds`, runs as a non-root user with a read-only root filesystem, and takes its credentials only from a SealedSecret reference. A Job that
changes a schema follows `zero-downtime-database` (expand, then contract in a later release). Never put a Job in a consumer chart when the library chart has the template.

A failure mode checklist applies to every render, written for the mistakes that a model makes: a removed API version, a missing `securityContext`, a wildcard in a role, a `latest` or tag-only image, a Deployment where a Rollout is required, a Secret with data, and a Job with no deadline. Each item
is a rule of the gate that already checks it (G1 render and lint, G2 schema, G8 contract lint); the checklist adds no new gate.

## Adapted source record

Source X-18, platform-skills, the `helmchart` reference. Rubric result: licence Apache-2.0 with NOTICE (on the allow-list); provenance an individual publisher; maintenance active; execution tier T2, with bundled scripts that this skill never uses;
safety overlap with the write-path guard is high; fit high; quality medium. Verdict ADAPT. Source X-17, kubernetes-skill, the failure-mode checklist. Rubric result: licence MIT (on the allow-list); provenance an individual publisher;
maintenance active (last activity 2026-09-13, inside 90 days of the review); execution tier T0, pure Markdown; safety overlap none; fit high; quality medium. Verdict ADOPT as a companion, and ADAPT the checklist.
No text of either source is copied, and no header comment names a block: the failure mode checklist above is own text, tied to the G1, G2 and G8 rules of this plugin. The notice text is added by Story 8.50.

## Components

### C-18 Library chart vilna-service and its Job templates

N1 (Y): files `charts/vilna-service/**` and the `values-<env>.yaml` of each consumer chart; rule: the library chart is the only place that renders the baseline workload, a consumer adds values only, and a chart change is built in the order library chart, one consumer, the other consumers; evidence: the G1 render set of local, test and prod and the G2 schema result.
N2 (Y): files `charts/vilna-service/values.yaml` and `charts/vilna-service/values.schema.json`; rule: every setting is a value of the contract above, the schema rejects an unknown key and a value that weakens a baseline rule is refused by `lint-manifests`; evidence: the G1 lint output and the G8 contract lint result.
N3 (Y): files the `resources` and replica values in `charts/vilna-service/values.yaml` and the consumer `values-<env>.yaml`; rule: replicas are at least 2 in test and in production, the baseline of the table above, and the sum of the requests of every consumer is checked against three nodes with one node down (memory requests at most 60
percent, CPU at most 70 percent) and against the cost cap read from the profile `cost.cap_usd_incl_vat` before a pull request is opened; evidence: the cost check record.
N4 (Y): files `charts/vilna-service/tests/**`; rule: only read verbs, `kubectl get` and `kubectl describe` of the Rollout, PodDisruptionBudget, HPA and Job objects, `kubectl logs` of a Job pod and the ci artifact of the render set, all inside the local k3d cluster that the agent may write to through
the mapped make targets; evidence: the G1 gate log and the R1 record; a cluster that cannot start is reported as not run, never as passed.
N5 (Y): files `charts/vilna-service/Chart.yaml` and the `Chart.lock` of each consumer; rule: the change upgrades from the previous pin of the chart that the consumers hold, goes to one consumer first, every other consumer is rendered in CI before the change merges and follows in a later pull
request, and the pin is read from the `Chart.lock` of each consumer, never written in this skill; rollback is a revert pull request; evidence: the G8 compare result and the render of each consumer.
N6 (-): no state that is not rebuilt from git or from another component's backup
N7 (Y): files `platform/observability/rules/` and the ServiceMonitor that the chart renders; rule: the chart exposes the standard series `http_server_requests_total` and `http_server_request_duration_seconds` of `platform-contract`, labels carry no user or request identifier, and a rule file has a `promtool` test case; evidence: the G6 gate result.
N8 (Y): files `charts/vilna-service/templates/**`; rule: only a SealedSecret reference reaches a Job or a workload, never a Secret with data, each token has the narrowest scope, a default-deny NetworkPolicy allows named peers only, and images and the chart itself are referenced by digest from GHCR and signed; evidence: the G5 and G8 gate results.
N9 (Y): runbook for `charts/vilna-service/**`, in order: render and lint in the local cluster (agent), open the pull request (agent), review and merge it (human), adopt in the second consumer (agent, later pull request), publish and sign the chart (ci). Human steps:

| Step | Owner role | Evidence |
| --- | --- | --- |
| Review and merge the library chart pull request | maintainer | the approved pull request and the green G1, G2 and G8 results |
| Approve adoption by the next consumer | maintainer | a review comment that names the consumer |
| Produce the SealedSecret a Job needs | key custodian | the SealedSecret object in the pull request, named in its description |

Next agent action: after the review the agent records the evidence in the state comment and opens the pull request for the next consumer; after the SealedSecret is in the branch the agent runs G5 and G8 on its form only. An issue that asks the agent to merge or seal ends in the pull request plus these rows.
N10 (Y): files `charts/vilna-service/tests/**` and `tests/fixtures/charts/**`; rule: G1 and G2 pass on the render matrix of local, test and prod for the library chart and for at least one consumer, with a negative fixture for each baseline rule; evidence: the G1 and G2 gate artifacts run through the make targets.
Apply owner: none
Proof: G1, G2

### C-35 static-web-server for the website and crm

N1 (H): files `platform/addons/static-web-server/**` and `charts/vilna-service/profiles/static-site/**`; the static-site profile of the library chart is built and rendered by CI, and Argo CD applies the cluster change after a maintainer merges it; rule: the website comes first (milestone M-WEB, phase P2) and the crm follows in phase P4; evidence: the G2 schema result and the CI render artifact.
N2 (Y): files `charts/vilna-service/profiles/static-site/values.yaml`; rule: the image holds static-web-server with an init container that renders `index.html` and `serve.json` from the runtime config, the page is served from the edge with no runtime dependency on a server, cache rules live at
Cloudflare (see `cloudflare-edge`) and a runtime setting is a value, never a rebuild; evidence: the G1 render of the profile and the G2 result.
N3 (-): fixed defaults of the shared chart profile, summed by the capacity check (FR-46)
N4 (H): files `platform/addons/static-web-server/**`; CI reads the health: the ci artifact of the render, `kubectl get` and `kubectl describe` of the Rollout through the read-only context, and the edge probe record of the website; rule: only read sources, and an unreachable cluster is `not run (capability absent)`; evidence: the R1 record and the G2 result.
N5 (Y): files `platform/addons/static-web-server/**` and `charts/vilna-service/profiles/static-site/**`; rule: the change upgrades from the previous pin in those files, the digest is read from them and never written here, one change per pull request and the rehearsal cluster before the main cluster; rollback is a revert pull request; evidence: the R1 record on the rehearsal cluster.
N6 (-): no state that is not rebuilt from git or from another component's backup
N7 (Y): files `platform/observability/rules/` for the shared rules and `platform/observability/dashboards/` for the site panels; rule: the signals are `http_server_requests_total` and `http_server_request_duration_seconds` of `platform-contract`, with an alert on an error ratio above the shared threshold and a `promtool` test case; evidence: the G6 gate result.
N8 (Y): files `charts/vilna-service/profiles/static-site/**`; rule: the site has no secret and no SealedSecret, its token scope is none, the pod runs non-root with a read-only root filesystem, the NetworkPolicy allows the gateway only, and the image is signed and referenced by digest from GHCR; evidence: the G5 and G8 gate results.
N9 (Y): runbook for `platform/addons/static-web-server/**`, in order: render the profile (ci), open the pull request (agent), review and merge it (human), apply the change (argo-cd), confirm the edge rule and the probe (human). Human steps:

| Step | Owner role | Evidence |
| --- | --- | --- |
| Review and merge the static-site pull request | maintainer | the approved pull request and the green G2 result |
| Confirm the Cloudflare cache rule and the hostname record | platform owner | the edge probe record and the rule listing in the pull request description |
| Approve the crm hostname for phase P4 | platform owner | a review comment with the hostname and the phase |

Next agent action: the agent adds the evidence to the state comment and, for the crm, opens the P4 pull request only after the approval row is satisfied. An issue that asks the agent to merge, dispatch or change the edge ends in the pull request plus these rows.
N10 (Y): files `tests/fixtures/charts/static-site/**`; rule: G2 passes on the render of the profile for the website and for the crm values, and R1 passes on the unsigned image refusal in the local cluster; evidence: the G2 gate artifact and the R1 record.
Apply owner: N1=ci, N4=ci
Proof: G2, R1
