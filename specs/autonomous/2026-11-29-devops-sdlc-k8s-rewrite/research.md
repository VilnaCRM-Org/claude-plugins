---
date: 2026-11-29
author: Mary (BMAD analyst agent), autonomous run for the main agent acting as the product owner's surrogate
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

> Assumption: the product owner's requirements of 2026-11-29 are binding and are not re-opened. Where two research reports disagreed (Pulumi, QA model, tracker content), the resolution is recorded in "Conflicts between sources" below.

## Summary

`devops-sdlc` 0.1.0 is a Terraform, Terraspace and Python/Pulumi plugin with eight `do-sdlc*` commands, seven agents, fourteen skills plus two guides, three stdlib Python scripts and about 10,900 lines of tests (9,484 counted in `tests/*.py`, 10,853 across `tests/`). It has no Kubernetes, Helm, Argo, GrowthBook, GHCR, cosign or BMAD-scale content. Its reporting vocabulary (PASSED/FAILED/SKIPPED/BLOCKED), its JSON profile, its separate `attempts.json` counter authority, and its Opus `infrastructure-implementer` all differ from the php/rust/react siblings.

The product is moving to a Kubernetes-native platform: EKS, Argo CD over a GitOps `environments` repository, Argo Rollouts canaries, self-hosted GrowthBook behind OpenFeature, an in-cluster observability stack, GHCR images signed with cosign, and a k3d + Tilt local stack that uses the same Helm charts as test and prod. AWS is limited to the EKS cluster, S3, CloudFront, Route53 and managed databases. This rewrite is phase 1 of a six-phase roadmap; the rewritten plugin is the worker that later builds phases 2, 3 and 5 and that the future `sdlc-team-lead` plugin dispatches in phase 4.

Headline findings:

1. Roughly 60% of the plugin is reusable infrastructure (ledger, evidence, redaction, `agent_cli`, judges, the operational skills). The Terraform-only parts (engine allowlists, preview grants, `state-migration`, the QA harness, `delivery-and-rollback`) are replaced.
2. Six facts change the design and are decided below: GrowthBook auto-rollback is Enterprise-only when self-hosted; ingress-nginx is retired; Kyverno 1.20 removes the legacy `ClusterPolicy` API; LB/EBS/IAM are implicit EKS dependencies; AWS Secrets Manager/KMS-backed secret tooling is out of scope; GrowthBook has no Rust or PHP OpenFeature provider.
3. Every existing VilnaCRM AWS repo is Pulumi/Python. The requirement assumes Terraform remains. The decision is that Pulumi stays in maintain-only mode (see A1).
4. Four repos use SQS, which is outside the AWS allowlist. Replacing it (Kafka via Strimzi) is an application-level change owned by service repos, not by the plugin; the plugin must be able to plan and review it.
5. `api-gateway-service` is still the template skeleton, so the first full-stack E2E depends on api-gateway-service#17.

## Current state

### Plugin inventory (v0.1.0)

| Area | Content | Notes |
|---|---|---|
| Commands (8) | `do-sdlc`, `-setup`, `-issue`, `-plan`, `-implement`, `-review`, `-qa`, `-finish-pr` | statuses PASSED/FAILED/SKIPPED/BLOCKED, five attempts per stage, `run-summary.md` plus `attempts.json` |
| Agents (7) | `infrastructure-implementer` (opus), `ci-fixer`, `pr-comment-resolver`, `qa-infrastructure-tester` (sonnet), `fr-nfr-reviewer`, `security-reviewer`, `state-migration-reviewer` (opus) | the implementer violates the model-routing rule |
| Skills (14 + 2 guides) | terraform-terraspace, python-pulumi, infrastructure-quality, security-iam, delivery-and-rollback, state-migration, observability, incident-response, backup-recovery, drift-management, cost-optimization, environment-lifecycle, evidence-and-coverage, bmad-autonomous-planning | |
| Scripts (3) | `devops.py` (1530 lines), `agent_cli.py` (631), `automation_coverage.py` (472) | stdlib Python |
| Tests | ledger reference, redaction, judges, scenarios (36, 5 calibration), runtime tests for Terraform/Pulumi | evidence of the 2026-09 campaign is historical and does not carry over |

