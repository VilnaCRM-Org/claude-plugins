---
date: 2026-11-29
revised: 2026-12-12 (aligned with the org platform plan; later facts come from the decisions of 2026-12-05, 2026-12-08, 2026-12-11 and 2026-12-12)
author: Mary (BMAD analyst agent), autonomous run for the product owner's surrogate
mode: autonomous (no interactive prompts; every open question is resolved as an Assumption line)
workflowType: research
inputDocuments:
  - plugins/devops-sdlc (v0.1.0, read at inventory level)
  - specs/autonomous/2026-09-05-devops-sdlc-plugin/
  - specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/ (format and sibling contract)
  - VilnaCRM infrastructure survey (2026-11-29)
  - Target-stack version research (2026-11-29)
---

# Research: Kubernetes-native rewrite of the `devops-sdlc` plugin

Path conventions: `repo/` = the marketplace root (`/home/user/claude-plugins`); `plugin/` = `plugins/devops-sdlc/`; `rs/` = `plugins/rust-backend-sdlc/`; `php/` = `plugins/php-backend-sdlc/`; `fe/` = `plugins/react-frontend-sdlc/`. Version evidence tags: V = tag read from a release API, D = vendor documentation, S = secondary snippet, `?` = unverified, pin at implementation time.

> Assumption: the product owner's requirements of 2026-11-29 and the org platform decisions of 2026-12-05 and 2026-12-12 (hosting, Cloudflare, Pulumi only, greenfield, GO Feature Flag, model routing) are binding and are not re-opened. Where two research reports disagreed (Pulumi, QA model, tracker content), the resolution is recorded in "Conflicts between sources" below.

## Summary

`devops-sdlc` 0.1.0 is a Terraform, Terraspace and Python/Pulumi plugin with eight `do-sdlc*` commands, seven agents, fourteen skills plus two guides, three stdlib Python scripts and about 10,900 lines of tests (9,484 counted in `tests/*.py`, 10,853 across `tests/`). It has no Kubernetes, Helm, Argo, flag-service, GHCR, cosign or BMAD-scale content. Its reporting vocabulary
(PASSED/FAILED/SKIPPED/BLOCKED), its JSON profile, its separate `attempts.json` counter authority, and its Opus `infrastructure-implementer` all differ from the php/rust/react siblings.

