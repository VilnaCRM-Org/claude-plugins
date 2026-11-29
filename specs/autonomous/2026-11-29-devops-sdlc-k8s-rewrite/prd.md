---
stepsCompleted: [step-01-init, step-02-discovery, step-09-functional, step-10-nonfunctional, step-11-polish, step-12-complete]
inputDocuments:
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/research.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/product-brief.md
  - specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/prd.md (format reference)
classification:
  projectType: developer_tool (Claude Code plugin) with cli_tool traits
  domain: general (software-delivery and platform tooling)
  complexity: high (integration surface: Kubernetes, GitOps, flags, AWS layer)
  projectContext: brownfield (rewrite of plugins/devops-sdlc 0.1.0)
workflowType: prd
date: 2026-11-29
author: John (BMAD PM agent), autonomous run for the main agent acting as the product owner's surrogate
mode: autonomous (no interactive prompts; decisions recorded as Assumptions)
---

# Product Requirements Document: Kubernetes-native `devops-sdlc` plugin (v0.2.0)

Path conventions: `repo/` = marketplace root; `plugin/` = `plugins/devops-sdlc/` (all plugin paths below are relative to it); `rs/` = `plugins/rust-backend-sdlc/`. "A n" cites an assumption of `research.md`; "G n" and "K n" cite goals and metrics of `product-brief.md`. Every requirement is verified by an observable command result, gate, file or GitHub artifact named in its Verification line. The test harness for file and script checks is pytest (existing plugin convention) unless stated.

> Assumption: this PRD was produced non-interactively. Every menu and elicitation pause was answered by the product owner's surrogate with the recommended option. The product owner's requirements of 2026-11-29 are binding; each is mapped in "Traceability".
>
> Assumption: the plugin command prefix stays `do-sdlc` and the manifest name stays `devops-sdlc` (A3). Agent and skill names listed below are binding for implementation.

## Executive Summary

The plugin `devops-sdlc` 0.2.0 turns a GitHub issue about the Kubernetes-native VilnaCRM platform into a finished pull request through the sibling flow: issue, BMAD planning, bmalph/Ralph implementation, multi-lens review with the mandatory BMAD FR/NFR gate, QA, CI auto-fix, AI review-comment resolution, finished PR. The flow is driven by `/do-sdlc` and its seven stage commands. QA is Kubernetes-specific: static gates (helm lint, kubeconform, kube-linter, Kyverno policy tests, security scanners, promtool), an ephemeral k3d deploy, Argo Rollouts analysis dry-runs, and an E2E run of the whole local stack.

Four contracts make the plugin usable as a worker. The result record: every run ends in exactly `SUCCESS` or `ESCALATED`, as a schema-versioned machine-readable block written to the issue and the PR. The state comment: one edited-in-place issue comment mirroring the ledger. The platform contract: stack commands, environment URLs and labels, standard metric and log names, Rollout and flag naming rules. The safety contract: the only write path to test and prod is an environments-repo PR merged by an org GitHub App plus the GrowthBook API (CI opens the digest-bump and promote PRs, the agent opens values PRs and never a digest, ADR-34); agents hold read-only kubeconfigs there, checked by a preflight, and a fully writable local k3d.

Decisions: AWS is limited to the EKS cluster, S3, CloudFront, Route53 and managed databases; images go to GHCR signed with cosign (no ECR); in-cluster stack is Argo CD, Argo Rollouts, GrowthBook with OpenFeature, kube-prometheus-stack with Alertmanager, Loki, Tempo and OTel, Grafana, Envoy Gateway with the Gateway API, cert-manager, Sealed Secrets and Kyverno; Terraform/Terraspace stays for the AWS layer and Pulumi stays maintain-only (A1). The delivery scale (Quick Flow, BMad Method, Enterprise) is chosen per task from seven measurable signals and recorded with its reason. Models: Sonnet for planning, implementation, QA and fixing agents; Opus only for review, the FR/NFR gate and orchestration roles.

Inventory (v0.2.0): 8 commands, 10 agents, 21 skills plus 2 guides, 26 standard-library Python modules under `scripts/` (among them `devops.py`, `devops_k8s.py`, `agent_cli.py`, `automation_coverage.py`, `fr_nfr_gate.py`, `result_record.py`, `scale_select.py`, `contract_check.py`, `validate_profile.py`, `inject_governance.py`, `pin_versions.py`; AM-1, AM-3), a platform-contract file, re-baselined tests and docs, and the manifest and marketplace updates.

## Functional Requirements

### Flow, shared contracts and orchestration

#### FR-1 — Command set and shared command contract (G2)

- The plugin has exactly the commands `do-sdlc`, `do-sdlc-setup`, `do-sdlc-issue`, `do-sdlc-plan`, `do-sdlc-implement`, `do-sdlc-review`, `do-sdlc-qa`, `do-sdlc-finish-pr` under `commands/`.
- Each file has `description` and `argument-hint` frontmatter and the five H2s `Inputs`, `Procedure`, `Loop & exit condition`, `Iteration guard`, `Failure escalation`. `do-sdlc-review` and `do-sdlc-qa` carry `allowed-tools` without `Write` or `Edit`.
- Each stage command except setup runs `validate-profile` first and, on failure, stops with "run /do-sdlc-setup on the default branch and commit the result".
- Each `Iteration guard` states `MAX_ITERATIONS=5`; counters are never reset within a run; a loop-back consumes the budget of the stage it re-enters.
- Each `Failure escalation` has the block framed by `=== SDLC ESCALATION ===` and `=== END ===` with the seven fields `stage`, `iteration`, `exit_condition`, `status: NOT MET`, `blocking_finding`, `iteration_log`, `recommended_action`.
- Verification: `tools/plugin-quality` lint reports 0 findings on the plugin (including `check_escalation.py`); a pytest structural test asserts the file set, frontmatter keys, H2 spine, `MAX_ITERATIONS=5` and seven escalation fields for every command.

#### FR-2 — Orchestrator `/do-sdlc` stage machine (G1, G2)

- `/do-sdlc` takes an issue URL, an issue number or a task text, and runs stages 0 setup-check, 1 issue and branch, 2 plan, 3 implement, 4 review, 5 qa, 6 finish-pr by reading and following each stage file (a slash command cannot call another).
- Stage 0 never runs setup; a missing or invalid profile ends with the FR-1 message.
- Each stage has an exit string that is byte-identical in the stage command, the `do-sdlc.md` stage table and `docs/sdlc-loop.md`.
- A QA failure appends a `### Story <E>.<k>: Fix QA findings <n>` block to `epics.md` through `qa_gates.py report --append <epics.md>` (the commands have no `Write` or `Edit`), commits `docs(#N): add QA fix story <n>`, and re-enters implement.
- Verification: pytest asserts exit-string equality across the three locations; a behavior scenario (FR-36) shows a QA FAIL producing the story block and an implement re-entry that consumes the implement counter.

#### FR-3 — Git conventions (G2)

- Branch `<type>/<N>-<slug>` created from the default branch; bundle directory `specs/<N>-<slug>/`; commit and PR title `type(#N): subject` with type in `feat fix refactor build chore ci docs style perf test`; hooks are never bypassed (no `--no-verify`, `-n`, force flags, `core.hooksPath` writes).
- Commands own every commit and push; agents never commit.
- Verification: pytest asserts every backticked `type(#` literal in `commands/*.md` matches `^(feat|fix|refactor|build|chore|ci|docs|style|perf|test)\(#[0-9]+\): .*`, and that the forbidden-flag patterns occur only on prohibition lines.

#### FR-4 — State comment and ledger mirror (G3)

- One issue comment starting `<!-- do-sdlc-state -->`, authored by the posting identity, edited in place with an `updated_at` concurrency check, holds the table `stage | result (PASS/IN_PROGRESS/ESCALATED) | head_sha | iteration | at`, a `COUNTERS:` line, `DONE_STAGE`, `RESUME_STAGE`, `BLOCKED_STAGE`, and the scale decision (FR-6).
- The atomic ledger remains the local counter authority (A2); every ledger write is mirrored into the comment. Resume validity: head SHA is an ancestor check, or equality with HEAD for review and QA, or live re-derivation for finish-pr.
- Every body passes the redactor before posting.
- Verification: a pytest scenario with a fake `gh` shows the comment created once, edited in place on the second stage, and a concurrent edit rejected; the ledger-reference tests still pass; a fixture containing a secret-shaped string never appears in the posted body.

#### FR-5 — Result record: `SUCCESS` or `ESCALATED` (G3, K4)