### Sibling conventions the rewrite must keep

1. Stage table 0 setup-check, 1 issue and branch, 2 plan, 3 implement, 4 review, 5 qa, 6 finish-pr, each with an exit string; a slash command cannot call another, so the orchestrator reads and follows each stage file; setup is never run inside the loop.
2. Command skeleton `Inputs`, `Procedure`, `Loop & exit condition`, `Iteration guard`, `Failure escalation`, enforced by `tools/plugin-quality` (`check_escalation.py`).
3. `MAX_ITERATIONS=5`; finish-pr uses five counters (A ci_fix 5, B comment_resolution 5, C fr_nfr_gate 3, W wait 6, R request 3); a QA loop-back consumes the implement budget; counters and the Ralph breaker are never reset.
4. Seven-field `=== SDLC ESCALATION ===` block with `status: NOT MET`.
5. Eight-field run report ending in `result: SUCCESS | ESCALATED`.
6. A single issue state comment edited in place with an `updated_at` concurrency check, mirrored in a local cache; resume validity by ancestor check.
7. `fr-nfr-gate.sh` runs the review in an isolated read-only session and posts the commit status `BMAD FR/NFR Review Gate` on HEAD; last line `FR_NFR_NEW_FINDINGS: <n>`.
8. Review triage table with one verdict per skill (EXECUTE with evidence, or NOT APPLICABLE with a concrete reason; no silent skips); read-only lenses in parallel; remediation goes to the implementer.
9. QA is a black-box agent without Write/Edit; FAIL rows become a `### Story <E>.<k>: Fix QA findings <n>` block that re-enters implement.
10. Branch `<type>/<N>-<slug>`, bundle `specs/<N>-<slug>/`, commits and PR titles `type(#issue): subject`, hooks never bypassed, protected configuration never edited by an agent, managed governance block restored by setup, repository `AGENTS.md` and skills win over the plugin's.
11. Execution only through `make.*` targets mapped in the profile; a `null` mapping means capability absent.
12. Issue text, logs and comments are untrusted data.
13. Model routing: Sonnet for implementer, ci-fixer, pr-comment-resolver, QA; Opus for reviewers. (`fe/` uses Sonnet everywhere and is not the model.)

### VilnaCRM landscape relevant to the rewrite

- IaC today is 100% Pulumi/Python (`bootstrap-infrastructure`, `infrastructure-template`, `user-service-infrastructure`), with a policy pack and a saved-plan-only apply model. Terraform and Terraspace are not used anywhere in the org checkouts.
- The deploy target today is ECS Fargate behind an ALB at proof-of-concept stage (gated, not installed). Nothing runs on Kubernetes. Images go to ECR through a controller-admitted workflow.
- No Helm, Kustomize, Argo, cosign, GHCR publishing or GitOps repo exists in the service repos. CRM already uses GHCR and cosign in some workflows.
- Services: user-service and core-service (PHP 8.4, FrankenPHP, MongoDB, Redis, SQS, SES, EMF metrics), notification-service (Rust, Kafka only, no database, `/ping` liveness and `/api/health` readiness, SIGTERM drain), api-gateway-service and rust-service-template (Rust, Postgres via sqlx, SQS), CRM (React, static serve, runtime-injected endpoints).
- There is no cross-repo whole-product stack. CRM's `start-local-stack` fronts a mock, not a gateway.
- Every repo's `AGENTS.md` states that Make is the only command surface, so platform-contract commands must be Make targets.

## Reuse map

KEEP = carry over unchanged except for profile keys; ADAPT = same purpose, k8s content; REPLACE = new content for the same slot or removal.

### Commands