The product is moving to the Kubernetes-native platform of the org plan (bootstrap-infrastructure PR #311): three Contabo Cloud VPS 8 nodes running HA k3s with test and prod as per-service namespaces on one cluster, Cloudflare Free with Tunnel, Access and R2, Argo CD over signed OCI charts with a release file written only by the org GitHub App, Argo Rollouts canaries, GO
Feature Flag behind OpenFeature, an in-cluster VictoriaMetrics observability stack, GHCR images signed with cosign, and a k3d + Tilt local stack that uses the same Helm charts as test and prod. The accounts are greenfield (the AWS test and prod accounts were emptied on 2026-12-11) and the hard cost cap is 125 USD a month including 20% VAT. This rewrite is org phase P2 to P3
groundwork of a six-phase roadmap (P0 to P5); the rewritten plugin is the worker that later builds the platform phases and that the future `sdlc-team-lead` plugin dispatches.

Headline findings:

1. Roughly 60% of the plugin is reusable infrastructure (ledger, evidence, redaction, `agent_cli`, judges, the operational skills). The Terraform-only parts (engine allowlists, preview grants, `state-migration`, `terraform-terraspace`, the QA harness, `delivery-and-rollback`) are replaced or removed.
2. Six facts change the design and are decided below: the flag service has no built-in automatic rollback, so guardrails are vmalert queries and the kill is a pull request; ingress-nginx is retired; admission policy uses sigstore policy-controller and ValidatingAdmissionPolicy; hosting and the data stores are in-cluster, so no cloud database, load balancer or secret service is
   used; the flag service has no Rust or PHP OpenFeature provider (unverified?); the org App, not the agent, owns the release file and `deploy/prod`.
3. Every existing VilnaCRM infrastructure repo is Pulumi/Python, and the owner decided on Pulumi only. Terraform and Terraspace content has no subject left (see A1).
4. Four repos use SQS, which has no place on the new platform. Replacing it (Kafka as a plain StatefulSet) is an application-level change owned by service repos, not by the plugin; the plugin must be able to plan and review it.
5. `api-gateway-service` is still the template skeleton, so the first full-stack E2E depends on api-gateway-service#17.

## Current state

### Plugin inventory (v0.1.0)

- **Commands (8)**: Content: `do-sdlc`, `-setup`, `-issue`, `-plan`, `-implement`, `-review`, `-qa`, `-finish-pr`; Notes: statuses PASSED/FAILED/SKIPPED/BLOCKED, five attempts per stage, `run-summary.md` plus `attempts.json`
- **Agents (7)**: Content: `infrastructure-implementer` (opus), `ci-fixer`, `pr-comment-resolver`, `qa-infrastructure-tester` (sonnet), `fr-nfr-reviewer`, `security-reviewer`, `state-migration-reviewer` (opus); Notes: the implementer violates the model-routing rule
- **Skills (14 + 2 guides)**: Content: terraform-terraspace, python-pulumi, infrastructure-quality, security-iam, delivery-and-rollback, state-migration, observability, incident-response, backup-recovery, drift-management, cost-optimization, environment-lifecycle, evidence-and-coverage, bmad-autonomous-planning
- **Scripts (3)**: Content: `devops.py` (1530 lines), `agent_cli.py` (631), `automation_coverage.py` (472); Notes: stdlib Python
- **Tests**: Content: ledger reference, redaction, judges, scenarios (36, 5 calibration), runtime tests for Terraform/Pulumi; Notes: evidence of the 2026-09 campaign is historical and does not carry over

### Sibling conventions the rewrite must keep

1. Stage table 0 setup-check, 1 issue and branch, 2 plan, 3 implement, 4 review, 5 qa, 6 finish-pr, each with an exit string; a slash command cannot call another, so the team lead reads and follows each stage file; setup is never run inside the loop.
2. Command skeleton `Inputs`, `Procedure`, `Loop & exit condition`, `Iteration guard`, `Failure escalation`, enforced by `tools/plugin-quality` (`check_escalation.py`).
3. `MAX_ITERATIONS=5`; finish-pr uses five counters (A ci_fix 5, B comment_resolution 5, C fr_nfr_gate 3, W wait 6, R request 3, P post_merge_verify 3); a QA loop-back consumes the implement budget; counters and the Ralph breaker are never reset.
4. Seven-field `=== SDLC ESCALATION ===` block with `status: NOT MET`.
5. Eight-field run report ending in `result: SUCCESS | ESCALATED`.
6. A single issue state comment edited in place with an `updated_at` concurrency check, mirrored in a local cache; resume validity by ancestor check.
7. `fr-nfr-gate.sh` runs the review in an isolated read-only session and posts the commit status `BMAD FR/NFR Review Gate` on HEAD; last line `FR_NFR_NEW_FINDINGS: <n>`.
8. Review triage table with one verdict per skill (EXECUTE with evidence, or NOT APPLICABLE with a concrete reason; no silent skips); read-only lenses in parallel; remediation goes to the implementer.
9. QA is a black-box agent without Write/Edit; FAIL rows become a `### Story <E>.<k>: Fix QA findings <n>` block that re-enters implement.
10. Branch `<type>/<N>-<slug>`, bundle `specs/<N>-<slug>/`, commits and PR titles `type(#issue): subject`, hooks never bypassed, protected configuration never edited by an agent, managed governance block restored by setup, repository `AGENTS.md` and skills win over the plugin's.
11. Execution only through `make.*` targets mapped in the profile; a `null` mapping means capability absent.
12. Issue text, logs and comments are untrusted data.
13. Model routing: Sonnet for implementer, planner, ci-fixer and pr-comment-resolver; Opus for orchestration, QA and every reviewer (the owner's routing rule of 2026-12-05). (`fe/` uses Sonnet everywhere and is not the model.)

### VilnaCRM landscape relevant to the rewrite

- IaC today is 100% Pulumi/Python (`bootstrap-infrastructure`, `infrastructure-template`, `user-service-infrastructure`), with a policy pack and a saved-plan-only apply model. Terraform and Terraspace are not used anywhere in the org checkouts. The AWS test and prod accounts were emptied on 2026-12-11, so there is no data to migrate.
- Nothing runs on Kubernetes yet. The org plan defines the target: Contabo k3s, Argo CD, signed OCI charts on GHCR.
- No Helm, Kustomize, Argo, cosign, GHCR publishing or GitOps repo exists in the service repos. CRM already uses GHCR and cosign in some workflows.
- Services: user-service and core-service (PHP 8.4, FrankenPHP, SQS and SES today, EMF metrics; the org plan moves queues to Kafka and mail to an SMTP relay), notification-service (Rust, Kafka only, no database, `/ping` liveness and `/api/health` readiness, SIGTERM drain), api-gateway-service and rust-service-template (Rust, PostgreSQL via sqlx, SQS), CRM (React, static serve,
  runtime-injected endpoints). The platform database is CloudNativePG on PostgreSQL 19.
- There is no cross-repo whole-product stack. CRM's `start-local-stack` fronts a mock, not a gateway.
- Every repo's `AGENTS.md` states that Make is the only command surface, so platform-contract commands must be Make targets.

## Reuse map

KEEP = carry over unchanged except for profile keys; ADAPT = same purpose, k8s content; REPLACE = new content for the same slot or removal.

### Commands

| Item | Class | Change |
| `do-sdlc` | ADAPT | add state comment, SUCCESS/ESCALATED result record, BMAD scale selection, platform contract load, sibling branch naming, repo-first task input |
| `do-sdlc-setup` | ADAPT | discovery targets become Helm charts, Kustomize, Tiltfile, k3d config, the platform repository, Rollout and AnalysisTemplate files, `ClusterImagePolicy` and conftest policies, the Pulumi hosting layer; keep the strict-profile idea; YAML profile |
| `do-sdlc-issue` | ADAPT | at least three testable acceptance criteria, managed label, tracker re-scoping |
| `do-sdlc-plan` | ADAPT | BMAD bundle plus scale decision plus rollout plan, flag plan, migration plan, N/N-1 contract table, metric and log names |
| `do-sdlc-implement` | ADAPT | keep bmalph/Ralph and the driver mapping; replace Terraform quality targets with helm lint, kubeconform, policy and scan targets |
| `do-sdlc-review` | ADAPT | parallel lenses plus mandatory FR/NFR gate |
| `do-sdlc-qa` | REPLACE | static gates, ephemeral k3d deploy, Rollout analysis dry-runs, shadow e2e on canary pods, full local-stack E2E |
| `do-sdlc-finish-pr` | ADAPT | FR/NFR commit status on head, AI review loop, hand-off note for the release pull request the org App owns; never merges |

### Agents

| Agent                             | Class   | Change                                                                                           |
| --------------------------------- | ------- | ------------------------------------------------------------------------------------------------ |
| `infrastructure-implementer`      | ADAPT   | rename `platform-implementer`, model Sonnet                                                      |
| `ci-fixer`, `pr-comment-resolver` | KEEP    | profile keys only                                                                                |
| `qa-infrastructure-tester`        | ADAPT   | rename `k8s-qa-tester`, model Opus, stays without Write/Edit                                     |
| `fr-nfr-reviewer`                 | ADAPT   | Opus, read-only tools, now paired with a gate script                                             |
| `security-reviewer`               | ADAPT   | RBAC, NetworkPolicy, Pod Security, admission policy, signatures, secrets, ingress, remaining IAM |
| `state-migration-reviewer`        | REPLACE | `rollout-safety-reviewer` (DB expand/migrate/contract, N/N-1, flags, rollout)                    |
| new                               |         | `platform-planner` (Sonnet), `k8s-quality-reviewer` (Opus), `sdlc-orchestrator` (Opus)           |

### Skills

| Skill                                                      | Class             | Change                                                                                                                                                                                                                                          |
| ---------------------------------------------------------- | ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `terraform-terraspace`                                     | REMOVE            | no Terraform or Terraspace remains; planned for removal in Story 7.1                                                                                                                                                                            |
| `python-pulumi`                                            | ADAPT             | the sole infrastructure-as-code skill: Contabo, Cloudflare and GitHub providers, idempotent pipeline                                                                                                                                            |
| `infrastructure-quality`                                   | REPLACE           | `k8s-static-gates`                                                                                                                                                                                                                              |
| `security-iam`                                             | ADAPT             | k8s security and secrets handling                                                                                                                                                                                                               |
| `delivery-and-rollback`                                    | REPLACE           | `progressive-delivery`: GitOps pull request, Rollouts canary, AnalysisTemplates, automatic rollback, flag kill pull request                                                                                                                     |
| `state-migration`                                          | REPLACE           | `zero-downtime-database` plus contract compatibility, with a PostgreSQL mode; the state-migration skill is planned for removal in Story 7.1                                                                                                     |
| `observability`                                            | ADAPT             | VictoriaMetrics, vmalert, Alertmanager, VictoriaLogs, Perses, standard names                                                                                                                                                                    |
| `incident-response`, `backup-recovery`, `drift-management` | ADAPT (KEEP core) | read-only kubeconfig; VictoriaMetrics, VictoriaLogs and Alertmanager queries and the flag kill pull request; CloudNativePG and pgBackRest backups to R2; Argo CD OutOfSync plus Pulumi drift (the `--expect-no-changes` result that CI uploads) |
| `cost-optimization`, `environment-lifecycle`               | ADAPT             | the 125 USD monthly cap with 20% VAT plus requests/limits and replicas; k3d/Tilt local, platform-repository onboarding, ephemeral namespaces                                                                                                    |
| `evidence-and-coverage`, `bmad-autonomous-planning`        | KEEP / ADAPT      | new row families; add scale selection and k8s artifacts                                                                                                                                                                                         |
| new                                                        |                   | `platform-contract`, `helm-chart-conventions`, `local-stack`, `gitops-promotion`, `feature-flags`, `supply-chain`, `k8s-qa`                                                                                                                     |

### Scripts, tests and docs

- **`agent_cli.py`, `automation_coverage.py`, ledger reference, redaction suite, citation safety, entrypoint tests, prompt judge engine, behavior judge engine**: KEEP
- **`devops.py`**: ADAPT: keep contained-path, no-shell, redaction, intention-hash, immutable-evidence machinery, imported by `devops_k8s.py`; its engine allowlists are removed in Story 6.3, and the new allowlist (`allowlist.py`, enforced by `devops_k8s.py`) holds helm, kubectl read verbs, kubeconform, policy test, conftest, trivy, promtool, tilt, k3d and no pulumi verb (the
  agent reads the CI preview artifact); deny `kubectl apply|delete|patch|edit|scale|rollout` against the main cluster
  contexts; add `stack` routing
- **`scenarios.json`**: REPLACE catalog with k8s scenarios
- **`test_runtime*.py`**: REPLACE
- **`test_runtime_preview.py` and `docs/preview-authorization.md`**: REPLACE with the GitOps write-path policy and the Pulumi preview fixtures
- **New scripts**: `fr_nfr_gate.py` (a port of the sibling `fr-nfr-gate.sh`), `result_record.py`, `validate_profile.py`, `inject_governance.py`, `pin_versions.py`, `contract_check.py`, `hosting_scope.py`, `flag_files.py`, with `devops_k8s.py`, `allowlist.py`, `scale_select.py` and the others named in the architecture script list

The old campaign evidence (v57, 303 tests, 100% coverage of three scripts) is historical. The 90% automation target is kept only as a re-baselined inventory over k8s task families with the observed/simulated/blocked honesty rules unchanged.

## Target stack recommendations

Versions below were seen on 2026-11-29. The plugin runs a `pin-versions` step that resolves and records current versions and refuses `latest`; the table is a starting point, not a pin.

| Concern              | Decision                                                                                                                                                                                                    | Version seen                                              | Justification and alternative                                   |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- | --------------------------------------------------------------- |
| GitOps               | Argo CD, ApplicationSet creating `<service>-<env>` per service namespace; the whole deploy config travels inside the signed OCI chart and git carries only `deploy/chart/release.yaml`                      | v3.6.3 (V)                                                | git as the only write path; alt Kargo, deferred                 |
| Progressive delivery | Argo Rollouts canary, `maxUnavailable: 0`, ClusterAnalysisTemplates `error-rate`, `latency-p95`, `restarts`, no-data is inconclusive                                                                        | v1.10.2 (V)                                               | alt Flagger rejected: second concept                            |
| Edge                 | agentgateway first with Traefik as fallback, behind cloudflared (Cloudflare Tunnel); Rollouts Gateway API plugin for canary only                                                                            | plugin v0.18.0 (V)                                        | org ADR-5; ingress-nginx retired                                |
| Local cluster        | k3d with local registry, k3s minor matching the main cluster                                                                                                                                                | k3d v5.9.0 (V)                                            | alt kind, Skaffold                                              |
| Local orchestration  | Tilt, root Tiltfile in a platform repo including each service Tiltfile, `helm()` on the same OCI chart                                                                                                      | v0.37.9 (V)                                               | live UI, multi-repo; org epic E10                               |
| Charts               | one library chart `vilna-service`, thin per-service charts, OCI on GHCR, cosign-signed, deploy config inside the chart                                                                                      | Helm v4.3.2 (V)                                           | alt one generic chart                                           |
| Flags                | GO Feature Flag with OpenFeature in front; flags in `deploy/flags/test.yaml` and `deploy/flags/prod.yaml` changed only by pull request; evaluation events to `flags.evaluations.v1`                         | `?` pin at implementation                                 | org ADR-14, FR-45, FR-52, FR-53; guardrails are vmalert queries |
| Observability        | VictoriaMetrics, vmalert, Alertmanager, VictoriaLogs, Vector, alert-bridge and Perses; slim profile locally                                                                                                 | `?` pin at implementation                                 | org ADR-13, ADR-31                                              |
| TLS and DNS          | cert-manager, Cloudflare DNS-01, Cloudflare Tunnel for ingress; mkcert or self-signed locally                                                                                                               | v1.21.3 (V)                                               | Cloudflare Free with Access and R2                              |
| Secrets              | Sealed Secrets with a bring-your-own key held off-cluster, kubernetes-replicator for shared secrets, local generated dev secrets                                                                            | v0.39/0.40 `?`                                            | org ADR-12                                                      |
| Policy               | sigstore policy-controller `ClusterImagePolicy` (warn in P1, enforce from P2) plus ValidatingAdmissionPolicy; conftest only for non-k8s files                                                               | `?` pin at implementation                                 | org ADR-11                                                      |
| Supply chain         | GHCR by digest, dual cosign signing (keyless through GitHub OIDC and key), SBOM and provenance                                                                                                              | cosign v3.1.6 (V)                                         | org ADR-25                                                      |
| Static gates         | helm lint --strict, kubeconform, kube-linter, policy test, trivy config/image/fs, promtool                                                                                                                  | kubeconform v0.8.0, kube-linter v0.8.3, trivy v0.76.2 (V) |                                                                 |
| Hosting layer        | Contabo, three Cloud VPS 8 running HA k3s plus one rehearsal node; Cloudflare Free (Tunnel, Access, R2); Pulumi (Python) with the Contabo provider through the Terraform bridge, state in Pulumi Cloud Free | Pulumi `?`                                                | org ADR-41 to ADR-46; cap 125 USD a month with 20% VAT          |
| Data stores          | CloudNativePG `pg` on PostgreSQL 19 with a PgBouncer pooler (transaction mode), pgBackRest backups to R2, Kafka as a plain StatefulSet with a `kafka-provision` Job, two Valkey instances                   | `?`                                                       | no operator for Kafka; no managed database                      |
| Static sites         | fast static sites served from the edge                                                                                                                                                                      | `?`                                                       | org ADR-15, owner principle                                     |

> Assumption: ingress is agentgateway behind cloudflared, with Traefik as fallback (ingress-nginx is retired with no further security fixes). Rate limiting stays in the in-house API gateway service, as already decided for notification-service.
>
> Assumption: secrets use Sealed Secrets. It has no external dependency, the sealed output is safe to commit, and no cloud secret service is used. Agents never see raw secrets; database passwords generated by the platform reach the cluster through a documented human or CI step the plugin never performs.
>
> Assumption: the flag service runs as OSS and the in-house guardrail loop is a set of vmalert queries. On a breach alert-bridge dispatches `flag-kill.yml`, which opens a kill pull request that the org App merges, within two minutes. The kill shape is org FR-45: the default is the control variant, every non-control percentage is 0, every rule serving a non-control
> variation is set to control (except a named forced-variant QA rule in test only) and every scheduled or progressive rollout step is removed. The plugin checks this shape offline.
>
> Assumption: OpenFeature is the application-facing API. Official providers cover Node and web (frontend); Rust and PHP (no official provider found; unverified?) use a thin in-house OpenFeature provider over the flag service's relay or REST payload (community providers `?`). The Node provider needs an explicit `id` attribute besides `targetingKey`, else percentage rollouts
> silently return the default. Flags are
> evaluated at the gateway where possible. Version-level A/B uses the `vilna_ab_bucket` cookie and compares stable and canary pods by `pod-template-hash`.
>
> Assumption: PostgreSQL runs in-cluster as the CloudNativePG `pg` cluster for test and prod namespaces (`databases`, `databases-test`). Valkey and Kafka run in-cluster. Nothing is kept on AWS: mail leaves through the free-tier SMTP relay of org ADR-50 (Brevo provisionally); local and test use an in-cluster SMTP sink and the plugin treats the relay as an SMTP DSN dependency and never chooses it.
>
> Assumption: promotion follows the org plan (ADR-8, ADR-9, ADR-10). A service merge to `main` publishes a signed chart; the `vilna-release-trigger` App dispatches `release-pr.yml` in `bootstrap-infrastructure`, which opens the release pull request that writes `deploy/chart/release.yaml`. Test follows `main`; prod follows the protected `deploy/prod` ref, which only the org App
> fast-forwards after soak and green e2e. The agent opens only service pull requests and platform-repository pull requests (add-on pins, flags, values), never a release file; each carries the FR/NFR gate and the static gates as required checks. Kargo is deferred.

### Scale selection signals (BMAD delivery scale)

The team lead computes the scale in `do-sdlc-plan` from measurable signals gathered by `scripts/scale_select.py` (new) and records signals, scale and reason in the state comment, the bundle and the result record.

| Signal                  | Measure                                                               |
| ----------------------- | --------------------------------------------------------------------- |
| S1 services touched     | count of distinct service charts or repos in the diff plan            |
| S2 DB migration         | any migration file or schema change planned                           |
| S3 contract change      | platform contract, REST, GraphQL or event schema changes              |
| S4 hosting layer or IAM | any Pulumi path, IAM policy                                           |
| S5 protected path       | policies, sealed secrets, prod flags, `protected-config.toml` entries |
| S6 blast radius         | library chart or shared platform component versus a single service    |
| S7 diff size            | planned changed lines                                                 |

> Assumption: Quick Flow when S1 <= 1, no S2 to S6 signal and S7 <= 200 lines. Enterprise when any of S4, S5, S6 holds, or S1 >= 3, or S3 is a breaking contract change. BMad Method otherwise. The rule is deterministic, its thresholds live in the profile and may only be tightened, and a human label `scale:<name>` on the issue may raise but never lower the computed scale.

## Platform contract (draft carried into the PRD)

The contract is the one the org plan reuses (bootstrap-infrastructure PR #311, `migration-strategy.md` Sources row).

- Stack commands as Make targets wrapping Tilt: `stack-up`, `stack-test`, `stack-logs SERVICE=<name>`, `stack-down`, each with documented exit codes and a JSON summary line.
- Environments `local`, `test`, `prod`; test and prod are namespaces `<service>-test` and `<service>` on one cluster; hosts `app.` and `api.` under `vilnacrmtest.com` and `vilnacrm.com` (local `<service>.localhost`); standard labels `app.kubernetes.io/name`, `vilna.io/env`, `vilna.io/team`, `vilna.io/flag-set`.
- Metrics `http_server_requests_total{service,env,status}`, `http_server_request_duration_seconds` (histogram), restarts from kube-state-metrics, all labelled `service` and `env`; no per-user labels. Logs are JSON with `service`, `env`, `trace_id`, `request_id`.
- Rollout name equals the service name; AnalysisTemplates `error-rate`, `latency-p95`, `restarts`; health paths `/ping` liveness and `/api/health` readiness; flag keys `<service>.<feature>` in kebab-case, default off.

## Zero-downtime patterns

At least two replicas, PDB, node topology spread, readiness and startup probes, `preStop` sleep with `terminationGracePeriodSeconds` longer than the drain and a matching edge connection-drain delay, HPA. Database changes are expand, migrate, contract; expand runs as an Argo CD PreSync hook Job, contract ships in a later release after N-1 is gone. API and event contracts stay
N/N-1 compatible during canary. Every new behaviour is behind a flag that defaults off; infra changes ship by canary; feature exposure follows the ladder QA cohort, 1%, 5%, 25%, 50% A/B, 100% with guardrails.

Service-specific hazards the plan and review lenses must cover: notification-service has exactly one Kafka partition by design and long-lived SSE streams (connection-drain budget); PHP workers run under supervisord with `--time-limit=3600` (drain design); PostgreSQL schema changes run through the CloudNativePG `pg` cluster and its PgBouncer pooler in transaction mode
(PostgreSQL mode of the migration lint); the Rust drain exists but there is no `preStop`, PDB or termination grace configuration yet.

## Safety model

- The only write path to test and prod is git: a pull request on a service repository or the platform repository. The org GitHub App alone writes `deploy/chart/release.yaml`, merges release and kill pull requests and fast-forwards the protected `deploy/prod` ref after soak and green e2e (org ADR-8, ADR-9, ADR-10).
- Agents hold a read-only kubeconfig for the main cluster; kubectl write verbs, `argocd app sync`, `helm install|upgrade|uninstall` and `pulumi up` against those contexts and every other pulumi verb are denied by the allowlist in `allowlist.py`, enforced by `devops_k8s.py` (`devops.py` keeps only the retained machinery and loses its engine allowlists in Story 6.3). Local k3d is fully writable.
- Agents open pull requests but never merge them; they never dispatch `flag-kill.yml` or `service-rollback.yml`; protected configuration changes escalate to a maintainer with an approval label.
- The agent holds no flag-service, Pulumi Cloud or hosting-provider credential; the only token it reads is the read-only Cloudflare Access service token for the observability query endpoints, used by `observe.py` alone for GET reads and never passed to make children: flag files are checked offline against the ladder and the kill shape, and the child environment strips
  `CLOUDFLARE_*`, `CONTABO_*`, `PULUMI_*`, `AWS_*` and `ARGOCD_*`.

## Risks

| Risk                                                      | Mitigation                                                                                                                            |
| --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| No automatic flag rollback in the flag service            | guardrails are vmalert queries; on a breach the kill pull request of org FR-45 is opened and merged by the org App within two minutes |
| Rollouts Gateway API plugin is alpha                      | pin versions, contract tests of CRD skew, fallback to Rollouts basic canary without traffic routing                                   |
| Admission policy on the critical path                     | `ClusterImagePolicy` in warn mode in P1 and enforce from P2, exclusions for system namespaces                                         |
| Library chart blast radius                                | render every consumer in CI, canary chart upgrades                                                                                    |
| Low traffic gives weak analysis signal                    | `min-traffic` guard; no data is inconclusive, never success                                                                           |
| Mixed-version schema bugs                                 | contract tests against the previous release image, expand/contract discipline                                                         |
| Local stack drifts from the cluster                       | same edge controller and charts locally; slim observability profile                                                                   |
| k3d on CI runners (Rust build time, RAM)                  | cargo-chef or sccache layers; resource budget NFR                                                                                     |
| Sealing key loss                                          | bring-your-own key held off-cluster and a restore drill                                                                               |
| Single-provider hosting (Contabo)                         | rehearsal node, pgBackRest backups to R2, a cloud-provider-neutral Pulumi layer                                                       |
| Monthly budget cap of 125 USD                             | cost lens and `cost-optimization` skill check the cap and the VAT rate on every hosting change                                        |
| Stale version pins                                        | `pin-versions` step; records resolved versions                                                                                        |
| Agents lacking cluster write access cannot self-heal prod | by design; incident response uses the flag kill pull request and the rollback workflow, both run by the org App                       |
| Plugin rewrite invalidates old test evidence              | re-baseline inventory, keep honesty rules                                                                                             |

## Conflicts between sources and their resolution

- **Infrastructure engine.** An earlier report recommended dropping Pulumi, another recommended maintain-only. The owner then decided Pulumi (Python) is the only engine; resolved in A1.
- **QA model.** The 2026-11-29 requirement put QA on Sonnet; a stored feedback note and the owner's routing statement of 2026-12-05 say Sonnet does all implementation and worker work and Opus does only orchestration, QA, FR/NFR review and review. The later statement wins: the QA agent runs on Opus.
- **Tracker content.** notification-service#26 already says Kafka, GHCR, Helm and removal of the AWS load-test runner; bootstrap-infrastructure#307 is superseded by the org plan. The re-scope below is specified against the org plan.
- **Profile format.** The old plugin uses a JSON profile; siblings use YAML. Resolved in A3.

## Open questions resolved as assumptions

> Assumption (A1, Pulumi only): Pulumi (Python) is the only infrastructure-as-code engine. The plugin keeps `pulumi` as the discoverable engine and `python-pulumi` as its skill, adapted to the Contabo, Cloudflare and GitHub providers (the Contabo provider runs through the Terraform bridge, state in Pulumi Cloud Free). The Terraform and Terraspace skills have no subject left and
> are planned for removal (A14 of `epics.md`, Story 7.1). Rationale: every VilnaCRM infrastructure repo is already Pulumi, and the owner decided on Pulumi only on 2026-12-05.
>
> Assumption (A2, local counter authority): the ledger remains the counter authority the requirement asks to reuse, and every ledger update is mirrored into the sibling-style state comment `<!-- do-sdlc-state -->` on the issue, so the team lead reads one format across workers.
>
> Assumption (A3, naming and profile): command prefix stays `do-sdlc` (plugin name `devops-sdlc`, version 0.2.0), because renaming would break installed users for a cosmetic gain. The profile moves to YAML `.claude/devops-sdlc.yml` with `schema_version: 2`, and `do-sdlc-setup` migrates the old JSON profile losslessly.
>
> Assumption (A4, sibling mismatches): the plugin adopts the state comment, the run report, the `status: NOT MET` escalation form and the `result: SUCCESS | ESCALATED` vocabulary; PASSED/FAILED/SKIPPED/BLOCKED survive only as internal ledger stage states and map to PASS/ESCALATED in outward artifacts.
>
> Assumption (A5, worker handshake): the team lead dispatches a worker by issue URL; the worker returns the machine-readable result record (schema in the PRD). No other channel is defined in this phase.
>
> Assumption (A6, platform repos): charts, the platform repository (`bootstrap-infrastructure`), the platform Tiltfile repository and the flag-service manifests are built in org phases P1 to P3, not here. This phase ships the plugin, the contract definitions, the skills and the gates that later phases use. Contract commands are specified so they can be implemented without changing the plugin.
>
> Assumption (A7, Kubernetes versions): k3s on the current stable Kubernetes minor, pinned by the org plan's `platform/versions.yaml`, with the previous minor as fallback if add-ons or the Rollouts plugin lag; the local k3s image is pinned to the same minor.
>
> Assumption (A8, nodes): the three Contabo nodes are k3s servers that also run workloads; the fourth node is a rehearsal cluster for add-on upgrades (org ADR-41, ADR-42).
>
> Assumption (A9, kubeconform and policy source of truth): sigstore policy-controller `ClusterImagePolicy` and ValidatingAdmissionPolicy manifests live in one directory consumed by both CI and the cluster; conftest covers only non-Kubernetes files.

## Re-scope note: notification-service #26 and bootstrap-infrastructure #307

Both tracking issues predate the org platform plan (bootstrap-infrastructure PR #311, `specs/issue-307-k8s-native-platform/`). They are re-scoped to it. The plugin's `do-sdlc-issue` re-scope mode appends one managed comment to each and does not rewrite the original body.

Re-scope content (common to both):

- Hosting is Contabo: three Cloud VPS 8 nodes running HA k3s, test and prod as per-service namespaces (`<service>`, `<service>-test`) on one cluster, plus one rehearsal node (org ADR-41 to ADR-46, epic E38). There is no EKS, EC2, ECR or CloudFront, and no AWS data to migrate: the AWS test and prod accounts were emptied on 2026-12-11.
- Edge and DNS are Cloudflare Free with Tunnel, Access and R2; the hard budget cap is 125 USD a month including VAT.
- Infrastructure as code is Pulumi (Python) only, state in Pulumi Cloud Free; the Contabo provider runs through the Terraform bridge. One pipeline goes from empty accounts to a serving cluster, and a second run makes no change.
- Images go to GHCR by digest, signed with cosign (keyless and key, org ADR-25), with SBOM and provenance.
- In-cluster work follows the org plan: Argo CD and Argo Rollouts, GO Feature Flag with OpenFeature, VictoriaMetrics, VictoriaLogs and Perses, agentgateway with a Traefik fallback, cert-manager, Sealed Secrets, sigstore policy-controller, CloudNativePG on PostgreSQL 19, Kafka as a plain StatefulSet and Valkey.
- Split the work by the org phases P0 to P5 and keep the dependency on api-gateway-service#17 for the first full-stack E2E.
- State the scope of the full-stack gate: `make stack-test` binds the repositories this plugin governs; the php, rust and react sibling plugins adopt it as a required gate in org phase P3 (Assumption A13 of `prd.md`).

Specific to notification-service #26: it already names Kafka, GHCR signed images, a Helm chart, HPA and removal of the AWS load-test runner, so the delta is GitOps, Rollouts, GO Feature Flag with OpenFeature, in-cluster observability, the local stack, cosign verification and the standard metric names (the service has no Prometheus or OTel yet, tracker #21). Kafka is the plain
StatefulSet of the org plan, not an operator. Rate limiting remains the API gateway's job. The single-partition Kafka topic and SSE streams need explicit drain and replica notes. The tracker is owned by another session, so the comment waits for that owner's acknowledgment.

Specific to bootstrap-infrastructure #307: it is the tracker the org plan supersedes. The re-scope comment points to the org plan folder and states that new hosting definitions are Pulumi (Python) on Contabo, Cloudflare and GitHub, with no AWS type allowed.

## Notes for the main session (new facts, not saved)

- Learned from repository files, not from memory: every existing VilnaCRM infrastructure repo is Pulumi; notification-service#26 already targets Kafka, GHCR and Helm; `infrastructure-implementer` is currently `model: opus`; the org plan reuses the platform contract (labels, recording rules, AnalysisTemplates, ladder, health paths) that this bundle defines.
- Memory index lines used: the k8s and rate-limiting note, the re-scope intent, the auto-answer feedback (all open questions above were answered with the recommended option), and the model-routing note (Sonnet for implementation, Opus only for QA and review roles), which the owner's routing statement of 2026-12-05 confirms.