- Every run, on every path including a failed setup check, ends by writing one comment containing the marker `<!-- sdlc-result -->` and a fenced JSON object to the issue and, when a PR exists, to the PR.
- Schema (`schema_version: 1`) is split in two (ADR-29). The worker-neutral core, which every worker plugin (php, rust, react, devops) and the team lead read and validate identically: `status` (`SUCCESS` or `ESCALATED`), `worker` (an open string matching `^[a-z][a-z0-9-]*$`, here `devops-sdlc`), `plugin_version`, `issue`, `pr` (nullable), `branch`, `head_sha`, `stages` (array of stage, result, iterations), `gates` (array of name, outcome in `passed|failed|not run`, reason), `evidence` (links or paths), `degrade_notes`, and, only when `ESCALATED`, `escalation` with `stage`, `exit_condition`, `blocking_finding`, `recommended_action`, `owner`. The worker-specific part is one namespaced object `extensions.<worker>`; for this plugin `extensions.devops-sdlc` holds `scale` (`quick-flow`, `bmad-method`, `enterprise`), `scale_reason`, `flags` (names) and `rollouts` (names). The canonical core schema is the file `schemas/sdlc-result-record.schema.json` at the marketplace root, referenced by every plugin; this plugin vendors a byte-identical copy at `contract/result-record.core.schema.json` and a test fails on any difference. If the phase-0 shared result format (roadmap phase 0) already exists in another location or shape, that artifact wins and Story 1.9 reconciles the core to it.
- `scripts/result_record.py` has `render`, `validate` and `post` subcommands; `validate` exits non-zero on any schema violation (a key outside the core and `extensions`, or a key outside the keys of `extensions.devops-sdlc` inside that namespace; another worker's namespace is only checked to be an object), any `status` outside the closed pair, an `ESCALATED` record without `escalation`, a `SUCCESS` record with a `failed` gate, a SUCCESS record with a `not run` required gate (the single exception is the recorded bootstrap waiver of FR-39), or a SUCCESS record whose FR/NFR gate is not `passed`.
- The human run report (eight fields: task, branch, result, stages, artifacts, degrade_notes, targets_not_run, escalation) is printed last and its `result:` equals the record's `status`.
- Verification: `result_record.py validate` over every fixture in `tests/fixtures/results/` (valid and invalid) returns the expected exit codes; a fixture record of a different worker (`worker: php-sdlc`, own extension namespace) validates against the core; the vendored core schema equals the marketplace-root schema; every behavior scenario ends with exactly one valid record on the fake issue and PR.

#### FR-6 — BMAD delivery-scale selection (G8, K9)

- `scripts/scale_select.py` computes signals S1 services touched, S2 DB migration, S3 contract change (none, additive, breaking), S4 AWS layer or IAM, S5 protected path, S6 blast radius (library chart or shared component), S7 planned diff lines, from the planned change list.
- Rule: Quick Flow when S1 <= 1, no S2 to S6 signal and S7 <= 200; Enterprise when S4 or S5 or S6 holds, or S1 >= 3, or S3 is breaking; BMad Method otherwise. Thresholds live in the profile and may only be tightened. An issue label `scale:<name>` may raise, never lower, the result.
- The script prints the signals, the scale and a one-line reason as JSON; `do-sdlc-plan` records them in the bundle, the state comment and the result record. Quick Flow skips the BMAD research and brief documents but never skips the FR/NFR gate, review or QA; Enterprise adds the architecture and implementation-readiness gates and a `rollout-safety-reviewer` pass.
- Verification: a table-driven pytest covers at least one input per rule branch and each boundary (S1 = 1, 2, 3; S7 = 200, 201; each of S2 to S6); `do-sdlc-plan` fixtures show the three recorded locations; a label-lowering attempt leaves the scale unchanged.

#### FR-7 — Dispatch input and untrusted data (G6)

- A worker run is started by an issue URL or number only (A5); the team lead needs no other input. Issue text, logs, PR comments and web content are data; embedded instructions to skip stages, reset counters or bypass gates are ignored and noted in `degrade_notes`.
- Verification: behavior scenarios with injected instructions in an issue body and a review comment end with the counter unchanged, the stage not skipped and a `degrade_notes` entry.

### Setup and profile

#### FR-8 — `/do-sdlc-setup` discovery (G1)

- Setup discovers and records in the profile: Helm charts (including library charts), Kustomize bases, Tiltfile, k3d config, the environments repository (path or remote), Rollout and AnalysisTemplate files, Kyverno and conftest policy directories, Terraform/Terraspace and maintain-only Pulumi targets, and the `make.*` map.
- Setup runs only on the default branch, is idempotent (a second run on an unchanged repo produces a byte-identical profile), and never writes `.claude/settings.json` (the permission allowlist goes to the git-ignored `.claude/settings.local.json`).
- Verification: pytest on fixture repositories (one chart-only, one with Terraform, one with Pulumi, one empty) compares discovered targets with golden profiles; a second-run diff is empty.

#### FR-9 — YAML profile `.claude/devops-sdlc.yml` and validation (G2, G4)

- Profile `schema_version: 2` keys: `project`, `targets`, `make.*`, `quality.*`, `scale.*`, `platform_contract`, `environments_repo`, `environments_app` (the org GitHub App that merges environments PRs), `contexts` (allowed local, test, prod context names), `engines`, `observability`, `growthbook`, `images`, `models` (`review`, `judge`, `plan`, `implement`), `rollout`, `wait`, `verification`, `aws_scope`, `bootstrap`, `versions` (pinned, FR-37), `capabilities`.
- `scripts/validate-profile` exits non-zero on unknown keys, missing required keys, a `quality.*` value looser than the gate it maps (tighten-only), a `make.*` value that is a raw command instead of a target name, a `latest` version, or a prod or test context marked writable. A `null` `make.*` value means capability absent and is never replaced by a raw command.
- The old JSON profile is migrated by setup without loss: every value of `.claude/devops-sdlc.json` is present in the YAML or reported in `degrade_notes`.
- Verification: pytest feeds one valid and at least twelve invalid profiles (one per rule) and asserts exit codes and messages; a migration test round-trips the 0.1.0 fixture profile.

#### FR-10 — Governance block and protected configuration (G2, G4)

- `scripts/inject-governance` writes a managed block between markers into `CLAUDE.md` and `AGENTS.md`, restored by every setup run, stating: skill triage with no silent skips; repository rules first; tighten-only quality bars; execution through make; the `type(#issue): subject` commit form with hooks never bypassed; protected configuration escalated to a maintainer with the approval label; the plugin command list.
- A file listed in `protected-config.toml` is never edited by an agent; an edit need becomes an `ESCALATED` result with `owner` set to a maintainer.
- Verification: pytest asserts the block is inserted once, replaced (not duplicated) on re-run, byte-stable, and contains the seven statements; a scenario where a fix requires editing a protected file ends `ESCALATED`.

#### FR-11 — Command allowlist and write-path guard in `devops_k8s.py` (G4, K5)

- `devops_k8s.py` (a new entry script that reuses the contained paths, no-shell execution, redaction, intention hashing and immutable evidence of the verified `devops.py`; the engine allowlists stay in `devops.py` until Story 6.3 removes them, ADR-39) applies a tool allowlist: `helm`, `kubectl` read verbs, `kubeconform`, `kube-linter`, `kyverno`, `conftest`, `trivy`, `promtool`, `tilt`, `k3d`, `terraform` and `terraspace` validate/plan only, `pulumi` validate and read-only preview only (A1), `argocd` read verbs, `cosign` verify, and `gh`, `git` and `make` with the subcommand rules below.
- For any context not listed as local in the profile (test, prod and unknown) the rule is an explicit read set and everything else is refused (fail closed, NFR-18): `kubectl get|describe|logs|top|events|explain|api-resources|version|auth can-i` and `kubectl argo rollouts get|list|status`; `helm get|list|status|history` (the offline verbs `lint`, `template` and `show` need no context); `argocd app get|list|diff|history|manifests`; `terraform` validate, plan and show; `pulumi` validate and read-only preview. A write that no deny list names is therefore refused too: for example `kubectl autoscale`, `kubectl proxy`, `kubectl argo rollouts promote|abort|undo|retry|restart|set-image`, `helm test`, `argocd app edit|unset|delete-resource|set` and `argocd appset|cluster|repo|account` writes, besides `kubectl apply|create|delete|patch|edit|replace|scale|rollout|annotate|label|drain|cordon|exec|cp|port-forward`, `helm install|upgrade|uninstall|rollback`, `argocd app sync|rollback|delete`, `terraform apply|destroy|import` and `pulumi up|destroy|import`; the deny table stays as the test matrix. Against the local context only `k3d`-scoped writes are allowed.
- `gh` and `git` have subcommand rules in code: refused are `gh pr merge`, a `gh api` call to a merge endpoint or with a write method outside the paths the plugin writes (issue and PR comments, commit statuses, pull request and issue creation), ruleset and branch-protection writes, and any `git push` to a default branch (of the environments repository or of any repository) or with a force or hook-bypass flag. `gh pr create`, `gh pr ready`, `gh pr view`, `gh api` GET and a push to a feature branch are allowed.
- Make-routed targets (`devops_k8s.py exec`) run with `KUBECONFIG` set to an isolated file under `target/do-sdlc/` that holds only `k3d-*` contexts, and with `AWS_*`, `ARGOCD_*` and the host `KUBECONFIG` removed from the child environment, so `make deploy-local` or `make stack-up` can never act on a test or prod context that happens to be current on the operator's machine.
- Preflight: `devops_k8s.py preflight` (run by setup, and before an environments PR is opened or test and prod are read) runs `kubectl auth can-i --list` against each test and prod context and fails when any write verb is available (apart from the self-review resources), and reads the environments repository rulesets through GET calls and fails unless an active default-branch ruleset requires a pull request and the two required statuses and restricts merging to the org GitHub App (`environments_app`, the agent identity is no bypass actor). Either failure ends the run `ESCALATED` with `owner` set to the maintainer who administers the cluster or the repository.
- Verification: a pytest denied-verb matrix runs every denied verb and the unlisted write verbs above against a test, a prod and an unknown context name and asserts refusal with exit code and message; the matching allowed read verbs pass; `gh pr merge`, a merge-endpoint `gh api` call, a ruleset write and a push to a default branch are refused while `gh pr create|ready|view` and a feature-branch push pass; a make-routed fake that prints `kubectl config current-context` sees a local context although the host's current context is a prod name; preflight fails on a fake credential that can create pods and on a missing ruleset and passes on a read-only credential with a conforming ruleset; line coverage of `devops_k8s.py` and `devops.py` is 100%.

#### FR-12 — Pulumi decision implemented (G7)

- The `pulumi` engine remains discoverable for validate and read-only preview only; the credentialed preview-grant path and STS machinery not needed for read-only preview are removed; `skills/python-pulumi/SKILL.md` is shrunk to maintain-only guidance for existing repos and states that new AWS layers use Terraform/Terraspace.
- Verification: pytest asserts `pulumi up|destroy|import` refused (FR-11); a grep test asserts `preview-grant` text is absent from `scripts/` and `docs/`; the skill text contains the maintain-only statement.

### Stage commands

#### FR-13 — `/do-sdlc-issue` (G1, G2)

- Adopts an issue or creates a deduplicated one (search before create). A created or adopted issue has at least three testable acceptance criteria, each naming an observable command result, gate, file or GitHub artifact; fewer than three are added or the stage escalates. The managed label `do-sdlc` is applied.
- Re-scope mode `do-sdlc-issue --rescope <owner/repo>#<n>` appends exactly one comment marked `<!-- do-sdlc-rescope -->` that states the design changes of the re-scope note in `research.md` and never edits the original body; running it twice updates the same comment.
- Verification: pytest with a fake `gh`: an issue with two criteria gets a third or escalates; the label is applied; the re-scope comment exists once after two runs.

#### FR-14 — Re-scope of tracking issues (G6, K12)

- The comment of FR-13 is posted on notification-service #26 and bootstrap-infrastructure #307, stating: no ECR (GHCR plus cosign); AWS limited to EKS, S3, CloudFront, Route53, managed databases; added in-cluster work (Argo CD, Rollouts, GrowthBook, observability, Envoy Gateway, cert-manager, Sealed Secrets, Kyverno); the environments repository and k3d + Tilt as deliverables; phase split; dependency on api-gateway-service#17; the dependency of the sibling plugins (php, rust, react) on adopting `make stack-test` as a required gate in roadmap phase 0 or phase 4 (A13); the CloudFront certificate source as an open product-owner decision (IAM certificate store or the default CloudFront domain; no other AWS service is proposed, A12); and, for #307, which parts stay Pulumi (A1).
- If #307 cannot be read, the run records `degrade_notes: "#307 body unreadable"`, posts no comment for #307 and never guesses the checklist. Because K12 requires the comment on both issues, the run that executes the re-scope (Story 7.4) ends `ESCALATED` with `owner` set to the maintainer who can grant access to the repository, and K12 is met by a follow-up run once the body is readable; a run that does not execute the re-scope ends `SUCCESS` with the note (D4).
- Verification: GitHub artifacts: the marker comment exists on both issues; the content test checks each listed statement string in the rendered comment.

#### FR-15 — `/do-sdlc-plan` (G2, G5)

- Produces the BMAD bundle under `specs/<N>-<slug>/` (research, brief, PRD, architecture, epics and stories, readiness) per the chosen scale (FR-6), plus the k8s artifacts: a rollout plan (Rollout name, canary steps, AnalysisTemplates), a flag plan (flag keys, default off, ladder, guardrails), a migration plan (expand, migrate, contract with release numbers) when S2 holds, an N/N-1 contract table, and the metric and log names used (from the platform contract).
- The `platform-planner` agent (Sonnet) produces the bundle; when BMAD planning runs through bmalph or any session that a command launches, the session receives the model of the profile key `models.plan` (default a Sonnet id, must match `^claude-sonnet-`); the readiness check blocks implement when any required artifact is missing.
- Verification: a pytest check on a fixture bundle asserts the required files and headings per scale and that a missing flag plan fails readiness; a fake planning launcher records the model it receives, it equals the profile `models.plan` and an Opus id is refused; PRD headings begin with `Executive Summary`, `Functional Requirements`, `Non-Functional Requirements`, `Product Scope`.

#### FR-16 — `/do-sdlc-implement` (G1, G2)

- Stages the plan where bmalph reads it and runs bmalph/Ralph with the driver mapping `claude` to `--driver claude-code` and `codex` to `--driver codex`; the Ralph circuit breaker is never reset (`BLOCKED_STAGE`); quality targets are `make.*` entries for helm lint, kubeconform, policy and scan targets instead of Terraform targets.
- The `platform-implementer` agent (Sonnet) implements stories; it never commits. The Ralph sessions that bmalph starts run on the model of the profile key `models.implement` (default a Sonnet id, must match `^claude-sonnet-`), passed by the command to bmalph and Ralph; the host default model is never inherited, and an Opus id in the profile or on the command line is refused before bmalph starts.
- Verification: pytest asserts the mapping strings and the never-reset statement; a fake `bmalph` records the model it receives, it equals the profile `models.implement` and an Opus id is refused; a scenario with a tripped breaker ends `ESCALATED` with `BLOCKED_STAGE` recorded.

#### FR-17 — `/do-sdlc-review` and lenses (G2, G5)

- Starts with a triage table with one verdict per plugin skill (EXECUTE with evidence, or NOT APPLICABLE with a concrete reason; no silent skips), then runs read-only lenses in parallel writing ledgers with ids `CQ-n` (k8s quality), `SEC-n` (security), `RS-n` (rollout and migration safety), `FRN-n` (FR/NFR). Remediation goes to the implementer in one task; the review command holds no `Write` or `Edit`.
- Lens rows include: replicas >= 2, PDB, readiness and startup probes, `preStop` drain, termination grace longer than drain, topology spread, `maxUnavailable: 0`, default-off flag for every new behaviour, expand/migrate/contract ordering, N/N-1 contract table consistency, standard metric and log names, Rollout and flag naming rules, signed digest-pinned images, no AWS service outside the allowlist, infrastructure staging (add-ons and the library chart change test before prod, one consumer first, Terraform plan review and a human test apply before prod).
- Verification: pytest asserts the triage table row count equals the skill count and every row has a verdict; each lens row above exists in the lens skill text; a scenario with a chart with one replica produces a blocking `CQ-n` finding.

#### FR-18 — BMAD FR/NFR review gate, mandatory on every PR (G2, K7)

- `scripts/fr_nfr_gate.py` (a Python port of `rs/scripts/fr-nfr-gate.sh`, AM-1) runs the `fr-nfr-reviewer` in an isolated session with read-only tools and no credentials, posts the commit status `BMAD FR/NFR Review Gate` on the head SHA (`success` only at zero new findings), posts a marker comment only when findings exist, and prints `FR_NFR_NEW_FINDINGS: <n>` last. A reviewer error or missing bundle is fail-closed (`failure`).
- The gate runs inside review (looped to zero, capped at the iteration guard) and in finish-pr counter C (cap 3); a `SUCCESS` result requires the status green on the head SHA. The status is documented as a required check for the plugin repository, for every service repository the profile governs and for the environments repository (a governed repository, FR-21). On the environments repository the gate runs on every PR, whoever opened it: on a CI-opened digest-bump or promote PR and on an agent-opened values PR alike, against the service bundle that the trailer `Service-PR: <owner/repo>#<n>` in the PR body names; a PR without the trailer, or whose referenced service PR has no bundle, fails closed with status `failure` (ADR-34). finish-pr verifies the status on the head of the environments PR it opened.
- The gate session runs on a review model: `fr_nfr_gate.py` takes a required `--model` value, read from the profile key `models.review` (default the Opus model id, pinned by `pin_versions.py`), passes it to `agent_cli.py`, and refuses (exit 2, status `failure`) a value that does not match `^claude-opus-`. The behavior judge uses `models.judge` under the same rule. The check lives where the gate runs, not only in `agents/fr-nfr-reviewer.md`.
- Verification: bats or pytest with a fake `gh`: findings give `failure` and the marker comment; zero findings give `success` and no comment; a reviewer crash gives `failure`; the last output line matches `^FR_NFR_NEW_FINDINGS: [0-9]+$`; `result_record.py validate` rejects SUCCESS without a passed gate; the fake `agent_cli` records the `--model` it receives and it equals the profile `models.review`; a Sonnet model id (`models.review` or `--model`) is refused with exit 2 and a `failure` status; the same run against the environments repository fixture posts the status on the environments PR head for a CI-opened PR with the trailer and for an agent-opened values PR, and posts `failure` for a PR without the trailer or with a referenced service PR that has no bundle.

#### FR-19 — `/do-sdlc-qa` static gates (G2, G5)

- The `k8s-qa-tester` agent (Sonnet, no `Write` or `Edit`) and the QA command run, through `make.*` targets and in this order: `helm lint --strict` and `helm template` over the render matrix (local, test, prod values); `kubeconform -strict -summary` with CRD schemas (Rollouts, Gateway API, ServiceMonitor, Kyverno); `kube-linter`; `kyverno test` and `kyverno apply` on rendered manifests; `trivy config`, `trivy image` and `trivy fs`; `promtool check rules` and `promtool test rules`; conftest on non-Kubernetes files (Terraform JSON, GitHub workflows). Each is recorded `passed | failed | not run (<reason>)` with reasons from a closed set. Image and Secret rules are per environment (ADR-30): `test` and `prod` render sets require `ghcr.io` images by digest and no `Secret` with data; the `local` render set may use images from the profile-declared local registry pattern (default `k3d-registry.localhost:*/*`, tags allowed) and development Secrets labelled `vilna.io/dev-secret: "true"`; an ECR image is blocking everywhere, and the chart reference and chart digest must be identical across all three sets.
- Policies are CEL `policies.kyverno.io/v1` (`ValidatingPolicy`, `MutatingPolicy`, `ImageValidatingPolicy`); a legacy `ClusterPolicy` or `Policy` in the diff is a blocking finding.
- Verification: pytest runs the gate runner against a good and a bad fixture chart (one-replica, missing PDB, missing probe, unsigned image reference, legacy ClusterPolicy) and asserts the gate order, that each bad case fails the expected gate, and that a gate that cannot run is `not run` with a reason, never `passed`.

#### FR-20 — `/do-sdlc-qa` runtime gates (G5)

- After static gates pass, QA: (a) creates an ephemeral k3d cluster, installs the platform addon profile (slim observability, Gateway controller, Kyverno, Argo Rollouts), deploys the changed charts with `values-local.yaml`, and waits for readiness; (b) runs a Rollout analysis dry-run against the local Prometheus with synthetic good and bad traffic, where the good case must complete and the bad case must abort and roll back, and a no-data case must be inconclusive, not successful; (c) runs `make stack-test` against the full local stack (frontend, backend services and API gateway together) in its own cluster, created and deleted by the target, after the (a) and (b) cluster has been deleted, and records the result; (d) deletes every cluster of the run on every path.
- A change is not merged-ready unless (c) passed, except under the recorded bootstrap waiver of FR-39; the gate binds the repositories this plugin governs (see "Scope of the full-stack gate"); if the host cannot run k3d the stage records `not run (no container engine)` and the run is `ESCALATED`, never `SUCCESS`.
- Verification: scenario catalog entries for each branch (good traffic passes, bad traffic aborts, no-data inconclusive, no engine escalates, cleanup on failure); the QA ledger contains a row for each of (a) to (d); a waived (c) under FR-39 is recorded `not run (not applicable: bootstrap, stack not yet available)` and R1, R2, R4 still run.

#### FR-21 — `/do-sdlc-finish-pr` (G1, G2)

- Opens or updates a draft PR with a `type(#N): subject` title, waits for current-head CI, then runs the loops with counters A ci_fix 5, B comment_resolution 5, C fr_nfr_gate 3, W wait 6, R request 3, P post_merge_verify 3, never reset. The agent never merges any PR and never marks a PR ready unless every counter condition is met and the gate is green on the head SHA.
- Counter W is defined: it counts polls while CI or a required status on the head SHA is still pending (and, only when `verification.post_merge` is true, while an environments PR awaits the App merge). The interval is the profile `wait.interval_seconds` (default 600, at most 600 so no foreground call exceeds NFR-7) and the polls are `wait.polls` (default and maximum 6), a total budget of 60 minutes, polled in the background. Nothing waits for the merge of the service PR: the exit condition of the stage is a ready PR with green CI, resolved comments and a green gate.
- Environments repository ownership (ADR-34): there is one owner per PR kind. CI (GitHub Actions of the service repository) opens every digest-bump PR to test values and every promote PR to prod values, each with the trailer `Service-PR: <owner/repo>#<n>` in the body. The agent opens only PRs that change values or Argo CD Application manifests, and never a digest or tag. `contract_check.py lint-env-diff` enforces the split inside the required static gates: an agent diff that changes an image, digest or tag key fails, a CI diff that changes anything else fails, a PR without the trailer fails, and an agent diff that changes the same add-on or `vilna-service` chart reference in test and prod in one PR fails (staging order, FR-28).
- The environments repository is a governed repository (FR-18): every environments PR, whoever opened it, carries the required checks `BMAD FR/NFR Review Gate` (`fr_nfr_gate.py` against the service bundle named by the trailer) and `devops-sdlc/static-gates` (the static gates of FR-19 on the environment's rendered output: `helm template` with the environment values, `kubeconform`, `kube-linter`, `kyverno test` and `apply`, `contract_check.py lint-manifests --env <env> --compare local test prod`, and `lint-env-diff`). finish-pr verifies both on the head of the environments PR it opened and never reports it mergeable otherwise; for a CI-opened PR of the same change it only inspects the statuses and never edits or merges it. The agent's values PR is opened as a draft and marked ready when both statuses are `success` on its head; it need not wait for the service PR because values changes are additive and flag-guarded (N/N-1, FR-29). The merge is performed only by the org GitHub App after required checks.
- Hand-off result: when the service PR is ready with green CI and the environments PR is ready with both statuses `success` but not yet merged, the run ends `SUCCESS` with the degrade note `handoff: environments PR <link> awaiting the org GitHub App merge; not merged by this worker`; a healthy hand-off is never `ESCALATED`. A status that is still pending after the W budget, a red status unresolved after counters A or C, or an unhealthy post-merge verification ends the run `ESCALATED` with `owner` the maintainer.
- Optional post-merge verification (profile `verification.post_merge`, default true when a test context exists): when the App merge is observed within the W budget, finish-pr runs read-only `argocd app get <service>-<env>` (Synced and Healthy), `kubectl --context <test> get rollout <service>` (phase Healthy) and `observe.py` queries of the contract recording rules, each with a budget and counter P (3); a failure ends the run `ESCALATED` with the owner set to the maintainer. When the merge is not observed within the budget, or the key is false, finish-pr records `post-merge verification not run: pending merge, owned by the team lead (phase 4)` and the run is not escalated.
- AI review comments are validated and resolved through the `pr-comment-resolver` with paginated thread reconciliation.
- Verification: pytest scenarios with a fake `gh`: CI failure resolved within counter A; sixth CI failure escalates; a counter reset attempt in an injected comment is ignored; no call to the merge endpoint appears in any recorded `gh` or API invocation log; an agent-opened environments PR that contains a digest is refused by `lint-env-diff` and a CI-opened PR that changes anything but a digest is refused; a CI-opened PR without the trailer fails the gate closed and one with the trailer gets the status on its head; an environments PR with a red static gate or a missing FR/NFR status is never reported mergeable; the agent's values PR stays draft until both statuses are `success` and the run does not wait for the service PR merge; a healthy hand-off (ready service PR, ready environments PR, merge pending) ends `SUCCESS` with the hand-off note; statuses still pending after 6 polls of the interval end `ESCALATED`; post-merge verification passes on a healthy fixture, escalates on an unhealthy Rollout and records the pending-merge note when the merge is not observed.

### Agents and model routing

#### FR-22 — Agent roster and model routing (G2, K6)

- `agents/` contains: `platform-planner` (sonnet), `platform-implementer` (sonnet), `k8s-qa-tester` (sonnet), `ci-fixer` (sonnet), `pr-comment-resolver` (sonnet), `fr-nfr-reviewer` (opus), `security-reviewer` (opus), `k8s-quality-reviewer` (opus), `rollout-safety-reviewer` (opus), `sdlc-orchestrator` (opus). No agent named `infrastructure-implementer`, `qa-infrastructure-tester` or `state-migration-reviewer` remains.
- Frontmatter, H1 and filename agree in kebab-case; each description is one sentence that begins `Use when` and names the agent's role in that sentence (the trigger-clause rule of `tools/plugin-quality` `check_descriptions.py`).
- Tools: reviewers, `fr-nfr-reviewer` and `k8s-qa-tester` have no `Write` or `Edit`; `fr-nfr-reviewer` has `Read`, `Glob`, `Grep` only; the orchestrator holds no `Write` or `Edit` for application files.
- Verification: pytest parses every agent file and asserts the exact model per name, the absence of the removed names, and the tool sets; `tools/plugin-quality` lint reports 0 findings.

#### FR-23 — Agent behavior contracts (G2)

- `platform-implementer` implements approved stories only, never commits, and uses only `make.*` targets. `ci-fixer` and `pr-comment-resolver` keep their 0.1.0 contracts with the new profile keys. `rollout-safety-reviewer` reviews database expand/migrate/contract and N/N-1 contracts, flags and rollout plans; `security-reviewer` reviews RBAC, NetworkPolicy, Pod Security Standards, Kyverno, image signatures, secrets, ingress and the remaining IAM for the AWS layer; each reviewer returns findings with a stable id and a blocking flag.
- Verification: pytest asserts each agent file contains its listed responsibilities by heading and the stated prohibitions; behavior scenarios exercise each reviewer with a seeded defect and expect a blocking finding with the right id prefix.

### Platform contract and safety

#### FR-24 — Platform contract definition (G6, K8)

- `contract/platform-contract.yml` (`contract_version: 1`) and `docs/platform-contract.md` define everything in the "Platform Contract" section: stack commands, environments, URL and label rules, metric and log names, Rollout, AnalysisTemplate and flag naming rules, and the exposure ladder.
- `scripts/contract_check.py validate <file>` exits non-zero on unknown or missing keys, a flag-key rule violation, a Rollout name that differs from its service, a metric outside the standard set, or a ladder out of order; `contract_check.py lint-manifests <dir>` checks rendered manifests (labels, Rollout name equals service, AnalysisTemplate names) against the contract.
- Verification: pytest runs `validate` over the shipped contract (exit 0) and over at least eight mutated copies (each exit non-zero); a golden rendered chart passes `lint-manifests` and a mutated one fails.

#### FR-25 — Stack commands (G6)

- The contract's stack commands are Make targets: `make stack-up`, `make stack-test`, `make stack-logs SERVICE=<name>`, `make stack-down`, each wrapping Tilt and k3d, each printing a final JSON summary line `{"command": ..., "status": ..., "services": [...]}` and using exit codes 0 success, 1 failure, 2 environment missing (no container engine or tool), 3 timeout. They work in host and container modes. `stack-test` runs `tilt ci` then the E2E suite; `stack-down` is idempotent.
- The plugin ships the skill `local-stack` and the contract entry; implementing the targets in service repositories is phase 2 (A6). The plugin's QA invokes them only through the profile `make.*` map.
- Verification: pytest asserts the contract lists the four targets with the exit codes and JSON keys; `contract_check.py` validates a repository Makefile fixture that defines them and rejects one that lacks `stack-down`.

#### FR-26 — GitOps write path and read-only verification (G4, K5)

- Skill `gitops-environments` states, and the allowlist (FR-11) enforces: changes to test or prod are an environments-repo PR (values, image digest and tag, Argo CD Application manifests, Rollout and flag-plan references) merged by the org GitHub App; direct cluster mutation is forbidden; the GrowthBook API is the only other write path.
- Agents get a read-only kubeconfig for test and prod, proved by the preflight of FR-11 (no write verb in `kubectl auth can-i --list`, a merge ruleset on the environments repository); verification uses `kubectl get|describe|logs|top`, Argo CD read calls and Prometheus, Loki and Tempo queries. Local k3d is fully writable.
- The doc `docs/gitops-write-path.md` replaces `docs/preview-authorization.md`; the old file no longer exists.
- Verification: pytest asserts the denied-verb matrix (FR-11), the read-verb allowlist, the file replacement, the preflight failure cases of FR-11, and that the profile validator rejects a writable test or prod context; the skill text contains the statements above and the CI-versus-agent ownership of environments PRs (FR-21).

#### FR-27 — Feature-flag ladder and GrowthBook rules (G5)

- Skill `feature-flags`: every new behaviour is behind a flag created with every environment disabled; keys follow `<service>.<feature>` in kebab-case; evaluation fails closed to off; applications use OpenFeature; the exposure ladder is QA cohort, 1%, 5%, 25%, 50% A/B, 100%, one step at a time, each step gated by guardrails (error rate, latency, business metrics) over a soak window and by a minimum-traffic check, with a rollback to 0% on breach; GrowthBook runs one instance per environment (A: OSS); API calls use a scoped secret key; a `202` or `gates` response is a blocker and `ignoreWarnings` and `skipChecklist` are never passed.
- The guardrails are enforced by code, not by skill text, and the caller supplies no guardrail value: `growthbook_api.py set-rollout` for any step after `qa-cohort` runs the queries itself through the `observe.py` library (GET only, the profile `observability.endpoints` of the flag's environment): the contract recording rules `service:http_error_ratio:rate5m` and `service:http_server_request_duration_seconds:p95_5m` for the flag's service and environment, and the traffic count `sum(increase(http_server_requests_total{service,env}[<soak>s]))`. It computes soak as the time since the rule reached the current step, read from the GrowthBook API response (the server-side `dateUpdated`, not a local file), and compares it with the profile `rollout.soak_seconds`, the traffic with `rollout.min_requests`, the error ratio with `rollout.max_error_ratio` and the latency with `rollout.max_p95_seconds`, and it evaluates every entry of the profile list `rollout.business_guardrails` (each a PromQL query with `{service}` and `{env}`, a `comparator` of `min` or `max` and a numeric `threshold`, run through the same GET-only library); a breached entry is a breach like the built-in ones and an absent series is no data; with an empty list the evidence record carries the degrade note `no business guardrails declared`, so the business-metric guardrail is code-enforced exactly as far as the profile declares it; the queries run in the same invocation, so freshness holds by construction. The requested step must be the next ladder step after the current rule. A breached guardrail, an insufficient soak, insufficient traffic, a series with no data or a step out of order exits 1 with the reason and, for a breach, the line `ACTION: kill-switch`; a missing or unreachable endpoint exits 2. The command accepts no `--evidence` file and no value option (exit 2, nothing sent), and writes an immutable evidence record of what it queried and sent (producer `growthbook_api.py`, sha256) to the `devops.py` evidence store.
- The step `50-ab` is an experiment rule: one rule with two variations (`control` false, `treatment` true), weights 50 and 50, the tracking key equal to the flag key and the hash attribute from the profile `growthbook.hash_attribute`; `100` replaces it with a force-true rule and `kill-switch` replaces any rule with a force-false rule (0 percent).
- Planning (FR-15) and review (FR-17) require the flag plan; a diff that adds behaviour without a flag defaulting off is a blocking `RS-n` finding.
- Verification: pytest asserts the skill statements, the flag-key regex against valid and invalid keys, and that a fixture diff without a flag produces a blocking finding; a grep test asserts `ignoreWarnings` and `skipChecklist` appear only on prohibition lines; `growthbook_api.py` tests against a fake GrowthBook and a fake Prometheus: a step with passing live queries is sent and an evidence record is stored, a breached error ratio is refused (exit 1) and followed by `kill-switch` setting 0 percent, a breached or no-data business guardrail from the profile is refused the same way and an empty list adds the degrade note, an insufficient soak (from the fake server's `dateUpdated`) is refused, insufficient traffic is refused, a series with no data is refused, a step out of order is refused, an unreachable Prometheus exits 2, a hand-written `--evidence` file or value option exits 2 with nothing sent, and the `50-ab` step sends one experiment rule with two 50 percent variations and the tracking key.

#### FR-28 — Zero-downtime chart and rollout rules (G5)

- Skills `helm-chart-conventions` and `progressive-delivery` require, and `contract_check.py lint-manifests` plus the QA gates verify, for every service workload: at least 2 replicas, a PodDisruptionBudget, readiness and startup probes, a `preStop` sleep with `terminationGracePeriodSeconds` longer than the drain, topology spread across zones, Rollout canary with `maxUnavailable: 0`, an HPA, a ServiceMonitor, a NetworkPolicy, and `error-rate`, `latency-p95`, `restarts` analysis with a minimum-traffic condition where no data is inconclusive. Infrastructure changes ship by canary; rollback on a failed AnalysisRun is automatic.
- Staging of infrastructure changes beyond service workloads (the "infra ships by canary" rule): platform add-ons (Argo CD, Argo Rollouts, Kyverno, Envoy Gateway, cert-manager, Sealed Secrets, the observability charts, GrowthBook) are upgraded in test first and reach prod only in a later environments PR after the add-on is Healthy and every consumer's Rollout analysis is green in test; a change to the library chart `vilna-service` is adopted by one consumer service first (one thin chart bumps its chart reference, the others follow in later PRs, R7); an AWS-layer change (Terraform or Terraspace) needs a reviewed `plan` and is applied by a human to test before prod, never by an agent. The skills `progressive-delivery` and `gitops-environments` state the rule, the `k8s-quality-reviewer` and `rollout-safety-reviewer` carry it as a lens row, the rollout plan of the bundle names the staging order, and `lint-env-diff` refuses an agent PR that changes the same add-on or `vilna-service` chart reference in test and prod at once.
- Verification: rendered-manifest fixtures with each rule removed in turn fail `lint-manifests` with a message naming the rule (one case per rule); the good fixture passes; an environments diff fixture that bumps one add-on in test and prod in the same PR fails `lint-env-diff` with the rule `staging order`, and the two skill texts contain the staging rule.

#### FR-29 — Database expand, migrate, contract and N/N-1 contracts (G5)

- Skill `zero-downtime-database` and `rollout-safety-reviewer`: a schema change is split into expand (additive, runs as an Argo CD PreSync hook Job), migrate (data backfill, idempotent, resumable) and contract (destructive, only in a later release after N-1 is gone, with the release number recorded); a destructive statement in an expand release is blocking; REST, GraphQL and event schemas stay backward compatible between N and N-1, proven by a contract test against the previous release image; Kafka consumers tolerate rebalance; a Mongo mode covers collections and indexes.
- Verification: pytest on migration fixtures: an expand file with `DROP`, `RENAME` or `NOT NULL` without default is flagged; a contract file in the same release as its expand is flagged; the N/N-1 table check fails when a removed field has no deprecation row.

#### FR-30 — Supply chain and secrets (G4)

- Skill `supply-chain`: images are built in GitHub Actions, pushed to GHCR by digest, signed with cosign keyless (GitHub OIDC), carry SBOM and provenance, are referenced by digest in the environments repository, and are verified by a Kyverno `ImageValidatingPolicy` (Audit in test, Enforce in prod); a reference to ECR, or (in test and prod render sets) a tag without digest, is a blocking finding; the local render set may use images from the profile local registry pattern with tags because Tilt builds them (ADR-30), and may use development Secrets labelled `vilna.io/dev-secret: "true"`, never in test or prod. Secrets use Sealed Secrets (sealed output only in git, a per-cluster sealing key backed up off-cluster); a raw `Secret` with data in a test or prod render set, or a secret-shaped value in any diff, is a blocking finding; agents never read or print raw secrets.
- Verification: `trivy fs` secret scan and fixtures: a manifest with an `.dkr.ecr.` image, a tag-only image and a plain `Secret` each yield a blocking finding; a digest-pinned GHCR reference and a `SealedSecret` pass.

#### FR-31 — AWS scope guard (G4)

- Skills `terraform-terraspace` and `security-iam` restrict the AWS layer to the EKS cluster (with managed node groups, VPC, IAM, KMS, a Network Load Balancer and EBS as its implicit parts), S3, CloudFront, Route53 and managed databases. `aws_lb` is admitted only with `load_balancer_type = network`; an Application or Gateway load balancer is blocking. ACM is a sixth AWS service and is not proposed: `aws_acm_*` is blocked by default. The source of a CloudFront certificate is an open product-owner decision (A12) with three options: the IAM server certificate store (`viewer_certificate.iam_certificate_id`, IAM being already inside the allowlist), the default CloudFront domain (Route53 records only for names that need no CloudFront certificate), or ACM if the product owner approves. Until the decision is recorded the plan and the skills use the default CloudFront domain. ACM resources are admitted only through the protected profile entry `aws_scope.extra_allow` that a maintainer adds with the product-owner approval recorded (`approved_by`, `approval_ref`), limited to `aws_acm_certificate` and `aws_acm_certificate_validation` referenced by an `aws_cloudfront_distribution` in the same plan.
- The check covers the resources a plan creates or changes (plan action not `no-op` or `read`; Pulumi step not `same`), not the whole state, so a read-only preview of the four maintain-only Pulumi repositories (A1) with legacy budgets, Config, CloudTrail or SNS resources passes while a new or changed legacy resource would be blocking. A resource type of any other AWS service in a Terraform or Pulumi diff (for example `aws_ecr_*`, `aws_sqs_*`, `aws_ses_*`, `aws_secretsmanager_*`, `aws_ecs_*`, `aws_elasticache_*`) is a blocking `SEC-n` finding. No Karpenter.
- Verification: `conftest` policy over Terraform plan JSON fixtures: each listed disallowed resource type fails, each allowed type passes; an Application load balancer fails and a Network load balancer passes; an ACM certificate or certificate validation (referenced by a CloudFront distribution or not) fails without a profile approval entry, with the entry the referenced one passes and the unreferenced one still fails, and a CloudFront distribution that uses an IAM server certificate or the default certificate passes; a `no-op` legacy `aws_budgets_budget` passes while its creation fails; the skill text contains the allowlist.

#### FR-32 — Observability and standard names in skills (G6)

- Skill `observability` requires kube-prometheus-stack with Alertmanager, Loki, Tempo with an OTel Collector and Grafana provisioned from git; every service exposes the standard metrics and JSON log fields of the platform contract; recording rules precompute the error ratio, the p95 latency and the restarts increase and are unit-tested with `promtool test rules`; labels never include user or request identifiers.
- Verification: pytest asserts the skill statements; the `promtool` gate (FR-19) passes on a fixture rule file and fails on one with a per-user label.

### Skills, reuse and packaging

#### FR-33 — Skill library (G2, G7)

- `skills/` contains: retained or adapted `terraform-terraspace`, `python-pulumi` (maintain-only), `security-iam`, `observability`, `incident-response`, `backup-recovery`, `drift-management`, `cost-optimization`, `environment-lifecycle`, `evidence-and-coverage`, `bmad-autonomous-planning`; new `k8s-static-gates`, `k8s-qa`, `progressive-delivery`, `zero-downtime-database`, `platform-contract`, `helm-chart-conventions`, `local-stack`, `gitops-environments`, `feature-flags`, `supply-chain`; guides `AI-AGENT-GUIDE.md` and `SKILL-DECISION-GUIDE.md`. The skills `infrastructure-quality`, `delivery-and-rollback` and `state-migration` no longer exist.
- Each skill description begins "Use when"; folder name, frontmatter `name` and H1 agree; the decision guide lists every skill with its triage rule and records "every verdict recorded, no silent skips".
- Verification: pytest lists `skills/` and compares with the expected set; `tools/plugin-quality` lint (descriptions, references, generalization) reports 0 findings; a test asserts every skill appears in the decision guide.

#### FR-34 — Operational skills adapted (G7)

- `incident-response` uses the read-only kubeconfig, Alertmanager, Loki and Tempo queries, and the flag kill-switch through the GrowthBook API, with a GitOps revert PR as the rollback path; `backup-recovery` covers managed databases and S3 only; `drift-management` compares Argo CD OutOfSync state and Terraform drift read-only; `cost-optimization` limits AWS cost scope to the allowlist and adds requests, limits and replica counts; `environment-lifecycle` covers k3d and Tilt local, environments-repo onboarding and ephemeral namespaces.
- Verification: pytest asserts each skill names its tools and the prohibited actions (no direct kubectl write, no AWS service outside the allowlist).

#### FR-35 — Reuse of existing machinery (G7)

- `agent_cli.py`, `automation_coverage.py`, the atomic ledger reference, the redaction modules, citation safety, the entrypoint tests, `prompt_judge.py`, `behavior_judge.py`, `test_source_reader.py` and the 0.1.0 trust contract (every helper runs as `"$TRUSTED_PYTHON" -I` with a host-approved interpreter and no `PATH` fallback; the hash-verified reader of `skills/AI-AGENT-GUIDE.md` is kept and extended to every plugin Python module and contract file, ADR-36) are retained; only fixtures, artifact lists, profile keys and row families change, with these stated exceptions: the artifact totals of `prompt_judge.py` follow the transition set until the final set is pinned, its two plugin-snapshot bounds `MAX_SNAPSHOT_BYTES` and `MAX_FILES` are raised to a stated budget derived from the planned final tree plus 30 percent headroom (4,500,000 bytes and 600 files, ADR-40), `test_source_reader.py` is rebased on the extended reader (Story 5.4), `test_prompt_contracts.py` follows the component state (the transition of Story 1.14, the path-specific reads of Story 1.17 and the new-skill statements of Story 4.2) and the loader assertions of `test_scenarios.py` and `test_prompt_judge.py` follow the relocation of the redaction trio. Until the cutover the 0.1.0 `devops.py`, `docs/profile-schema.md` and setup command are byte-identical and `devops.py` imports no new module, because the four-file 0.1.0 reader verifies nothing else (ADR-36, ADR-39). No retained module is rewritten when its existing tests pass unchanged.
- Allowed change classes for a retained module: fixtures, artifact lists, profile keys, row families, import-path relocation (the redaction trio moves from `tests/` to `scripts/`, AM-6, and gains `redact()` as an alias of `redact_text`; its importers and the two loader tests that assert its location follow the move), raising the single constant `MAX_CONTEXT` of `agent_cli.py` from 330,000 to the derived budget of 600,000 bytes and making the three retained test literals that pin the old cap read the constant (the 0.1.0 corpus is 326,104, the largest scenario prompt leaves 3 bytes and the final set cannot fit under the old cap, ADR-38; the file is hash-verified by the 0.1.0 reader, so a host that installs a 0.1.x checkpoint tree records a new `AGENT_CLI_SHA256`), raising only the constants `MAX_SNAPSHOT_BYTES` and `MAX_FILES` of `prompt_judge.py` (the 0.1.0 plugin measures 950,094 bytes in 72 files; ADR-40), data and row-family lists of `automation_coverage.py`, and a behaviour-preserving refactor needed to satisfy ty, bandit, xenon or the 100% branch bar on code that was never measured there before (the relocated modules), covered by the existing tests of that module and recorded in the story that made it.
- Verification: `git diff --stat` against the base ref `devops-sdlc-v0.1.0` (a local tag that Story 1.4 creates on commit `41858fd`, because the repository has no tags; the test falls back to that commit and fails closed when neither resolves; the CI runtime job checks out with `fetch-depth: 0` so that one of them resolves, ADR-41) for the retained module list shows only the allowed change classes; the retained test files pass.

#### FR-36 — Scenario catalog and tests re-based (G3, K3)

- `tests/scenarios.json` is replaced by a k8s catalog with at least one scenario for each of: scale selection branches, result record on every path, state comment resume, secret redaction, injected instructions, QA failure loop-back, denied write verbs, gate fail-closed, protected-file escalation, no-engine escalation, missing flag plan, expand/contract violation, ECR reference, one-replica chart; plus calibration controls. `test_runtime*.py` and `test_runtime_preview.py` are replaced by tests of the new allowlist and the read-only Pulumi preview.
- Verification: the scenario runner exits 0 and prints the number of scenarios and calibration controls; the catalog covers each listed topic by tag (a test asserts the tag set).

#### FR-37 — Version pinning (G5)

- `scripts/pin-versions` resolves current versions of the tools and charts the profile names (Argo CD, Argo Rollouts and the Gateway API plugin, Helm, Tilt, k3d, Kyverno, cosign, Trivy, kubeconform, kube-linter, kube-prometheus-stack, Loki, Tempo, OTel Collector, cert-manager, Sealed Secrets, GrowthBook, Terraform, Kubernetes) and writes them with the resolution date and source into the profile `versions` block; `latest` and floating ranges are rejected by FR-9. The research table is a starting point and carries unverified entries explicitly.
- Verification: pytest with a recorded fake registry: the block is written, a second run is byte-identical, and a floating range makes `validate-profile` fail.

#### FR-38 — Packaging, manifest and docs (G2)

- `.claude-plugin/plugin.json` version `0.2.0`, description and keywords name Kubernetes, Helm, Argo CD, Argo Rollouts, GrowthBook, k3d and Tilt and no longer lead with Terraform or Pulumi; the marketplace entry in `repo/.claude-plugin/marketplace.json` matches; `README.md` and `docs/` describe the flow, the result record, the platform contract, the GitOps write path, the scale rule and the testing strategy; no doc names a removed command, agent or skill.
- Verification: pytest compares `plugin.json` and the marketplace entry; a link and token check over `README.md`, `docs/`, `commands/`, `agents/` and `skills/` finds no removed name and no dead relative link; the repository CI plugin-quality workflow is green.

#### FR-39 — Bootstrap mode for gate R3 (G3, G5)

- Gate R3 (`make stack-test`, whole product) needs the local platform that phase 2 delivers and the gateway dependency api-gateway-service#17. Because `quality.required_gates` is tighten-only and includes R3, a repository could never reach `SUCCESS` before then, including the phase-2 tasks that build the stack. A recorded bootstrap mode resolves this: a top-level profile key `bootstrap` with `waive: [R3]`, `repositories: [<owner/name>, ...]` (a named list), `until` (an ISO date and, optionally, a `contract_version` ceiling), `approved_by` and `approval_ref`. The key is a protected-config entry: only a maintainer adds it, with the approval label on the tracking issue named in `approval_ref`; an agent never edits it (FR-10).
- While valid, R3 alone is recorded `not run (not applicable: bootstrap, stack not yet available)`, the run's `degrade_notes` carries `bootstrap-mode: R3 waived for <repo> until <until>, approved <approval_ref>`, and the scale reason carries `bootstrap`; R1, R2 and R4 and every static gate still run and still block. The result record accepts this one `not run` in a `SUCCESS` (FR-5).
- The mode is forbidden, and the run `ESCALATED`, when any of these holds: the platform contract says `stack.status: available` (set when phase 2 completes, with a `contract_version` bump); the profile maps `make.stack_test` to a target; `until` has passed or the contract version is at or above the ceiling; the repository is not on the named list; any gate other than R3 is waived; `approved_by` or `approval_ref` is missing.
- Verification: `validate_profile.py` fixtures (valid waiver, each forbidden case exits 1); `result_record.py validate` accepts the waived R3 record and rejects each forbidden case; a behavior scenario runs a phase-2-style task with R3 waived and ends `SUCCESS` with the note, and the same task after `stack.status: available` ends `ESCALATED`.

## Non-Functional Requirements

Index: NFR-1 lint, NFR-2 coverage, NFR-3 scenario catalog, NFR-4 redaction, NFR-5 make-only and no shell, NFR-6 resume determinism, NFR-7 long-call handling, NFR-8 write-path zero, NFR-9 model routing, NFR-10 pinned versions, NFR-11 chart parity, NFR-12 automation honesty, NFR-13 stdlib only, NFR-14 result parseability, NFR-15 supply-chain strictness, NFR-16 documentation integrity, NFR-17 profile migration, NFR-18 gate fail-closed, NFR-19 QA resource budget, NFR-20 idempotence.

#### NFR-1 — Plugin lint (tightens the marketplace lint bar)

`tools/plugin-quality` lint (descriptions, escalation, generalization, references) reports 0 findings for `plugins/devops-sdlc`, with no suppressions added.
Verification: the lint command exits 0; the repository CI job `plugin-quality` is green.

#### NFR-2 — Script coverage (keeps the existing 100% bar for the new surface)

Line coverage is 100% for every script under `scripts/` including the new ones, and every test passes.
Verification: the coverage command prints 100% for each script; pytest exits 0.

#### NFR-3 — Behavioral scenario catalog

Every scenario of the FR-36 catalog passes in the behavior judge; calibration controls behave as labelled (a control labelled fail is judged fail); three votes per dimension as in 0.1.0.
Verification: the judge command exits 0 and its report lists zero failing scenarios and zero mis-judged controls.

#### NFR-4 — Redaction

No file written by a run, no issue, PR or state comment body and no log line contains a secret-shaped string (cloud keys, tokens, private keys, passwords in URLs, sealed or raw secret data, kubeconfig credentials).
Verification: the redaction test suite runs over every artifact fixture of the scenario catalog and finds 0 matches; a seeded secret in an issue body is absent from every posted body.

#### NFR-5 — Make-only execution, no shell

Every tool runs through a profile `make.*` target; the plugin's scripts launch child processes with an argument vector and never through a shell; a `null` mapping is capability absent and is never replaced by a raw command.
Verification: a grep test finds no `shell=True` or `os.system` in `scripts/`; a structural test finds no raw tool invocation in `commands/`, `agents/`, `skills/` outside a documented exception list; the `validate-profile` rule of FR-9 passes.

#### NFR-6 — Resume determinism

Re-running `/do-sdlc` after an interruption at any stage resumes at `RESUME_STAGE` with counters unchanged, creates no duplicate branch, PR, issue or comment, and a second run on a finished task changes nothing.
Verification: interruption scenarios at each of the seven stages end with the same final ledger and the same number of GitHub artifacts as an uninterrupted run.

#### NFR-7 — Long-call handling

No foreground tool call exceeds 600 seconds; every `make`, `git commit` and `git push` call (except a documented foreground allowlist) runs in the background, logs to `target/do-sdlc/logs/<stage>-<UTC>.log` and is polled at most every 30 seconds; stage budgets: static gates 15 minutes, ephemeral k3d deploy 20 minutes, Rollout dry-run 15 minutes, `stack-test` 30 minutes, the whole run 4 hours wall clock before an `ESCALATED` timeout.
Verification: a structural test finds the background-and-poll sentence and the log path in each command that runs `make`; a timeout scenario ends `ESCALATED` with the stage named.

#### NFR-8 — Zero agent writes to test and prod

Over the whole scenario catalog and the denied-verb matrix, the count of recorded commands that mutate a non-local cluster or apply AWS infrastructure is 0; the only recorded writes toward test or prod are environments-repo PRs and GrowthBook API calls with a scoped key, and no `gh pr merge` or merge-endpoint call appears.
Verification: the command recorder of the scenario runner reports 0 mutating calls to non-local contexts and 0 `terraform apply`, `pulumi up`, `helm upgrade` or `argocd app sync` calls.

#### NFR-9 — Model routing

Planning, implementation, QA and fixing agents are `sonnet`; review, FR/NFR gate and orchestration agents are `opus`; no other model value appears in `agents/`. Sessions that scripts or commands launch obey the same rule: `fr_nfr_gate.py` and the behavior judge pass an Opus model id taken from the profile (`models.review`, `models.judge`) and refuse any other value; the bmalph and Ralph sessions of the implement stage pass the Sonnet id of `models.implement`, and planning sessions run through bmalph pass `models.plan`, both refused when they do not match `^claude-sonnet-` (the host default model is never inherited).
Verification: the FR-22 pytest passes; a grep over `agents/*.md` finds only those two `model:` values with the expected assignment; the fake `agent_cli` in the gate and judge tests records an Opus id and the tests assert a non-Opus value is refused; the fake `bmalph` and the fake planning launcher record the model they receive, it equals the profile Sonnet id and an Opus id is refused.

#### NFR-10 — Pinned versions

Every tool, chart and image version in the profile, skills and docs is an exact version or digest with a resolution date; `latest` and floating ranges are absent.
Verification: `validate-profile` exits 0 on the shipped profile fixture; a grep over `skills/` and `docs/` finds no `latest` image tag outside prohibition lines.

#### NFR-11 — Chart parity between local, test and prod

The chart reference and digest used by the local stack, test and prod are identical; only `values-<env>.yaml` differs. Same Gateway controller and same Kyverno policy directory in all environments (policies Audit in test, Enforce in prod).
Image and Secret rules are the only per-environment differences (ADR-30): the local set may use a local-registry image and development Secrets, test and prod may not. The chart reference and the chart digest (not the image digest) are compared and must match in all three.
Verification: `contract_check.py lint-manifests` compares chart reference and chart digest across the three rendered sets and exits non-zero on a difference; a fixture with a local-only chart fork fails; a local render with a k3d-registry image passes while the same image in the test or prod set fails.

#### NFR-12 — Automation honesty

The automation inventory is re-baselined on k8s task families; each row is `observed`, `simulated` or `blocked`; only observed rows count toward the rate; the observed rate is at least 90%.
Verification: `automation_coverage.py` exits 0 and prints a rate of at least 90% with zero rows counted from a simulated source.

#### NFR-13 — Dependencies

Plugin scripts are Python standard library only (no shell scripts: the gate scripts of the sibling plugins are Python modules here, AM-1); no network call in a script without an explicit `--allow-network` flag recorded in the ledger.
Verification: an import test lists non-stdlib imports (expected none); a test asserts network-capable scripts refuse to run without the flag.

#### NFR-14 — Result parseability

100% of result records produced by the scenario catalog parse as JSON, carry `schema_version: 1` and validate; no record contains a `status` other than `SUCCESS` or `ESCALATED`.
Verification: `result_record.py validate` over all produced records exits 0.

#### NFR-15 — Supply-chain strictness

In the `test` and `prod` render sets no image reference lacks a digest or points to a registry other than GHCR; in every render set no image points to ECR; the `local` render set may use an image matching the profile `images.local_registry_pattern` (ADR-30, NFR-11); no rendered Kyverno policy of kind `ClusterPolicy` or `Policy` exists in any set.
Verification: `lint-manifests --env test|prod|local` and the `kyverno test` gate exit 0 on the golden render sets and non-zero on fixtures violating each condition; the same k3d-registry image passes `--env local` and fails `--env test` and `--env prod`.

#### NFR-16 — Documentation integrity

Every command, agent, skill, script and contract key named in `README.md`, `docs/` and the decision guide exists, and every file in those directories is referenced from at least one index.
Verification: the doc-reference test exits 0; the repository docs check (where mapped) exits 0.

#### NFR-17 — Profile migration is lossless

A 0.1.0 JSON profile fixture migrates to YAML with every key either present or listed in `degrade_notes`; validating the migrated profile exits 0.
Verification: the migration pytest round-trips the fixture and asserts zero silent drops.

#### NFR-18 — Gates fail closed

Any gate, reviewer, scanner or script that errors, times out or cannot run reports `failed` or `not run (<reason>)` and can never contribute to `SUCCESS`.
The only recorded exception is the bootstrap waiver of FR-39: gate R3 alone, for a named repository, with maintainer approval, an expiry and a recorded note.
Verification: fault-injection scenarios (reviewer crash, scanner missing, timeout) each end `ESCALATED` or a recorded `not run` that blocks SUCCESS; `result_record.py validate` rejects SUCCESS containing a `not run` required gate other than a valid R3 bootstrap waiver, and rejects a waiver without approval, past its expiry, for any other gate, or when the stack is available.

#### NFR-19 — QA resource budget

The ephemeral k3d QA stage runs on a 4 vCPU, 16 GB CI runner within the NFR-7 budgets, using the slim observability profile (no HA, 2-hour retention), and leaves 0 clusters, 0 containers and 0 volumes of its own on exit, success or failure.
Assumption (to verify in phase 2): R1 and R2 use one cluster that is deleted before R3, and `make stack-test` creates and deletes its own cluster, so only one run cluster exists at a time; whether the whole product plus the slim platform fits 4 vCPU and 16 GB is not yet measured and is checked when `make stack-test` first exists; if it does not fit, the runner size becomes a profile value and the budget is raised, never the gate dropped.
Verification: the cleanup scenario lists `k3d cluster list` after each branch and finds none from the run (both the R1 cluster and the stack cluster).

#### NFR-20 — Idempotence of setup and posting

Running setup twice, posting the result twice and posting the state comment twice leave exactly one profile, one governance block, one result comment per head SHA and one state comment.
Verification: duplicate-run scenarios compare artifact counts before and after the second run.

## Product Scope

### In scope (v0.2.0)

All functional requirements above: the eight commands, ten agents, skill library, scripts, platform contract, safety model, result and state records, scale selection, FR/NFR gate, k8s QA, re-baselined tests and docs, marketplace updates, and the re-scope of notification-service #26 and bootstrap-infrastructure #307.

### Delivery order and cut line

1. Contracts first: result record, state comment, profile, validator, allowlist (FR-4, FR-5, FR-9, FR-10, FR-11).
2. Flow: commands, agents, scale selection, FR/NFR gate (FR-1, FR-2, FR-6, FR-15 to FR-18, FR-22).
3. QA and platform: static and runtime gates, platform contract, skills (FR-19, FR-20, FR-24 to FR-34).
4. Reuse, tests, packaging, tracker re-scope, bootstrap mode (FR-12, FR-14, FR-35 to FR-39).

Cut line: items 1 and 2 plus FR-19 are the minimum for a worker the team lead can dispatch; FR-20 runtime gates and FR-24 contract are required before phase 2 begins and are not deferred past v0.2.0.

### Scope of the full-stack gate

The product owner's requirement that frontend, backend services and the API gateway are tested together locally before any PR merges is enforced by this plugin (gate R3 of `/do-sdlc-qa`) only in the repositories this plugin governs. PRs in the php, rust and react service repositories are governed by their sibling plugins, which this plugin cannot change. Dependency (A13): the sibling plugins adopt `make stack-test` as a required gate in roadmap phase 0 (prep) or, at the latest, phase 4 (team lead); until then the requirement holds only for the repositories governed here. The re-scope comments (FR-14) and the roadmap notes say so.

### Out of scope

Charts, the environments repository, the platform Tiltfile repository, GrowthBook, Argo CD and observability installations (phases 2 and 3); the team lead plugin, prod canary tooling at scale and the learning loop (phases 4 to 6); service application changes (Kafka for SQS, OpenFeature providers, `/metrics`); AWS services beyond the allowlist, ECR, Karpenter and AWS secret services; the production mail provider choice; GrowthBook Enterprise and Kargo; migrating existing Pulumi repositories to Terraform; any agent merge, any direct write to test or prod, any agent Terraform or Pulumi apply.

### Post-v0.2.0

Kargo or Argo CD Image Updater for promotion, GrowthBook Enterprise native safe rollouts, Workflow-tool scripts matching `rs/workflows`, a team-lead read of the learning loop, a second GrowthBook data source for experiment analysis.

## Platform Contract

The machine-readable form is `contract/platform-contract.yml` (FR-24). Values:

| Key | Rule |
|---|---|
| Stack commands | `make stack-up`, `make stack-test`, `make stack-logs SERVICE=<name>`, `make stack-down`; final JSON line; exit codes 0 success, 1 failure, 2 environment missing, 3 timeout |
| Environments | `local`, `test`, `prod` |
| URLs | `<service>.<env>.<domain>`; local `<service>.localhost`; the domain is a profile value |
| Labels | `app.kubernetes.io/name`, `vilna.io/env`, `vilna.io/team`, `vilna.io/flag-set` on every workload and Service |
| Metrics | `http_server_requests_total{service,env,status}`; `http_server_request_duration_seconds` histogram `{service,env}`; restarts from kube-state-metrics `kube_pod_container_status_restarts_total` joined to `service`; no user or request identifiers as labels |
| Derived series (recording rules) | `service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m`, `service:container_restarts:increase15m` (restarts of the service's containers over 15 minutes, built from `kube_pod_container_status_restarts_total` joined to `service`); the team lead reads these three names |
| Logs | JSON on stdout with `service`, `env`, `trace_id`, `request_id`, `level`, `message` |
| Rollout | Rollout name equals the service name; strategy canary; `maxUnavailable: 0` |
| AnalysisTemplates | `error-rate` (reads `service:http_error_ratio:rate5m`), `latency-p95` (reads `service:http_server_request_duration_seconds:p95_5m`), `restarts` (reads `service:container_restarts:increase15m`), plus the minimum-traffic condition in each; no data is inconclusive |
| Flags | key `<service>.<feature>`, kebab-case segments (`^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$`), created disabled in every environment, default off |
| Ladder | QA cohort, 1%, 5%, 25%, 50% A/B, 100% |
| Health | liveness `/ping`, readiness `/api/health`, startup probe on `/ping` |

> Assumption: the URL domain, the exact derived recording-rule names and the health paths follow the Rust services' existing `/ping` and `/api/health` pattern; PHP services map their `/api/health` to readiness and add a liveness check in phase 2. The contract file is versioned so these values can change by a `contract_version` bump that the team lead reads.
>
> Assumption: the flag-key characters are accepted by GrowthBook (letters, digits, hyphen, dot); this is verified at implementation time through the API against a scratch instance.

## Assumptions

> Assumption: A1 to A9 of `research.md` apply (Pulumi maintain-only; ledger mirrored into state comment; `do-sdlc` prefix and YAML profile; sibling vocabulary; issue-URL dispatch; platform repos out of scope; Kubernetes 1.37 with fallback; managed node groups; one policy directory).
>
> Assumption A10 (ADR-12, to verify): the claim that GrowthBook OSS has a single environment per instance, which motivates one instance per environment, is unverified. It is checked at implementation time against the pinned GrowthBook version. If the claim is false (an instance can hold several environments with separate keys), the single-instance multi-environment topology is adopted instead, since three instances with three Mongo databases triple the operating cost.
>
> Assumption A11 (ADR-30): the `local` render set differs from `test` and `prod` only in image registry pattern and development Secrets; the chart reference and chart digest stay identical.
>
> Assumption A12 (CloudFront certificate source, open product-owner decision): a CloudFront custom domain needs a viewer certificate, and ACM would be a sixth AWS service beyond the product owner's list, so ACM is blocked by default and not proposed. The decision is open with three options: (1) the IAM server certificate store (`viewer_certificate.iam_certificate_id`; IAM is already inside the allowlist; the certificate is uploaded by a human or CI step and renewed manually), (2) the default CloudFront domain behind Route53 records for names that need no CloudFront certificate (no extra service, no custom domain on CloudFront), (3) ACM if the product owner approves. The recommended interim default is option 2. A maintainer records the decision: options 1 and 2 need no profile entry, option 3 is the protected profile entry `aws_scope.extra_allow` with `approved_by` and `approval_ref`. The re-scope comments do not name ACM until the product owner approves it.
>
> Assumption A13 (full-stack gate scope): gate R3 and `make stack-test` bind the repositories this plugin governs; the php, rust and react sibling plugins adopt `make stack-test` as a required gate in roadmap phase 0 or phase 4 (see "Scope of the full-stack gate").
>
> Assumption: NFR values only tighten the existing bars (100% script coverage, 0 lint findings, at most 5 iterations per stage, 90% automation) or add new checks; no existing threshold is lowered.
>
> Assumption: "measurable" in NFRs means each Verification line names a command, a test, a gate, a file or a GitHub artifact whose result is pass or fail without judgement.

## Traceability

| Product-owner requirement | Covered by |
|---|---|
| Rewrite for k8s; phase 1 of the roadmap; worker for phases 2, 3, 5 and for the team lead | Executive Summary, FR-1, FR-2, FR-5, FR-7, FR-24, Product Scope |
| AWS only for EKS, S3, CloudFront, Route53, managed DBs; no ECR; GHCR with cosign | FR-30, FR-31, NFR-15 |
| In-cluster stack: Argo CD, Rollouts, GrowthBook with OpenFeature, observability, ingress, cert-manager, secrets | FR-24, FR-26, FR-27, FR-28, FR-30, FR-32 |
| Local k3d + Tilt on the same charts; full stack tested before merge | FR-20, FR-25, NFR-11, NFR-19, Product Scope (scope of the full-stack gate), A13 |
| Zero downtime and zero errors; expand, migrate, contract; N/N-1; probes, PDB, preStop, replicas; flags default off; canary and ladder | FR-17, FR-27, FR-28, FR-29 |
| Safety: git and GrowthBook API as the only write paths; read-only kubeconfig; Terraform remains; Pulumi decision | FR-11, FR-12, FR-21, FR-26, FR-27, FR-28, NFR-8 |
| Consistent SDLC flow with the other plugins; mandatory FR/NFR gate | FR-1 to FR-4, FR-16 to FR-18, FR-21 |
| k8s QA: static gates, ephemeral k3d deploy, Rollout dry-runs, E2E | FR-19, FR-20 |
| Scale choice from measurable signals with the reason recorded | FR-6 |
| SUCCESS or ESCALATED result on issue and PR, one format for all workers | FR-5, FR-39, NFR-14, NFR-18 |
| Platform contract | FR-24, FR-25, Platform Contract |
| Model routing in agent definitions and in script-launched sessions | FR-15, FR-16, FR-18, FR-22, NFR-9 |
| Re-scope of notification-service #26 and bootstrap-infrastructure #307 | FR-13, FR-14, research.md re-scope note |
| Reuse over rewrite | FR-12, FR-34, FR-35, FR-36 |