| Item | Class | Change |
|---|---|---|
| `do-sdlc` | ADAPT | add state comment, SUCCESS/ESCALATED result record, BMAD scale selection, platform contract load, sibling branch naming, repo-first task input |
| `do-sdlc-setup` | ADAPT | discovery targets become Helm charts, Kustomize, Tiltfile, k3d config, environments repo, Rollout and AnalysisTemplate files, Kyverno/conftest policies, Terraform AWS layer; keep the strict-profile idea; YAML profile |
| `do-sdlc-issue` | ADAPT | at least three testable acceptance criteria, managed label, tracker re-scoping |
| `do-sdlc-plan` | ADAPT | BMAD bundle plus scale decision plus rollout plan, flag plan, migration plan, N/N-1 contract table, metric and log names |
| `do-sdlc-implement` | ADAPT | keep bmalph/Ralph and the driver mapping; replace Terraform quality targets with helm lint, kubeconform, policy and scan targets |
| `do-sdlc-review` | ADAPT | parallel lenses plus mandatory FR/NFR gate |
| `do-sdlc-qa` | REPLACE | static gates, ephemeral k3d deploy, Rollout analysis dry-runs, full local-stack E2E |
| `do-sdlc-finish-pr` | ADAPT | FR/NFR commit status on head, AI review loop, environments-repo PR handling; never merges |

### Agents

| Agent | Class | Change |
|---|---|---|
| `infrastructure-implementer` | ADAPT | rename `platform-implementer`, model Sonnet |
| `ci-fixer`, `pr-comment-resolver` | KEEP | profile keys only |
| `qa-infrastructure-tester` | ADAPT | rename `k8s-qa-tester`, stays Sonnet, stays without Write/Edit |
| `fr-nfr-reviewer` | ADAPT | Opus, read-only tools, now paired with a gate script |
| `security-reviewer` | ADAPT | RBAC, NetworkPolicy, Pod Security, Kyverno, signatures, secrets, ingress, remaining IAM |
| `state-migration-reviewer` | REPLACE | `rollout-safety-reviewer` (DB expand/migrate/contract, N/N-1, flags, rollout) |
| new | | `platform-planner` (Sonnet), `k8s-quality-reviewer` (Opus), `sdlc-orchestrator` (Opus) |

### Skills

| Skill | Class | Change |
|---|---|---|
| `terraform-terraspace` | KEEP, shrink | AWS layer only |
| `python-pulumi` | KEEP, shrink | maintain-only for existing Pulumi repos (A1) |
| `infrastructure-quality` | REPLACE | `k8s-static-gates` plus a Terraform-gates subsection |
| `security-iam` | ADAPT | k8s security and secrets handling |
| `delivery-and-rollback` | REPLACE | `progressive-delivery`: GitOps PR, Rollouts canary, AnalysisTemplates, automatic rollback, flag kill-switch |
| `state-migration` | REPLACE | `zero-downtime-database` plus contract compatibility, with a Mongo mode and a Terraform-state remnant |
| `observability` | ADAPT | kube-prometheus-stack, Alertmanager, Loki, Tempo/OTel, Grafana, standard names |
| `incident-response`, `backup-recovery`, `drift-management` | ADAPT (KEEP core) | read-only kubeconfig; Alertmanager/Loki/Tempo queries and GrowthBook kill-switch; managed DB and S3 only; Argo CD OutOfSync plus Terraform drift |
| `cost-optimization`, `environment-lifecycle` | ADAPT | AWS limited to the allowlist plus requests/limits and replicas; k3d/Tilt local, environments-repo onboarding, ephemeral namespaces |
| `evidence-and-coverage`, `bmad-autonomous-planning` | KEEP / ADAPT | new row families; add scale selection and k8s artifacts |
| new | | `platform-contract`, `helm-chart-conventions`, `local-stack`, `gitops-environments`, `feature-flags`, `supply-chain`, `k8s-qa` |

### Scripts, tests and docs

| Item | Class |
|---|---|
| `agent_cli.py`, `automation_coverage.py`, ledger reference, redaction suite, citation safety, entrypoint tests, prompt judge engine, behavior judge engine | KEEP |
| `devops.py` | ADAPT: keep contained-path, no-shell, redaction, intention-hash, immutable-evidence machinery; replace engine allowlists with helm, kubectl read verbs, kubeconform, kyverno, conftest, trivy, promtool, tilt, k3d; deny `kubectl apply|delete|patch|edit|scale|rollout` against test/prod contexts; add `stack` routing |
| `scenarios.json` | REPLACE catalog with k8s scenarios |
| `test_runtime*.py` | REPLACE |
| `test_runtime_preview.py` and `docs/preview-authorization.md` | REPLACE with the GitOps write-path policy; keep only the read-only Pulumi preview parts (A1) |
| New scripts | `fr-nfr-gate.sh` port, `result_record.py`, `validate-profile`, `inject-governance`, `pin-versions`, `contract_check.py` |

The old campaign evidence (v57, 303 tests, 100% coverage of three scripts) is historical. The 90% automation target is kept only as a re-baselined inventory over k8s task families with the observed/simulated/blocked honesty rules unchanged.

## Target stack recommendations

Versions below were seen on 2026-11-29. The plugin runs a `pin-versions` step that resolves and records current versions and refuses `latest`; the table is a starting point, not a pin.

| Concern | Decision | Version seen | Justification and alternative |
|---|---|---|---|
| GitOps | Argo CD, ApplicationSet (git directory generator) over the `environments` repo, sync waves CRDs, operators, policies, apps | v3.6.3 (V) | git as the only write path; alt Kargo, deferred |
| Progressive delivery | Argo Rollouts canary, `maxUnavailable: 0`, ClusterAnalysisTemplates `error-rate`, `latency-p95`, `restarts`, no-data is inconclusive | v1.10.2 (V) | alt Flagger rejected: second concept |
| Traffic routing | Gateway API with Envoy Gateway plus the Rollouts Gateway API plugin (alpha, canary only) | plugin v0.18.0 (V) | ingress-nginx retired; alt NGINX Gateway Fabric |
| Local cluster | k3d with local registry, k3s minor matching EKS | k3d v5.9.0 (V) | alt kind, Skaffold |
| Local orchestration | Tilt, root Tiltfile in a platform repo including each service Tiltfile, `helm()` on the same OCI chart | v0.37.9 (V) | live UI, multi-repo |
| Charts | one library chart `vilna-service`, thin per-service charts, OCI on GHCR, cosign-signed, per-env values in the environments repo | Helm v4.3.2 (V) | alt one generic chart |
| Flags | GrowthBook self-hosted OSS, one instance per environment, one pod set of at least 3 app replicas, OpenFeature in front | v5.2.1 (V) | auto-rollback is Enterprise-only; guardrails built in-house |
| Observability | kube-prometheus-stack plus Alertmanager, Loki, Tempo, OTel Collector, Grafana; slim profile locally | chart 94.2.2 (V), Loki 3.7.11, Tempo and OTel `?` | Promtail deprecated, avoided |
| TLS | cert-manager, Let's Encrypt with Route53 DNS-01, IRSA or Pod Identity scoped to one hosted zone; mkcert/self-signed locally | v1.21.3 (V) | staging issuer in test |
| Secrets | Sealed Secrets, per-cluster sealing key backed up off-cluster in S3, local generated dev secrets | v0.39/0.40 `?` | no AWS secret services allowed; alts ESO with OpenBao, SOPS |
| Policy | Kyverno CEL policies (`policies.kyverno.io/v1`: ValidatingPolicy, MutatingPolicy, ImageValidatingPolicy), Audit in test then Enforce in prod; conftest only for non-k8s files | v1.20.0 (V) | never generate legacy `ClusterPolicy` |
| Supply chain | GHCR by digest, cosign keyless via GitHub OIDC, SBOM and provenance, Kyverno `ImageValidatingPolicy` | cosign v3.1.6 (V) | no ECR |
| Static gates | helm lint --strict, kubeconform, kube-linter, kyverno test/apply, trivy config/image/fs, promtool | kubeconform v0.8.0, kube-linter v0.8.3, trivy v0.76.2 (V) | |
| AWS layer | EKS via Terraform (community module `?`), managed node groups across three AZs, add-ons VPC CNI, CoreDNS, kube-proxy, EBS CSI; S3, CloudFront, Route53, managed DBs; Kubernetes 1.37 with 1.36 fallback | Terraform 1.17.2, EKS 1.37 (D) | Karpenter excluded (needs SQS and EventBridge) |
| Messaging | in-cluster Kafka (Strimzi) replaces SQS | `?` | follows notification-service#26 |

> Assumption: ingress is Gateway API with Envoy Gateway (not ingress-nginx, which is retired with no further security fixes). Rate limiting stays in the in-house API gateway service, as already decided for notification-service.
>
> Assumption: secrets use Sealed Secrets. It has no external dependency, the sealed output is safe to commit to the environments repo, and the AWS secret services are out of scope. Agents never see raw secrets; RDS and DocumentDB passwords generated by Terraform reach the cluster through a documented human or CI step the plugin never performs.
>
> Assumption: GrowthBook runs as OSS with an in-house guardrail loop (a ramp Job or an Argo AnalysisRun against Prometheus advances one ladder step only while error rate, latency and business guardrails stay green over a soak window, and sets the rule to 0% through the API otherwise). GrowthBook Enterprise is revisited after the first ramp. One instance per environment because OSS has only the Default environment. Cache control max age is tuned down so a rollback propagates in seconds, and flag evaluation fails closed to off.
>
> Assumption: OpenFeature is the application-facing API. Official GrowthBook providers cover Node and web (frontend); Rust and PHP use a thin in-house OpenFeature provider over the GrowthBook SDK or REST payload (community providers `?`). The Node provider needs an explicit `id` attribute besides `targetingKey`, else percentage rollouts silently return the default. Flags are evaluated at the gateway where possible.
>
> Assumption: GrowthBook MongoDB is an in-cluster replica set on EBS for local and test, and managed DocumentDB for prod (DocumentDB is a managed database and is on the AWS allowlist).
>
> Assumption: Redis runs in-cluster (ElastiCache is not allowed). SQS is replaced by in-cluster Kafka via Strimzi. SES is replaced for local and test by an in-cluster SMTP sink; the production mail provider is a product-owner decision the plugin treats as an SMTP DSN dependency and never chooses.
>
> Assumption: VPC, subnets, NAT, IAM roles (IRSA or Pod Identity), KMS for EKS/EBS encryption, the NLB created by a `Service type=LoadBalancer`, EBS volumes and EKS managed node groups are implicit parts of "the EKS cluster itself" and are not separate service choices. No other AWS service is proposed. The existing governance services in `bootstrap-infrastructure` (budgets, cost anomaly, Config, CloudTrail, SNS, Well-Architected evidence) are legacy and are neither extended nor removed by this plugin; their fate is a separate decision.
>
> Assumption: promotion is by PR bump with one owner per PR kind (round 2, ADR-34): CI opens the environments-repo PR that sets image digest and tag in test values and, after analysis and soak, the promote PR that copies the digest to prod, each with a `Service-PR:` trailer; the agent opens only values and Application PRs and never a digest; every environments PR carries the FR/NFR gate and the static gates as required checks; the org GitHub App merges after them. Kargo is deferred.

### Scale selection signals (BMAD delivery scale)

The orchestrator computes the scale in `do-sdlc-plan` from measurable signals gathered by `scripts/scale_select.py` (new) and records signals, scale and reason in the state comment, the bundle and the result record.

| Signal | Measure |
|---|---|
| S1 services touched | count of distinct service charts or repos in the diff plan |
| S2 DB migration | any migration file or schema change planned |
| S3 contract change | platform contract, REST, GraphQL or event schema changes |
| S4 AWS layer or IAM | any Terraform or Pulumi path, IAM policy |
| S5 protected path | policies, secrets, prod values, `protected-config.toml` entries |
| S6 blast radius | library chart or shared platform component versus a single service |
| S7 diff size | planned changed lines |

> Assumption: Quick Flow when S1 <= 1, no S2 to S6 signal and S7 <= 200 lines. Enterprise when any of S4, S5, S6 holds, or S1 >= 3, or S3 is a breaking contract change. BMad Method otherwise. The rule is deterministic, its thresholds live in the profile and may only be tightened, and a human label `scale:<name>` on the issue may raise but never lower the computed scale.

## Platform contract (draft carried into the PRD)

- Stack commands as Make targets wrapping Tilt: `stack-up`, `stack-test`, `stack-logs SERVICE=<name>`, `stack-down`, each with documented exit codes and a JSON summary line.
- Environments `local`, `test`, `prod`; URL pattern `<service>.<env>.<domain>` (local `<service>.localhost`); standard labels `app.kubernetes.io/name`, `vilna.io/env`, `vilna.io/team`, `vilna.io/flag-set`.
- Metrics `http_server_requests_total{service,env,status}`, `http_server_request_duration_seconds` (histogram), restarts from kube-state-metrics, all labelled `service` and `env`; no per-user labels. Logs are JSON with `service`, `env`, `trace_id`, `request_id`.
- Rollout name equals the service name; AnalysisTemplates `error-rate`, `latency-p95`, `restarts`; flag keys `<service>.<feature>` in kebab-case, default off.

## Zero-downtime patterns

At least two replicas, PDB, zone topology spread, readiness and startup probes, `preStop` sleep with `terminationGracePeriodSeconds` longer than the drain and a matching NLB deregistration delay, HPA. Database changes are expand, migrate, contract; expand runs as an Argo CD PreSync hook Job, contract ships in a later release after N-1 is gone. API and event contracts stay N/N-1 compatible during canary. Every new behaviour is behind a flag that defaults off; infra changes ship by canary; feature exposure follows the ladder QA cohort, 1%, 5%, 25%, 50% A/B, 100% with guardrails.

Service-specific hazards the plan and review lenses must cover: notification-service has exactly one Kafka partition by design and long-lived SSE streams (connection-drain budget); PHP workers run under supervisord with `--time-limit=3600` (drain design); Mongo has no migration tooling (Mongo mode); the Rust drain exists but there is no `preStop`, PDB or termination grace configuration yet.

## Safety model

- The only write path to test and prod is git (a PR on the environments repository merged by an org GitHub App after required checks) plus the GrowthBook API.
- Agents hold a read-only kubeconfig for test and prod; kubectl write verbs, `argocd app sync`, `helm install|upgrade|uninstall` and `terraform apply` against those contexts are denied by the allowlist in `devops.py`. Local k3d is fully writable.
- Agents open PRs but never merge them (including environments-repo PRs); protected configuration changes escalate to a maintainer with an approval label.
- GrowthBook API calls use a scoped secret key; writes that return `202` or `gates` are blockers; `ignoreWarnings` and `skipChecklist` are never passed; flags are created with every environment disabled.

## Risks

| Risk | Mitigation |
|---|---|
| GrowthBook OSS lacks safe rollouts | in-house guardrail loop; revisit Enterprise |
| Rollouts Gateway API plugin is alpha | pin versions, contract tests of CRD skew, fallback to Rollouts basic canary without traffic routing |
| Kyverno admission on the critical path | HA, exclusions for system namespaces, Audit then Enforce |
| Library chart blast radius | render every consumer in CI, canary chart upgrades |
| Low traffic gives weak analysis signal | `min-traffic` guard; no data is inconclusive, never success |
| Mixed-version schema bugs | contract tests against the previous release image, expand/contract discipline |
| Local stack drifts from EKS | same Gateway controller and charts locally; slim observability profile |
| k3d on CI runners (Rust build time, RAM) | cargo-chef or sccache layers; resource budget NFR |
| Sealing key loss | off-cluster backup and restore drill |
| Stale version pins | `pin-versions` step; records resolved versions |
| Agents lacking cluster write access cannot self-heal prod | by design; incident response uses the flag kill-switch and a GitOps revert PR |
| Plugin rewrite invalidates old test evidence | re-baseline inventory, keep honesty rules |

## Conflicts between sources and their resolution

- **Pulumi.** The target-stack report recommended dropping Pulumi. The infrastructure survey found every AWS repo is Pulumi with a policy pack and a governance stack, and the plugin-inventory report recommended maintain-only. Resolved in A1.
- **QA model.** A stored feedback note says Opus for QA; the binding 2026-11-29 requirement says Sonnet for implementation, planning, QA and fixing, Opus for review, the FR/NFR gate and orchestration. The requirement wins.
- **Tracker content.** notification-service#26 already says Strimzi, GHCR, Helm and removal of the AWS load-test runner, and does not name EKS, ECR or CloudFront; bootstrap-infrastructure#307 could not be read in the research session (repo not attached). The re-scope below is therefore specified against the requirement text and must be confirmed against #307's body at implementation.
- **Profile format.** The old plugin uses a JSON profile; siblings use YAML. Resolved in A3.

## Open questions resolved as assumptions

> Assumption (A1, Pulumi): Pulumi support stays in maintain-only mode. The plugin keeps `pulumi` as a discoverable engine and keeps a shrunk `python-pulumi` skill for the four existing Pulumi repos (`infrastructure-template`, `bootstrap-infrastructure`, `user-service-infrastructure`, `api-gateway-infrastructure`): validate, review and read-only preview only, no new Pulumi features, no credentialed preview-grant path beyond what read-only preview needs. Terraform/Terraspace is the default and the only engine for new AWS layers (EKS, S3, CloudFront, Route53, managed DBs). Rationale: switching existing repos would mean rewriting thousands of governed lines outside this phase, while dropping Pulumi support would orphan #307. Revisit when #307 is re-read.
>
> Assumption (A2, local counter authority): the ledger remains the counter authority the requirement asks to reuse, and every ledger update is mirrored into the sibling-style state comment `<!-- do-sdlc-state -->` on the issue, so the team lead reads one format across workers.
>
> Assumption (A3, naming and profile): command prefix stays `do-sdlc` (plugin name `devops-sdlc`, version 0.2.0), because renaming would break installed users for a cosmetic gain. The profile moves to YAML `.claude/devops-sdlc.yml` with `schema_version: 2`, and `do-sdlc-setup` migrates the old JSON profile losslessly.
>
> Assumption (A4, sibling mismatches): the plugin adopts the state comment, the run report, the `status: NOT MET` escalation form and the `result: SUCCESS | ESCALATED` vocabulary; PASSED/FAILED/SKIPPED/BLOCKED survive only as internal ledger stage states and map to PASS/ESCALATED in outward artifacts.
>
> Assumption (A5, worker handshake): the team lead dispatches a worker by issue URL; the worker returns the machine-readable result record (schema in the PRD). No other channel is defined in this phase.
>
> Assumption (A6, platform repos): charts, the `environments` repository, the platform Tiltfile repository and GrowthBook deployment manifests are built in phases 2 and 3, not here. This phase ships the plugin, the contract definitions, the skills and the gates that later phases use. Contract commands are specified so they can be implemented without changing the plugin.
>
> Assumption (A7, Kubernetes versions): EKS Kubernetes 1.37 (standard support to 2027-12-01), falling back to 1.36 if add-ons or the Rollouts plugin lag; local k3s image pinned to the same minor.
>
> Assumption (A8, nodes): managed node groups count as part of the EKS cluster itself.
>
> Assumption (A9, kubeconform and policy source of truth): Kyverno CEL policies live in one directory consumed by both CI and the cluster; conftest covers only non-Kubernetes files.

## Re-scope note: notification-service #26 and bootstrap-infrastructure #307

Both tracking issues assume the older AWS layout (EKS, ECR, CloudFront). They must be re-scoped to this design. The plugin's `do-sdlc-issue` re-scope mode appends one managed comment to each and does not rewrite the original body.

Re-scope content (common to both):

- Remove ECR; images go to GHCR by digest, signed with cosign keyless, with SBOM and provenance. No other AWS service is added.
- Keep from AWS only the EKS cluster (with managed node groups, VPC, IAM, KMS, a Network Load Balancer and EBS as implicit dependencies), S3, CloudFront, Route53 and managed databases. No Application load balancer. ACM would be a sixth AWS service and is not proposed; the CloudFront certificate source is an open product-owner decision (Assumption A12 of `prd.md`): the IAM certificate store or the default CloudFront domain, with the default domain as the interim default.
- Add in-cluster work: Argo CD with the `environments` repository, Argo Rollouts canary with AnalysisTemplates and automatic rollback, GrowthBook with OpenFeature, kube-prometheus-stack, Loki, Tempo, OTel and Grafana, Envoy Gateway and cert-manager, Sealed Secrets, Kyverno.
- Add the environments repository and the k3d + Tilt local stack as deliverables; phase 2 (local) is not blocked by AWS, phase 3 needs the Terraform layer.
- Split by roadmap phase and add the dependency on api-gateway-service#17 for the first full-stack E2E.
- State the scope of the full-stack gate: `make stack-test` binds the repositories this plugin governs; the php, rust and react sibling plugins adopt it as a required gate in roadmap phase 0 or phase 4 (Assumption A13 of `prd.md`).

Specific to notification-service #26: it already names Strimzi Kafka, GHCR signed images, a Helm chart, HPA, ServiceMonitor and removal of the AWS load-test runner, so the delta is GitOps, Rollouts, GrowthBook/OpenFeature, in-cluster observability, local stack, cosign verification and the standard metric names (the service has no Prometheus or OTel yet, tracker #21). Rate limiting remains the API gateway's job. The single-partition Kafka topic and SSE streams need explicit drain and replica notes.

Specific to bootstrap-infrastructure #307: per the description in #26 it covers the shared Kubernetes cluster, Strimzi Kafka, topics with ACLs and the notification-service deployment, and it is a Pulumi repository. The re-scope must state which parts remain Pulumi (existing state, KMS, OIDC, governance; A1) and that new EKS, S3, CloudFront, Route53 and managed-DB definitions are Terraform. The body of #307 was not readable during research, so its exact checklist must be re-read when access is granted.

## Notes for the main session (new facts, not saved)

- Learned from repository files, not from memory: every existing VilnaCRM AWS repo is Pulumi; notification-service#26 already targets Strimzi, GHCR and Helm; bootstrap-infrastructure#307 was unreadable in the research session; `infrastructure-implementer` is currently `model: opus`.
- Memory index lines used: the k8s/no-AWS and rate-limiting note, the re-scope intent, the auto-answer feedback (all open questions above were answered with the recommended option), and the model-routing note (its Opus-for-QA wording conflicts with the binding requirement; the requirement was followed).

> Assumption (A12 note, open product-owner decision): a CloudFront custom domain needs a viewer certificate and ACM would be a sixth AWS service beyond the product owner's list, so ACM is blocked by default. The options are the IAM server certificate store (`viewer_certificate.iam_certificate_id`, IAM being inside the allowlist), the default CloudFront domain (the interim default) or ACM with a recorded approval, which a maintainer enables through the protected profile entry `aws_scope.extra_allow`. The re-scope comments on notification-service#26 and bootstrap-infrastructure#307 do not name ACM.
>
> Assumption (A10, to verify): the claim that GrowthBook OSS has one environment per instance decides the one-instance-per-environment topology and is unverified; it is checked against the pinned GrowthBook version at implementation time, and the single-instance multi-environment topology is the alternative if the claim is false.
