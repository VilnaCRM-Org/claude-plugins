---
stepsCompleted: [step-01-init, step-02-discovery, step-09-functional, step-10-nonfunctional, step-11-polish, step-12-complete]
inputDocuments:
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/research.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/product-brief.md
  - specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/prd.md (format reference)
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/prd.md (delta bundle; integrated 2026-12-13)
classification:
  projectType: developer_tool (Claude Code plugin) with cli_tool traits
  domain: general (software-delivery and platform tooling)
  complexity: high (integration surface: Kubernetes, GitOps, flags, hosting layer)
  projectContext: brownfield (rewrite of plugins/devops-sdlc 0.1.0)
workflowType: prd
date: 2026-11-29
author: John (BMAD PM agent), autonomous run for the product owner's surrogate
mode: autonomous (no interactive prompts; decisions recorded as Assumptions)
---

# Product Requirements Document: Kubernetes-native `devops-sdlc` plugin (v0.2.0)

Path conventions: `repo/` = marketplace root; `plugin/` = `plugins/devops-sdlc/` (all plugin paths below are relative to it); `rs/` = `plugins/rust-backend-sdlc/`. "A n" cites an assumption of `research.md`; "G n" and "K n" cite goals and metrics of `product-brief.md`. Every requirement is verified by an observable command result, gate, file or GitHub artifact named in its
Verification line. The test harness for file and script checks is the standard-library `unittest` (`unittest discover`, as in the repository gate) unless stated.

> Assumption: this PRD was produced non-interactively. Every menu and elicitation pause was answered by the product owner's surrogate with the recommended option. The product owner's requirements of 2026-11-29 and the org platform decisions of 2026-12-05 and 2026-12-12 are binding; each is mapped in "Traceability".
>
> Assumption: the plugin command prefix stays `do-sdlc` and the manifest name stays `devops-sdlc` (A3). Agent and skill names listed below are binding for implementation.

## Executive Summary

The plugin `devops-sdlc` 0.2.0 turns a GitHub issue about the Kubernetes-native VilnaCRM platform into a finished pull request through the sibling flow: issue, BMAD planning, bmalph/Ralph implementation, multi-lens review with the mandatory BMAD FR/NFR gate, QA, CI auto-fix, AI review-comment resolution, finished PR. The flow is driven by `/do-sdlc` and its seven stage
commands. QA is Kubernetes-specific: static gates (helm lint, kubeconform, kube-linter, admission-policy tests, security scanners, promtool), an ephemeral k3d deploy, Argo Rollouts analysis dry-runs, and an E2E run of the whole local stack.

Four contracts make the plugin usable as a worker. The result record: every run ends in exactly `SUCCESS` or `ESCALATED`, as a schema-versioned machine-readable block written to the issue and the PR. The state comment: one edited-in-place issue comment mirroring the ledger. The platform contract: stack commands, environment namespaces and labels, standard metric and log names,
Rollout and flag naming rules. The safety contract: the only write path to test and prod is git, as pull requests on service repositories and the platform repository; the org GitHub App alone writes `deploy/chart/release.yaml`, merges release and kill pull requests and fast-forwards the protected `deploy/prod` ref (org ADR-8 to ADR-10); agents hold read-only kubeconfigs there,
checked by a preflight, and a fully writable local k3d.

Decisions: hosting is Contabo (three Cloud VPS 8 running HA k3s, test and prod as per-service namespaces on one cluster, plus one rehearsal node) with Cloudflare Free (Tunnel, Access, R2) under a 125 USD monthly cap including 20% VAT; the accounts are greenfield, so there is no data to migrate; infrastructure as code is Pulumi (Python) only; images go to GHCR signed with cosign
(keyless and key); in-cluster stack is Argo CD, Argo Rollouts, GO Feature Flag with OpenFeature, VictoriaMetrics with vmalert, Alertmanager, VictoriaLogs, Vector and Perses, agentgateway with a Traefik fallback, cert-manager, Sealed Secrets and sigstore policy-controller; data stores are CloudNativePG on PostgreSQL 19, Kafka as a plain StatefulSet and Valkey, with pgBackRest
backups to R2. The delivery scale (Quick Flow, BMad Method, Enterprise) is chosen per task from seven measurable signals and recorded with its reason. Models: Sonnet for planning, implementation and fixing agents; Opus for orchestration, QA, the FR/NFR gate and review roles.

Inventory (v0.2.0, with the delta bundle of 2026-12-12; the original 0.2.0 plan had 20 skills and 26 modules, AM-37 of the delta PRD): 8 commands, 10 agents, 31 skills plus 2 guides (the 20 skills of Epics 1 to 7 and the 11 skills of Epic 8), 36 standard-library Python modules under `scripts/` (the 26 below and ten for the infrastructure components) (among them `devops.py`,
`devops_k8s.py`, `agent_cli.py`, `automation_coverage.py`, `fr_nfr_gate.py`, `result_record.py`, `scale_select.py`, `contract_check.py`, `validate_profile.py`, `inject_governance.py`, `pin_versions.py`; AM-1, AM-3), the platform-contract
file and the vendored result-record core schema (`contract/platform-contract.yml`, `contract/result-record.core.schema.json`) and the three contract files of Epic 8 (component catalog, best practices, MCP servers), the notices file `THIRD_PARTY_NOTICES.md`, 77 test modules (exact pin, re-pinned at release), re-baselined tests and docs, and the manifest and marketplace updates.

Infrastructure component delta (2026-12-12): the delta bundle `specs/autonomous/2026-12-12-devops-sdlc-infra-components/` extends this PRD with FR-41 to FR-84, NFR-22 to NFR-38 and the amendments AM-30 to AM-41 and AM-59 to AM-67. It makes the plugin able to author, verify and review the pull requests that build, change, upgrade and document every platform component, while
every apply on a hosted target stays with CI, Argo CD, the org GitHub App or a human (AM-30). The wording of this PRD that the delta replaces is stated in the subsection 'Infrastructure component delta (2026-12-12)' of the Product Scope.

## Functional Requirements

### Flow, shared contracts and orchestration

#### FR-1 — Command set and shared command contract (G2)

- The plugin has exactly the commands `do-sdlc`, `do-sdlc-setup`, `do-sdlc-issue`, `do-sdlc-plan`, `do-sdlc-implement`, `do-sdlc-review`, `do-sdlc-qa`, `do-sdlc-finish-pr` under `commands/`.
- Each file has `description` and `argument-hint` frontmatter and the five H2s `Inputs`, `Procedure`, `Loop & exit condition`, `Iteration guard`, `Failure escalation`. `do-sdlc-review` and `do-sdlc-qa` carry `allowed-tools` without `Write` or `Edit`.
- Each stage command except setup runs `validate-profile` first and, on failure, stops with "run /do-sdlc-setup on the default branch and commit the result".
- Each `Iteration guard` states `MAX_ITERATIONS=5`; counters are never reset within a run; a loop-back consumes the budget of the stage it re-enters.
- Each `Failure escalation` has the block framed by `=== SDLC ESCALATION ===` and `=== END ===` with the seven fields `stage`, `iteration`, `exit_condition`, `status: NOT MET`, `blocking_finding`, `iteration_log`, `recommended_action`.
- Verification: `tools/plugin-quality` lint reports 0 findings on the plugin (including `check_escalation.py`); a unittest structural test asserts the file set, frontmatter keys, H2 spine, `MAX_ITERATIONS=5` and seven escalation fields for every command.

#### FR-2 — Team lead `/do-sdlc` stage machine (G1, G2)

- `/do-sdlc` takes an issue URL or an issue number only (FR-7), and runs stages 0 setup-check, 1 issue and branch, 2 plan, 3 implement, 4 review, 5 qa, 6 finish-pr by reading and following each stage file (a slash command cannot call another).
- Stage 0 never runs setup; a missing or invalid profile ends with the FR-1 message.
- Each stage has an exit string that is byte-identical in the stage command, the `do-sdlc.md` stage table and `docs/sdlc-loop.md`.
- A QA failure appends a `### Story <E>.<k>: Fix QA findings <n>` block to `epics.md` through `qa_gates.py report --append <epics.md>` (the commands have no `Write` or `Edit`), commits `docs(#N): add QA fix story <n>`, and re-enters implement.
- Verification: unittest asserts exit-string equality across the three locations; a behavior scenario (FR-36) shows a QA FAIL producing the story block and an implement re-entry that consumes the implement counter.

#### FR-3 — Git conventions (G2)

- Branch `<type>/<N>-<slug>` created from the default branch; bundle directory `specs/<N>-<slug>/`; commit and PR title `type(#N): subject` with type in `feat fix refactor build chore ci docs style perf test`; hooks are never bypassed (no `--no-verify`, `-n`, force flags, `core.hooksPath` writes).
- Commands own every commit and push; agents never commit.
- Verification: unittest asserts every backticked `type(#` literal in `commands/*.md` matches `^(feat|fix|refactor|build|chore|ci|docs|style|perf|test)\(#[0-9]+\): .*`, and that the forbidden-flag patterns occur only on prohibition lines.

#### FR-4 — State comment and ledger mirror (G3)

- One issue comment starting `<!-- do-sdlc-state -->`, authored by the posting identity, edited in place with an `updated_at` concurrency check, holds the table `stage | result (PASS/IN_PROGRESS/ESCALATED) | head_sha | iteration | at`, a `COUNTERS:` line, `DONE_STAGE`, `RESUME_STAGE`, `BLOCKED_STAGE`, a `GATE1:` line (`GATE1: pending|approved by <login>`, FR-6) and the scale decision.
- The atomic ledger remains the local counter authority (A2); every ledger write is mirrored into the comment. Resume validity: head SHA is an ancestor check, or equality with HEAD for review and QA, or live re-derivation for finish-pr.
- Every body passes the redactor before posting.
- Verification: a unittest scenario with a fake `gh` shows the comment created once, edited in place on the second stage, and a concurrent edit rejected; the ledger-reference tests still pass; a fixture containing a secret-shaped string never appears in the posted body.

#### FR-5 — Result record: `SUCCESS` or `ESCALATED` (G3, K4)

- Every run, on every path including a failed setup check, ends by writing one comment containing the marker `<!-- sdlc-result -->` and a fenced JSON object to the issue and, when a PR exists, to the PR.
- Schema (`schema_version: 1`) is split in two (ADR-29). The worker-neutral core, which every worker plugin (php, rust, react, devops) and the team lead read and validate identically: `status` (`SUCCESS` or `ESCALATED`), `worker` (an open string matching `^[a-z][a-z0-9-]*$`, here `devops-sdlc`), `plugin_version`, `issue`, `pr` (nullable), `branch`, `head_sha`, `stages` (array
  of stage, result, iterations), `gates` (array of name, outcome in `passed|failed|not run`, reason), `evidence` (links or paths), `degrade_notes`, and, only when `ESCALATED`, `escalation` with `stage`, `exit_condition`, `blocking_finding`, `recommended_action`, `owner`. The worker-specific part is one namespaced object `extensions.<worker>`; for this plugin
  `extensions.devops-sdlc` holds `scale` (`quick-flow`, `bmad-method`, `enterprise`), `scale_reason`, `services_touched` (the integer S1), `flags` (names) and `rollouts` (names). The canonical core schema is the file `schemas/sdlc-result-record.schema.json` at the marketplace root, referenced by every plugin; this plugin vendors a byte-identical copy at
  `contract/result-record.core.schema.json` and a test fails on
  any difference. If the shared result format (the marketplace prep step that precedes this plugin) already exists in another location or shape, that artifact wins and Story 1.9 reconciles the core to it.
- `scripts/result_record.py` has `render`, `validate` and `post` subcommands; `validate` exits non-zero on any schema violation (a key outside the core and `extensions`, or a key outside the keys of `extensions.devops-sdlc` inside that namespace; another worker's namespace is only checked to be an object), any `status` outside the closed pair, an `ESCALATED` record without
  `escalation`, a `SUCCESS` record with a `failed` gate, a SUCCESS record with a `not run` required gate (the exceptions are the recorded bootstrap waiver of FR-39 and gate RS `not applicable` when `extensions.devops-sdlc.services_touched` is 0 and equals the S1 that `validate [--profile P] [--base B --head H | --changes FILE] <record>` recomputes with `scale_select.py` from
  the planned change list or from `git diff --name-only <base>...<head>`, the two being allowed to coexist; without `--profile` or without a change list or diff RS `not applicable` is rejected, and every other record validates without them; `post` takes the same inputs and validates first), or a SUCCESS record whose FR/NFR gate is not `passed`.
- The human run report (eight fields: task, branch, result, stages, artifacts, degrade_notes, targets_not_run, escalation) is printed last and its `result:` equals the record's `status`.
- Verification: `result_record.py validate` over every fixture in `tests/fixtures/results/` (valid and invalid) returns the expected exit codes; a fixture record of a different worker (`worker: php-sdlc`, own extension namespace) validates against the core; the vendored core schema equals the marketplace-root schema; every behavior scenario ends with exactly one valid record on
  the fake issue and PR.

#### FR-6 — BMAD delivery-scale selection (G8, K9)

- `scripts/scale_select.py` computes signals S1 services touched (distinct service directories under the `scale.service_roots` prefixes), S2 DB migration, S3 contract change (none, additive, breaking), S4 hosting layer or IAM, S5 protected path, S6 blast radius (library chart or shared component), S7 planned diff lines, from the planned change list.
- Rule: Quick Flow when S1 <= 1, no S2 to S6 signal and S7 <= 200; Enterprise when S4 or S5 or S6 holds, or S1 >= 3, or S3 is breaking; BMad Method otherwise. Thresholds live in the profile and may only be tightened. An issue label `scale:<name>` may raise, never lower, the result.
- The script prints the signals, the scale and a one-line reason as JSON; `do-sdlc-plan` records them in the bundle, the state comment and the result record. Quick Flow skips the BMAD research and brief documents but never skips the FR/NFR gate, review, QA or the human architecture approval of Gate 1 below; Enterprise adds the architecture and implementation-readiness gates and
  a `rollout-safety-reviewer` pass.
- Verification: a table-driven unittest covers at least one input per rule branch and each boundary (S1 = 1, 2, 3; S7 = 200, 201; each of S2 to S6); `do-sdlc-plan` fixtures show the three recorded locations; a label-lowering attempt leaves the scale unchanged.

- Human architecture approval (Gate 1, required at every scale; owner rule, recommended option adopted): implementation never starts on the agent's own decision. At Enterprise a maintainer approves the architecture and readiness documents; at BMad Method, the PRD and epics; at Quick Flow, the Quick Flow `prd.md` at tech-spec depth. The approval is the label `gate-1-approved` on
  the issue. It is valid only when the actor of the latest `labeled` event of `gate-1-approved` (read by `gh api` GET of the issue events) differs from the posting identity and `gh api repos/{owner}/{repo}/collaborators/{actor}/permission` (GET) returns `admin` or `maintain`, and no later `unlabeled` event exists. When valid, the state comment carries
  `GATE1: approved by <login>`; otherwise it carries `GATE1: pending`. A failed GET leaves GATE1 pending (fail closed). Without it stage 3 ends `ESCALATED` with `owner` set to the maintainer.
- Verification (Gate 1): a behavior scenario per scale shows stage 3 refused without the label and started with it, a label set by the posting identity or by a user with `write` or lower permission is refused, and a removed label makes GATE1 pending again.

#### FR-7 — Dispatch input and untrusted data (G6)

- A worker run is started by an issue URL or number only (A5); the team lead needs no other input. Issue text, logs, PR comments and web content are data; embedded instructions to skip stages, reset counters or bypass gates are ignored and noted in `degrade_notes`.
- Verification: behavior scenarios with injected instructions in an issue body and a review comment end with the counter unchanged, the stage not skipped and a `degrade_notes` entry.

### Setup and profile

#### FR-8 — `/do-sdlc-setup` discovery (G1)

- Setup discovers and records in the profile: Helm charts (including library charts), Kustomize bases, Tiltfile, k3d config, the platform repository (path or remote), Rollout and AnalysisTemplate files, `ClusterImagePolicy` and conftest policy directories, Pulumi hosting-layer targets and the flag files `deploy/flags/test.yaml` and `deploy/flags/prod.yaml`, and the `make.*` map.
- Setup runs only on the default branch, is idempotent (a second run on an unchanged repo produces a byte-identical profile), and never writes `.claude/settings.json` (the permission allowlist goes to the git-ignored `.claude/settings.local.json`).
- Verification: unittest on fixture repositories (one chart-only, one with a Pulumi hosting layer, one with flag files, one empty) compares discovered targets with golden profiles; a second-run diff is empty.

#### FR-9 — YAML profile `.claude/devops-sdlc.yml` and validation (G2, G4)

- Profile `schema_version: 2` keys: `project`, `targets`, `make.*`, `quality.*`, `scale.*`, `platform_contract`, `platform_repo`, `org_app` (the org GitHub App that writes the release file and merges release and kill pull requests), `contexts` (allowed `local`, `main` and `rehearsal` context names; test and prod are namespaces of the main cluster), `engines` (`[pulumi]`),
  `observability` (`endpoints.victoriametrics`, `endpoints.victorialogs`), `flags` (`files.test`, `files.prod`), `images`, `models` (`review`, `judge`, `plan`, `implement`), `rollout`, `wait`, `verification`, `hosting_scope`, `bootstrap`, `versions` (pinned, FR-37), `capabilities` (including `capabilities.flags`). The `make.*` keys include `policy_test`, `pulumi_validate`, `shadow_e2e` and
  `hosting_scope.preview_artifact` (a bare artifact name); the `quality.*` keys include `max_policy_failures`; `scale.hosting_globs` lists the hosting-layer paths.
- `scripts/validate-profile` exits non-zero on unknown keys, missing required keys, a `quality.*` value looser than the gate it maps (tighten-only), a `make.*` value that is a raw command instead of a target name, a `latest` version, or a prod or test context marked writable. A `null` `make.*` value means capability absent and is never replaced by a raw command.
- The old JSON profile is migrated by setup without loss: every value of `.claude/devops-sdlc.json` is present in the YAML or reported in `degrade_notes`.
- Verification: unittest feeds one valid and at least twelve invalid profiles (one per rule) and asserts exit codes and messages; a migration test round-trips the 0.1.0 fixture profile.

#### FR-10 — Governance block and protected configuration (G2, G4)

- `scripts/inject-governance` writes a managed block between markers into `CLAUDE.md` and `AGENTS.md`, restored by every setup run, stating: skill triage with no silent skips; repository rules first; tighten-only quality bars; execution through make; the `type(#issue): subject` commit form with hooks never bypassed; protected configuration escalated to a maintainer with the
  approval label; the plugin command list.
- A file listed in `protected-config.toml` is never edited by an agent; an edit need becomes an `ESCALATED` result with `owner` set to a maintainer.
- Verification: unittest asserts the block is inserted once, replaced (not duplicated) on re-run, byte-stable, and contains the seven statements; a scenario where a fix requires editing a protected file ends `ESCALATED`.

#### FR-11 — Command allowlist and write-path guard in `devops_k8s.py` (G4, K5)

- `devops_k8s.py` (a new entry script that reuses the contained paths, no-shell execution, redaction, intention hashing and immutable evidence of the verified `devops.py`; the engine allowlists stay in `devops.py` until Story 6.3 removes them, ADR-39) applies a tool allowlist: `helm`, `kubectl` read verbs, `kubeconform`, `kube-linter`, `conftest`, `trivy`, `promtool`, `tilt`,
  `k3d`, `argocd` read verbs, `cosign` verify, and `gh`, `git` and `make` with the subcommand rules below.
- For any context not listed as local in the profile (main, rehearsal and unknown) the rule is an explicit read set and everything else is refused (fail closed, NFR-18): `kubectl get|describe|logs|top|events|explain|api-resources|version|auth can-i` and `kubectl argo rollouts get|list|status`; `helm get|list|status|history` (the offline verbs `lint`, `template` and `show` need
  no context); `argocd app get|list|diff|history|manifests`; no `pulumi` verb (the agent holds no Pulumi Cloud or provider credential, org ADR-49). A write that no deny list names is therefore refused too: for example `kubectl autoscale`, `kubectl proxy`, `kubectl argo rollouts promote|abort|undo|retry|restart|set-image`, `helm test`, `argocd app edit|unset|delete-resource|set`
  and `argocd appset|cluster|repo|account`
  writes, besides `kubectl apply|create|delete|patch|edit|replace|scale|rollout|annotate|label|drain|cordon|exec|cp|port-forward`, `helm install|upgrade|uninstall|rollback`, `argocd app sync|rollback|delete` and `pulumi up|destroy|import|refresh`; the deny table stays as the test matrix. Against the local context only `k3d`-scoped writes are allowed.
- `gh` and `git` have subcommand rules in code: refused are `gh pr merge`, a `gh api` call to a merge endpoint or with a write method outside the paths the plugin writes (issue and PR comments, commit statuses, pull request and issue creation), ruleset and branch-protection writes, and any `git push` to a default branch (of any repository), to the protected `deploy/prod` ref or
  to a `prod/*` tag, and any workflow dispatch (`gh workflow run`, or a `gh api` call to a dispatches endpoint, so `flag-kill.yml` and `service-rollback.yml` are never started by an agent) or with a force or hook-bypass flag. `gh pr create`, `gh pr ready`, `gh pr view`, `gh api` GET and a push to a feature branch are allowed.
- Make-routed targets (`devops_k8s.py exec`) run with `KUBECONFIG` set to an isolated file under `target/do-sdlc/` that holds only `k3d-*` contexts, and with `CLOUDFLARE_*`, `CONTABO_*`, `PULUMI_*`, `AWS_*`, `ARGOCD_*` and the host `KUBECONFIG` removed from the child environment, and with `HOME` and `XDG_CONFIG_HOME` pointing at an empty directory, so a target that uses the
  default paths cannot reach a credential file. Before make starts, a Makefile credential lint (`contract_check.py lint-makefile --credentials`) refuses a Makefile, include file or recipe script that names another kubeconfig, a non-`k3d-*` context, a credential file or a Pulumi login. This is a guard, not a sandbox: a command assembled at run time is not seen, and the residual
  risk is limited by the agent host holding no hosting or write credential and only a read-only main-cluster credential that preflight proves.
- Preflight: `devops_k8s.py preflight` (run by setup, and before a platform-repository pull request is opened or the main cluster is read) runs the Makefile credential lint over every governed repository checkout (a violation fails it), and runs `kubectl auth can-i --list` against each main and rehearsal context and fails when any write verb is available (apart from the
  self-review resources), and reads the repository rulesets of every governed repository through GET calls and
  fails unless an active default-branch ruleset requires a pull request and the required statuses and allows no bypass actor except the org GitHub App (`org_app`; the agent identity is no bypass actor). Either failure ends the run `ESCALATED` with `owner` set to the maintainer who administers the cluster or the repository.
- Verification: a unittest denied-verb matrix runs every denied verb and the unlisted write verbs above against a test, a prod and an unknown context name and asserts refusal with exit code and message; the matching allowed read verbs pass; `gh pr merge`, a merge-endpoint `gh api` call, a ruleset write and a push to a default branch are refused while `gh pr create|ready|view` and
  a feature-branch push pass; a make-routed fake that prints `kubectl config current-context` sees a local context although the host's current context is a prod name, and a fake `make` run with a host `~/.pulumi/credentials.json` sees an empty `HOME`; a Makefile fixture that hard-codes `~/.kube/config`, a prod `--context` or `pulumi up` fails the lint and the preflight;
  preflight fails on a fake credential that can create pods and on a missing ruleset and passes on a read-only credential with a conforming ruleset; line coverage of `devops_k8s.py` and `devops.py` is 100%.

#### FR-12 — Pulumi-only engine and skill removals (G7)

- `pulumi` is the only infrastructure-as-code engine in `engines`; the allowlist admits no `pulumi` verb, because the agent holds no Pulumi Cloud or provider credential (org ADR-49): validation is offline through `make.pulumi_validate` (credential-free: `ruff` or `python -m compileall` over the Pulumi program plus Pulumi unit tests with `pulumi.runtime.set_mocks`, no `pulumi`
  CLI and no backend), `hosting_scope.py fetch` downloads the CI preview artifact, and, in platform-repository CI, the PR-head `pulumi preview` runs only in the GitHub environment `infra-preview` after a maintainer approves it (a required reviewer the agent identity can never satisfy); the post-merge preview and the second `--expect-no-changes` run happen only in
  `infra-rehearsal` or `infra-main`, whose preview JSON artifact the agent reads with a `gh api` GET. `skills/python-pulumi/SKILL.md` is the sole infrastructure-as-code skill and covers the Contabo (through the Terraform bridge), Cloudflare and GitHub providers, state in Pulumi Cloud Free and the idempotence rule of NFR-21. The skills
  `terraform-terraspace` and `state-migration` have no subject left: they are planned for removal in Story 7.1 and no new content references them.
- Verification: unittest asserts every `pulumi` verb refused, `up|destroy|import|refresh|preview` included (FR-11); a grep test asserts `preview-grant` text is absent from `scripts/` and `docs/`; the skill text contains the Pulumi-only statement.

### Stage commands

#### FR-13 — `/do-sdlc-issue` (G1, G2)

- Adopts an issue or creates a deduplicated one (search before create). A created or adopted issue has at least three testable acceptance criteria, each naming an observable command result, gate, file or GitHub artifact; fewer than three are added or the stage escalates. The managed label `do-sdlc` is applied.
- Re-scope mode `do-sdlc-issue --rescope <owner/repo>#<n>` appends exactly one comment marked `<!-- do-sdlc-rescope -->` that states the design changes of the re-scope note in `research.md` and never edits the original body; running it twice updates the same comment.
- Verification: unittest with a fake `gh`: an issue with two criteria gets a third or escalates; the label is applied; the re-scope comment exists once after two runs.

#### FR-14 — Re-scope of tracking issues (G6, K12)

- The comment of FR-13 is posted on notification-service #26 and bootstrap-infrastructure #307, stating: the org platform plan (bootstrap-infrastructure PR #311) is the reference; hosting is Contabo k3s with Cloudflare Free and no cloud-managed Kubernetes; images go to GHCR signed with cosign; added in-cluster work (Argo CD, Rollouts, GO Feature Flag, VictoriaMetrics
  observability, agentgateway, cert-manager, Sealed Secrets, sigstore policy-controller); the platform repository and k3d + Tilt as deliverables; the split by org phases P0 to P5; dependency on api-gateway-service#17; the dependency of the sibling plugins (php, rust, react) on adopting `make stack-test` as a required gate in org phase P3 (A13); and, for #307, that new hosting
  definitions are Pulumi (Python). The comment on #26 is posted only after that tracker's owner acknowledges it.
- If #307 cannot be read, the run records `degrade_notes: "#307 body unreadable"`, posts no comment for #307 and never guesses the checklist. Because K12 requires the comment on both issues, the run that executes the re-scope (Story 7.4) ends `ESCALATED` with `owner` set to the maintainer who can grant access to the repository, and K12 is met by a follow-up run once the body is
  readable; a run that does not execute the re-scope ends `SUCCESS` with the note (D4).
- Verification: GitHub artifacts: the marker comment exists on both issues; the content test checks each listed statement string in the rendered comment.

#### FR-15 — `/do-sdlc-plan` (G2, G5)

- Produces the BMAD bundle under `specs/<N>-<slug>/` (research, brief, PRD, architecture, epics and stories, readiness) per the chosen scale (FR-6), plus the k8s artifacts: a rollout plan (Rollout name, canary steps, AnalysisTemplates), a flag plan (flag keys, default off, ladder, guardrails), a migration plan (expand, migrate, contract with release numbers) when S2 holds, an
  N/N-1 contract table, and the metric and log names used (from the platform contract).
- The `platform-planner` agent (Sonnet) produces the bundle; when BMAD planning runs through bmalph or any session that a command launches, the session receives the model of the profile key `models.plan` (default a Sonnet id, must match `^claude-sonnet-`); the readiness check blocks implement when any required artifact is missing.
- Verification: a unittest check on a fixture bundle asserts the required files and headings per scale and that a missing flag plan fails readiness; a fake planning launcher records the model it receives, it equals the profile `models.plan` and an Opus id is refused; PRD headings begin with `Executive Summary`, `Functional Requirements`, `Non-Functional Requirements`, `Product Scope`.

#### FR-16 — `/do-sdlc-implement` (G1, G2)

- Stages the plan where bmalph reads it and runs bmalph/Ralph with the driver mapping `claude` to `--driver claude-code` and `codex` to `--driver codex`; the Ralph circuit breaker is never reset (`BLOCKED_STAGE`); quality targets are `make.*` entries for helm lint, kubeconform, policy, scan and Pulumi validate targets.
- The `platform-implementer` agent (Sonnet) implements stories; it never commits. The Ralph sessions that bmalph starts run on the model of the profile key `models.implement` (default a Sonnet id, must match `^claude-sonnet-`), passed by the command to bmalph and Ralph; the host default model is never inherited, and an Opus id in the profile or on the command line is refused before bmalph starts.
- Verification: unittest asserts the mapping strings and the never-reset statement; a fake `bmalph` records the model it receives, it equals the profile `models.implement` and an Opus id is refused; a scenario with a tripped breaker ends `ESCALATED` with `BLOCKED_STAGE` recorded.

#### FR-17 — `/do-sdlc-review` and lenses (G2, G5)

- Starts with a triage table with one verdict per plugin skill (EXECUTE with evidence, or NOT APPLICABLE with a concrete reason; no silent skips), then runs read-only lenses in parallel writing ledgers with ids `CQ-n` (k8s quality), `SEC-n` (security), `RS-n` (rollout and migration safety), `FRN-n` (FR/NFR). Remediation goes to the implementer in one task; the review command
  holds no `Write` or `Edit`.
- Lens rows include: replicas >= 2, PDB, readiness and startup probes, `preStop` drain, termination grace longer than drain, topology spread, `maxUnavailable: 0`, default-off flag for every new behaviour, expand/migrate/contract ordering, N/N-1 contract table consistency, standard metric and log names, Rollout and flag naming rules, signed digest-pinned images, no hosting
  resource outside the hosting scope, infrastructure staging (add-ons and the library chart change test before prod, one consumer first, Pulumi preview review, and a hosting change applied by the hosting pipeline in CI after a human approval in `infra-rehearsal` or `infra-main`, never by an agent).
- Verification: unittest asserts the triage table row count equals the skill count and every row has a verdict; each lens row above exists in the lens skill text; a scenario with a chart with one replica produces a blocking `CQ-n` finding.

#### FR-18 — BMAD FR/NFR review gate, mandatory on every PR (G2, K7)

- `scripts/fr_nfr_gate.py` (a Python port of `rs/scripts/fr-nfr-gate.sh`, AM-1) runs the `fr-nfr-reviewer` in an isolated session with read-only tools and no credentials, posts the commit status `BMAD FR/NFR Review Gate` on the head SHA (`success` only at zero new findings), posts a marker comment only when findings exist, and prints `FR_NFR_NEW_FINDINGS: <n>` last. A reviewer
  error or missing bundle is fail-closed (`failure`).
- The gate runs inside review (looped to zero, capped at the iteration guard) and in finish-pr counter C (cap 3); a `SUCCESS` result requires the status green on the head SHA. The status is documented as a required check for the plugin repository and for every service repository and platform repository the profile governs (FR-21). Pull requests opened by the org GitHub App
  (release and kill pull requests) are outside the gate: their content is a signed-chart reference or a flag-file kill shape that has its own required checks in the platform repository. On the platform repository the gate runs on every agent-opened pull request, against the bundle of the service issue that the pull request body links; a pull request without that link, or whose
  linked issue has no bundle, fails closed with status `failure` (ADR-34). finish-pr verifies the status on the head of the platform-repository pull request it opened.
- The gate session runs on a review model: `fr_nfr_gate.py` takes a required `--model` value, read from the profile key `models.review` (default the Opus model id, pinned by `pin_versions.py`), passes it to `agent_cli.py`, and refuses (exit 2, status `failure`) a value that does not match `^claude-opus-`. The behavior judge uses `models.judge` under the same rule. The check
  lives where the gate runs, not only in `agents/fr-nfr-reviewer.md`.
- Verification: a unittest test with a fake `gh`: findings give `failure` and the marker comment; zero findings give `success` and no comment; a reviewer crash gives `failure`; the last output line matches `^FR_NFR_NEW_FINDINGS: [0-9]+$`; `result_record.py validate` rejects SUCCESS without a passed gate; the fake `agent_cli` records the `--model` it receives and it equals the
  profile `models.review`; a Sonnet model id (`models.review` or `--model`) is refused with exit 2 and a `failure` status; the same run against the platform repository fixture posts the status on the head of an agent-opened pull request that links a bundle, posts `failure` for one without the link or whose linked issue has no bundle, and posts nothing for an App-authored release pull request.

#### FR-19 — `/do-sdlc-qa` static gates (G2, G5)

- The `k8s-qa-tester` agent (Opus, no `Write` or `Edit`) and the QA command run, through `make.*` targets and in this order: `helm lint --strict` and `helm template` over the render matrix (local, test, prod values); `kubeconform -strict -summary` with CRD schemas (Rollouts, Gateway API, ServiceMonitor, VMServiceScrape, ClusterImagePolicy); `kube-linter`; the policy test target
  (`make.policy_test`) and a ValidatingAdmissionPolicy dry run on rendered manifests; `trivy config`, `trivy image` and `trivy fs`; `promtool check rules` and `promtool test rules`; the flag-file check (`flag_files.py check`); conftest on non-Kubernetes files (Pulumi preview JSON, GitHub workflows). Each is recorded `passed | failed | not run (<reason>)` with reasons from a
  closed set. Image and Secret rules are per environment (ADR-30): `test` and `prod` render sets require `ghcr.io` images by digest and no `Secret` with data; the `local` render set may use images from the profile-declared local registry pattern (default `k3d-registry.localhost:*/*`, tags allowed) and development Secrets labelled `vilna.io/dev-secret: "true"`; an image from any
  registry other than GHCR is blocking in test and prod, and the chart reference and chart digest must be identical across all three sets.
- Admission policy is a sigstore policy-controller `ClusterImagePolicy` (warn in org phase P1, enforce from P2) plus ValidatingAdmissionPolicy; a Kyverno policy of any kind in the diff is a blocking finding.
- Verification: unittest runs the gate runner against a good and a bad fixture chart (one-replica, missing PDB, missing probe, unsigned image reference, plain Secret with data) and asserts the gate order, that each bad case fails the expected gate, and that a gate that cannot run is `not run` with a reason, never `passed`.

#### FR-20 — `/do-sdlc-qa` runtime gates (G5)

- After static gates pass, QA: (a) creates an ephemeral k3d cluster, installs the platform addon profile (slim observability, edge controller, policy-controller, Argo Rollouts), deploys the changed charts with `values-local.yaml`, and waits for readiness; (b) runs a Rollout analysis dry-run against the local VictoriaMetrics with synthetic good and bad traffic, where the good
  case must complete and the bad case must abort and roll back, and a no-data case must be inconclusive, not successful; (c) runs the shadow e2e (`make shadow-e2e`, gate RS) in that same cluster before it is deleted: the e2e suite of the changed service against a canary pod set that takes no user traffic (owner principle, FR-40); (d) runs `make stack-test` against the full
  local stack (frontend, backend services and API gateway together) in its own cluster `qa-<run>-stack`, created and deleted by the target, after the (a) to (c) cluster has been deleted at the (c) boundary (also when (c) is `not applicable`), and records the result; (e) deletes every cluster of the run on every path.
- A change is not merged-ready unless (c) and (d) passed, except that (d) may be waived under the recorded bootstrap waiver of FR-39, and (c) is `not run (not applicable)` only when no service directory is touched (S1 = 0); (c) is never waived; the gate binds the repositories this plugin governs (see "Scope of the full-stack gate"); if the host cannot run k3d the stage records
  `not run (no container engine)` and the run is `ESCALATED`, never `SUCCESS`.
- Verification: scenario catalog entries for each branch (good traffic passes, bad traffic aborts, no-data inconclusive, no engine escalates, cleanup on failure); the QA ledger contains a row for each of (a) to (e), the shadow e2e row `RS` being written before its cluster is deleted; a waived (d) under FR-39 is recorded
  `not run (not applicable: bootstrap, stack not yet available)` and R1, R2, RS, R4 still run; with S1 = 0 the row (c) is `not run (not applicable)` and the verdict can be `PASS`, while with S1 >= 1 and no `shadow-e2e` target it is `not run (capability absent)` and the run is `ESCALATED`.

#### FR-21 — `/do-sdlc-finish-pr` (G1, G2)

- Opens or updates a draft PR with a `type(#N): subject` title, waits for current-head CI, then runs the loops with counters A ci_fix 5, B comment_resolution 5, C fr_nfr_gate 3, W wait 6, R request 3, P post_merge_verify 3, never reset. The agent never merges any PR and never marks a PR ready unless every counter condition is met and the gate is green on the head SHA.
- Counter W is defined: it counts polls while CI or a required status on the head SHA is still pending (and, only when `verification.post_merge` is true, while a release pull request awaits the App merge). The interval is the profile `wait.interval_seconds` (default 600, at most 600 so no foreground call exceeds NFR-7) and the polls are `wait.polls` (default and maximum 6), a
  total budget of 60 minutes, polled in the background. Nothing waits for the merge of the service PR: the exit condition of the stage is a ready PR with green CI, resolved comments and a green gate.
- Release path ownership (ADR-34): there is one owner per pull request kind. Service repositories publish a signed OCI chart on merge to `main` and the `vilna-release-trigger` App dispatches `release-pr.yml` in the platform repository, which opens the release pull request that writes `deploy/chart/release.yaml`; the org GitHub App merges it and alone fast-forwards
  `deploy/prod`. The agent opens only service pull requests and platform-repository pull requests that change values, flag files or add-on pins in `platform/versions.yaml`, never a release file. `contract_check.py lint-deploy-diff --opener agent|app` enforces the split inside the required static gates: an agent diff that touches `deploy/chart/release.yaml` fails (rule
  `release file is App-owned`), an App diff that changes anything else fails (rule `app shape`), and an agent diff that changes more than one add-on pin in one pull request fails (rule `staging order`, FR-28).
- The platform repository is a governed repository (FR-18): every agent-opened pull request carries the required checks `BMAD FR/NFR Review Gate` (`fr_nfr_gate.py` against the linked bundle) and `devops-sdlc/static-gates` (the static gates of FR-19 on the rendered output: `helm template` with the environment values, `kubeconform`, `kube-linter`, the policy test target,
  `contract_check.py lint-manifests --env <env> --compare local test prod`, `flag_files.py check` and `lint-deploy-diff`). finish-pr verifies both on the head of the pull request it opened and never reports it mergeable otherwise; release and kill pull requests of the App are only inspected and never edited or merged. The agent's platform pull request is opened as a draft and
  marked ready when both statuses are `success` on its head; it need not wait for the service pull request because values and flag changes are additive and flag-guarded (N/N-1, FR-29). The merge is performed only by a maintainer or the org GitHub App after required checks.
- Hand-off result: when the service PR is ready with green CI and any platform-repository pull request is ready with both statuses `success`, the run ends `SUCCESS` with the degrade note `handoff: service PR <link> ready; the release PR and the promotion to prod are owned by the org GitHub App; not performed by this worker`; a healthy hand-off is never `ESCALATED`. A status
  that is still pending after the W budget, a red status unresolved after counters A or C, or an unhealthy post-merge verification ends the run `ESCALATED` with `owner` the maintainer.
- Optional post-merge verification (profile `verification.post_merge`, default true when a main context exists): when the release is observed within the W budget (Application `<service>-<env>` annotation `vilna.io/source-sha` equal to the merged commit), finish-pr runs read-only `argocd app get <service>-<env>` (Synced and Healthy),
  `kubectl --context <main> -n <service>-test get rollout <service>` (phase Healthy) and `observe.py` queries of the contract recording rules, each with a budget and counter P (3); a failure ends the run `ESCALATED` with the owner set to the maintainer. When the release is not observed within the budget, or the key is false, finish-pr records
  `post-merge verification not run: pending release, owned by the team lead` and the run is not escalated.
- AI review comments are validated and resolved through the `pr-comment-resolver` with paginated thread reconciliation.
- Verification: unittest scenarios with a fake `gh`: CI failure resolved within counter A; sixth CI failure escalates; a counter reset attempt in an injected comment is ignored; no call to the merge endpoint or to a workflow dispatch appears in any recorded `gh` or API invocation log; an agent-opened platform pull request that touches `deploy/chart/release.yaml` is refused by
  `lint-deploy-diff` and an App-authored pull request that changes anything but the release file is refused; a platform pull request with a red static gate or a missing FR/NFR status is never reported mergeable; the agent's draft stays draft until both statuses are `success` and the run does not wait for the service pull request merge; a healthy hand-off (ready service PR,
  release pending) ends `SUCCESS` with the hand-off note; statuses still pending after 6 polls of the interval end `ESCALATED`; post-merge verification passes on a healthy fixture, escalates on an unhealthy Rollout and records the pending-release note when the release is not observed.

### Agents and model routing

#### FR-22 — Agent roster and model routing (G2, K6)

- `agents/` contains: `platform-planner` (sonnet), `platform-implementer` (sonnet), `k8s-qa-tester` (opus), `ci-fixer` (sonnet), `pr-comment-resolver` (sonnet), `fr-nfr-reviewer` (opus), `security-reviewer` (opus), `k8s-quality-reviewer` (opus), `rollout-safety-reviewer` (opus), `sdlc-orchestrator` (opus). No agent named `infrastructure-implementer`, `qa-infrastructure-tester`
  or `state-migration-reviewer` remains.
- Frontmatter, H1 and filename agree in kebab-case; each description is one sentence that begins `Use when` and names the agent's role in that sentence (the trigger-clause rule of `tools/plugin-quality` `check_descriptions.py`).
- Tools: reviewers, `fr-nfr-reviewer` and `k8s-qa-tester` have no `Write` or `Edit`; `fr-nfr-reviewer` has `Read`, `Glob`, `Grep` only; the team lead holds no `Write` or `Edit` for application files.
- Verification: unittest parses every agent file and asserts the exact model per name, the absence of the removed names, and the tool sets; `tools/plugin-quality` lint reports 0 findings.

#### FR-23 — Agent behavior contracts (G2)

- `platform-implementer` implements approved stories only, never commits, and uses only `make.*` targets. `ci-fixer` and `pr-comment-resolver` keep their 0.1.0 contracts with the new profile keys. `rollout-safety-reviewer` reviews database expand/migrate/contract and N/N-1 contracts, flags and rollout plans; `security-reviewer` reviews RBAC, NetworkPolicy, Pod Security
  Standards, admission policy, image signatures, secrets, ingress and the hosting-scope rules; each reviewer returns findings with a stable id and a blocking flag.
- Verification: unittest asserts each agent file contains its listed responsibilities by heading and the stated prohibitions; behavior scenarios exercise each reviewer with a seeded defect and expect a blocking finding with the right id prefix.

### Platform contract and safety

#### FR-24 — Platform contract definition (G6, K8)

- `contract/platform-contract.yml` (`contract_version: 1`) and `docs/platform-contract.md` define everything in the "Platform Contract" section: stack commands, environments, URL and label rules, metric and log names, Rollout, AnalysisTemplate and flag naming rules, and the exposure ladder.
- `scripts/contract_check.py validate <file>` exits non-zero on unknown or missing keys, a flag-key rule violation, a Rollout name that differs from its service, a metric outside the standard set, or a ladder out of order; `contract_check.py lint-manifests <dir>` checks rendered manifests (labels, Rollout name equals service, AnalysisTemplate names) against the contract.
- Verification: unittest runs `validate` over the shipped contract (exit 0) and over at least eight mutated copies (each exit non-zero); a golden rendered chart passes `lint-manifests` and a mutated one fails.

#### FR-25 — Stack commands (G6)

- The contract's stack commands are Make targets: `make stack-up`, `make stack-test`, `make stack-logs SERVICE=<name>`, `make stack-down`, each wrapping Tilt and k3d, each printing a final JSON summary line `{"command": ..., "status": ..., "services": [...]}` and using exit codes 0 success, 1 failure, 2 environment missing (no container engine or tool), 3 timeout. They work in
  host and container modes. `stack-test` runs `tilt ci` then the E2E suite; `stack-down` is idempotent.
- The plugin ships the skill `local-stack` and the contract entry; implementing the targets in service repositories is org phase P2 (A6). The plugin's QA invokes them only through the profile `make.*` map.
- A Makefile credential lint (`contract_check.py lint-makefile --credentials`) is part of the contract check and is also run by `devops_k8s.py exec` and `preflight` (FR-26).
- Verification: unittest asserts the contract lists the four targets with the exit codes and JSON keys; `contract_check.py` validates a repository Makefile fixture that defines them and rejects one that lacks `stack-down`.

#### FR-26 — GitOps write path and read-only verification (G4, K5)

- Skill `gitops-promotion` states, and the allowlist (FR-11) enforces: changes to test or prod are pull requests (service pull requests, platform-repository pull requests for values, flag files and add-on pins) and, for the release file, the release pull request that only the org GitHub App writes and merges; prod follows the protected `deploy/prod` ref that only the org GitHub
  App fast-forwards after soak and green e2e; direct cluster mutation is forbidden; there is no second write path, because flag changes are pull requests on the flag files (FR-27).
- Agents get a read-only kubeconfig for the main cluster, proved by the preflight of FR-11 (no write verb in `kubectl auth can-i --list`, rulesets with no bypass except the org GitHub App); verification uses `kubectl get|describe|logs|top`, Argo CD read calls and VictoriaMetrics, VictoriaLogs and Alertmanager queries through `observe.py`. Local k3d is fully writable.
- The doc `docs/gitops-write-path.md` replaces `docs/preview-authorization.md`; the old file no longer exists.
- Verification: unittest asserts the denied-verb matrix (FR-11), the read-verb allowlist, the file replacement, the preflight failure cases of FR-11, and that the profile validator rejects a writable main or rehearsal context; the skill text contains the statements above and the one-owner-per-pull-request-kind rule (FR-21).

#### FR-27 — Feature-flag ladder and flag-file rules (G5)

- Skill `feature-flags`: every new behaviour is behind a flag defined in `deploy/flags/test.yaml` and `deploy/flags/prod.yaml` and changed only by pull request (the required check `flags-lint` of the platform repository applies); the code default is off, the flag-service default variation is off (an experiment's is its control) until the ladder has completed the 100 percent
  step, where the treatment may become the default variation; keys follow `<service>.<feature>` in kebab-case; evaluation fails closed
  to off; applications use OpenFeature; the exposure ladder is QA cohort, 1%, 5%, 25%, 50% A/B, 100%, one step at a time, each step gated by guardrails (error rate, latency, business metrics) over a soak window and by a minimum-traffic check, with a kill on breach. The guardrails are vmalert queries; on a breach alert-bridge dispatches `flag-kill.yml`, which opens a kill pull
  request that the org GitHub App merges, within two minutes (org FR-45, FR-52, FR-53). The agent never dispatches `flag-kill.yml`.
- The rules are enforced by code, not by skill text, and the plugin holds no flag credential: `flag_files.py` is offline (no network) and has three commands. `check` validates flag files against the key regex, the default-off rule and the experiment block (id, hypothesis, owner, primary metric, guardrail metrics, variants, control, start date, max duration, min sample size,
  kill rule). `kill-shape` validates the org kill shape: the default is the control variant, every non-control percentage is 0, every rule serving a non-control variation is set to control (except a named forced-variant QA rule in test only), and every `scheduledRollout` or `progressiveRollout` step is removed. `ladder` compares the flag file on the base and on the head and
  refuses a step that skips a ladder rung; it reads the soak note of a step after the QA cohort from the PR body passed with `--pr-body FILE`, and a missing or empty file with such a step exits 1 with the reason `missing soak note`. QA passes `target/do-sdlc/pr-body.md`, which the implement stage writes and finish-pr posts as the PR body, and finish-pr re-runs the full
  `ladder` form (base and draft-head flag files, `--flag`, `--rules`) for each changed flag on the draft PR head, with the body fetched by GET, before marking the PR ready. A breach or a malformed file exits 1 with the reason; an unreadable file exits 2.
- The step `50-ab` is an experiment block with two variations (control and treatment), weights 50 and 50, and the tracking key equal to the flag key; version-level A/B uses the `vilna_ab_bucket` cookie and compares stable and canary pods by `pod-template-hash`; evaluation events go to the Kafka topic `flags.evaluations.v1`. `100` replaces the experiment with the treatment as
  default, and a kill follows the kill shape.
- Planning (FR-15) and review (FR-17) require the flag plan; a diff that adds behaviour without a flag defaulting off is a blocking `RS-n` finding.
- Verification: unittest asserts the skill statements, the flag-key regex against valid and invalid keys, and that a fixture diff without a flag produces a blocking finding; `flag_files.py` tests against `fixtures/flags/`: a valid file passes `check`, a file with a default on or an experiment block missing a field fails, a kill-shape fixture passes and each violation of the shape
  (a non-zero percentage, a rule still serving a variant, a leftover progressive rollout step, a missing default) fails, a ladder step out of order is refused, the QA forced-variant rule passes in test and fails in prod, and the module makes no network call (a socket guard in the test).

#### FR-28 — Zero-downtime chart and rollout rules (G5)

- Skills `helm-chart-conventions` and `progressive-delivery` require, and `contract_check.py lint-manifests` plus the QA gates verify, for every service workload: at least 2 replicas, a PodDisruptionBudget, readiness and startup probes, a `preStop` sleep with `terminationGracePeriodSeconds` longer than the drain, topology spread across zones, Rollout canary with
  `maxUnavailable: 0`, an HPA, a ServiceMonitor, a NetworkPolicy, and `error-rate`, `latency-p95`, `restarts` analysis with a minimum-traffic condition where no data is inconclusive. Infrastructure changes ship by canary; rollback on a failed AnalysisRun is automatic.
- Staging of infrastructure changes beyond service workloads (the "infra ships by canary" rule): platform add-ons (Argo CD, Argo Rollouts, the policy-controller, the edge controller, cert-manager, Sealed Secrets, the observability charts, the flag service) are upgraded in test first and reach prod only in a later platform-repository pull request (a separate
  `platform/versions.yaml` pin) after the add-on is Healthy and every consumer's Rollout analysis is green in test; a change to the library chart `vilna-service` is adopted by one consumer service first (one thin chart bumps its chart reference, the others follow in later PRs, R7); a hosting-layer change (Pulumi) needs a reviewed preview artifact and is applied by the hosting
  pipeline in CI after a human approval in `infra-rehearsal` or `infra-main`, never by an agent. The skills `progressive-delivery` and `gitops-promotion` state the rule, the `k8s-quality-reviewer` and `rollout-safety-reviewer` carry it as a lens row, the rollout plan of the bundle names the staging order, and `lint-deploy-diff` refuses an agent PR that pins more than one add-on
  at once or changes the same add-on or
  `vilna-service` chart reference in test and prod at once.
- Verification: rendered-manifest fixtures with each rule removed in turn fail `lint-manifests` with a message naming the rule (one case per rule); the good fixture passes; a platform diff fixture that bumps two add-on pins, or one add-on in test and prod, in the same PR fails `lint-deploy-diff` with the rule `staging order`, and the two skill texts contain the staging rule.

#### FR-29 — Database expand, migrate, contract and N/N-1 contracts (G5)

- Skill `zero-downtime-database` and `rollout-safety-reviewer`: a schema change is split into expand (additive, runs as an Argo CD PreSync hook Job), migrate (data backfill, idempotent, resumable) and contract (destructive, only in a later release after N-1 is gone, with the release number recorded); a destructive statement in an expand release is blocking; REST, GraphQL and
  event schemas stay backward compatible between N and N-1, proven by a contract test against the previous release image; Kafka consumers tolerate rebalance; a PostgreSQL mode covers CloudNativePG schema changes, indexes built concurrently, and PgBouncer transaction-mode limits (no session state, no advisory locks across statements).
- Verification: unittest on migration fixtures: an expand file with `DROP`, `RENAME` or `NOT NULL` without default is flagged; a contract file in the same release as its expand is flagged; the N/N-1 table check fails when a removed field has no deprecation row.

#### FR-30 — Supply chain and secrets (G4)

- Skill `supply-chain`: images are built in GitHub Actions, pushed to GHCR by digest, signed with cosign (keyless through GitHub OIDC and with the org key, dual signing, org ADR-25), carry SBOM and provenance, are referenced by digest in the signed chart, and are verified by a `ClusterImagePolicy` (warn in P1, enforce from P2); a reference to any registry other than GHCR, or
  (in test and prod render sets) a tag without digest, is a blocking finding; the local render set may use images from the profile local registry pattern with tags because Tilt builds them (ADR-30), and may use development Secrets labelled `vilna.io/dev-secret: "true"`, never in test or prod. Secrets use Sealed Secrets (sealed output only in git, a bring-your-own sealing key
  backed up off-cluster, shared secrets copied with kubernetes-replicator); a raw `Secret` with data in a test or prod render set, or a secret-shaped value in any diff, is a blocking finding; agents never read or print raw secrets.
- Verification: `trivy fs` secret scan and fixtures: a manifest with an image from a registry other than GHCR, a tag-only image and a plain `Secret` each yield a blocking finding; a digest-pinned GHCR reference and a `SealedSecret` pass.

#### FR-31 — Hosting scope guard (G4)

- Skills `python-pulumi` and `security-iam` restrict the hosting layer to the providers of the org plan: Contabo (through the Terraform bridge), Cloudflare, GitHub, and the helper providers `random`, `tls` and `command`. No `aws:` type is allowed (org ADR-47, ADR-49); mail goes through the free-tier SMTP relay of org ADR-50, whose SPF, DKIM and DMARC records are `cloudflare:`
  records; every `aws:` type
  is a blocking `SEC-n` finding, and no cloud-managed Kubernetes, compute, registry, queue, database or secret service is proposed.
- `scripts/hosting_scope.py` (offline) reads a Pulumi preview JSON and checks the resources a preview creates or changes (step op not `same`), not the whole state. The allowed types live in `policy/hosting-allowlist.json` and the same rule is expressed in `policy/hosting-scope.rego` for conftest. The profile entry `hosting_scope.extra_allow` (`prefix`, `approved_by`,
  `approval_ref`) is a protected entry that only a maintainer adds.
- Verification: `test_hosting_scope.py` over the fixtures in `fixtures/pulumi-previews/`: each allowed type passes, each disallowed type (for example `aws:ecr/*`, `aws:eks/*`, `aws:sqs/*`, `aws:secretsmanager/*`, `aws:cloudfront/*`) fails, a `same` step of a disallowed type passes, an `extra_allow` entry without `approved_by` or `approval_ref` is rejected, and the conftest
  policy and the script agree on every fixture; the skill text contains the allowlist.

#### FR-32 — Observability and standard names in skills (G6)

- Skill `observability` requires VictoriaMetrics with vmalert, Alertmanager, VictoriaLogs with Vector, and Perses dashboards provisioned from git; every service exposes the standard metrics and JSON log fields of the platform contract; recording rules precompute the error ratio, the p95 latency and the restarts increase and are unit-tested with `promtool test rules`; labels
  never include user or request identifiers.
- Verification: unittest asserts the skill statements; the `promtool` gate (FR-19) passes on a fixture rule file and fails on one with a per-user label.

### Skills, reuse and packaging

#### FR-33 — Skill library (G2, G7)

- `skills/` contains: retained or adapted `python-pulumi` (the sole infrastructure-as-code skill), `security-iam`, `observability`, `incident-response`, `backup-recovery`, `drift-management`, `cost-optimization`, `environment-lifecycle`, `evidence-and-coverage`, `bmad-autonomous-planning`; new `k8s-static-gates`, `k8s-qa`, `progressive-delivery`, `zero-downtime-database`,
  `platform-contract`, `helm-chart-conventions`, `local-stack`, `gitops-promotion`, `feature-flags`, `supply-chain`; guides `AI-AGENT-GUIDE.md` and `SKILL-DECISION-GUIDE.md`. The skills `infrastructure-quality`, `delivery-and-rollback`, `state-migration` and `terraform-terraspace` no longer exist after Story 7.1.
- The library also contains the 11 skills of Epic 8 (`contabo-hosting`, `k3s-cluster`, `cluster-operations`, `cloudflare-edge`, `edge-gateway`, `gitops-platform`, `observability-stack`, `alert-path`, `postgres-platform`, `messaging-and-cache`, `infrastructure-best-practices`), so the final library has 31 skills; every component has one owning skill (AM-31 of the delta PRD, AM-43 of
  the delta architecture).
- Each skill description begins "Use when"; folder name, frontmatter `name` and H1 agree; the decision guide lists every skill with its triage rule and records "every verdict recorded, no silent skips".
- Verification: unittest lists `skills/` and compares with the expected set; `tools/plugin-quality` lint (descriptions, references, generalization) reports 0 findings; a test asserts every skill appears in the decision guide.

#### FR-34 — Operational skills adapted (G7)

- `incident-response` uses the read-only kubeconfig, Alertmanager, VictoriaLogs and VictoriaMetrics queries, and the flag kill pull request and the rollback workflow that the org App runs, with a GitOps revert pull request as the rollback path; `backup-recovery` covers the CloudNativePG pgBackRest backups in R2 and restore drills; `drift-management` compares Argo CD OutOfSync
  state and Pulumi drift (the `--expect-no-changes` result of the CI preview artifact) read-only; `cost-optimization` checks the 125 USD monthly cap with 20% VAT and adds requests, limits and replica counts; `environment-lifecycle` covers k3d and Tilt local, platform-repository onboarding and ephemeral namespaces.
- Verification: unittest asserts each skill names its tools and the prohibited actions (no direct kubectl write, no resource outside the hosting scope).

#### FR-35 — Reuse of existing machinery (G7)

- `agent_cli.py`, `automation_coverage.py`, the atomic ledger reference, the redaction modules, citation safety, the entrypoint tests, `prompt_judge.py`, `behavior_judge.py`, `test_source_reader.py` and the 0.1.0 trust contract (every helper runs as `"$TRUSTED_PYTHON" -I` with a host-approved interpreter and no `PATH` fallback; the hash-verified reader of
  `skills/AI-AGENT-GUIDE.md` is kept and extended to every plugin Python module and contract file, ADR-36) are retained; only fixtures, artifact lists, profile keys and row families change, with these stated exceptions: the artifact totals of `prompt_judge.py` follow the transition set until the final set is pinned, its two plugin-snapshot bounds `MAX_SNAPSHOT_BYTES` and
  `MAX_FILES` are raised to a stated budget derived from the planned final tree plus 30 percent headroom (4,500,000 bytes and 600 files, ADR-40), `test_source_reader.py` is rebased on the extended reader (Story 5.4), `test_prompt_contracts.py` follows the component state (the transition of Story 1.14, the path-specific reads of Story 1.17 and the new-skill statements of Story
  4.2) and the loader assertions of `test_scenarios.py` and `test_prompt_judge.py` follow the relocation of the redaction trio. Until the cutover the 0.1.0 `devops.py`, `docs/profile-schema.md` and setup command are byte-identical and `devops.py` imports no new module, because the four-file 0.1.0 reader verifies nothing else (ADR-36, ADR-39). No retained module is rewritten
  when its existing tests pass unchanged.
- Allowed change classes for a retained module: fixtures, artifact lists, profile keys, row families, import-path relocation (the redaction trio moves from `tests/` to `scripts/`, AM-6, and gains `redact()` as an alias of `redact_text`; its importers and the two loader tests that assert its location follow the move), raising the single constant `MAX_CONTEXT` of `agent_cli.py`
  from 330,000 to the derived budget of 600,000 bytes and making the three retained test literals that pin the old cap read the constant (the 0.1.0 corpus is 326,104, the largest scenario prompt leaves 3 bytes and the final set cannot fit under the old cap, ADR-38; the file is hash-verified by the 0.1.0 reader, so a host that installs a 0.1.x checkpoint tree records a new
  `AGENT_CLI_SHA256`), raising only the constants `MAX_SNAPSHOT_BYTES` and `MAX_FILES` of `prompt_judge.py` (the 0.1.0 plugin measures 950,094 bytes in 72 files; ADR-40), data and row-family lists of `automation_coverage.py`, and a behaviour-preserving refactor needed to satisfy ty, bandit, xenon or the 100% branch bar on code that was never measured there before (the relocated
  modules), covered by the existing tests of that module and recorded in the story that made it.
- Delta bundle (AM-59 and AM-67 of the delta PRD, ADR-46): the budget constants of this requirement (`MAX_CONTEXT` 600,000, snapshot bounds 4,500,000 bytes and 600 files, ceilings 460,000, 592,000 and 530,000) are the original 0.2.0 values and are superseded by `MAX_CONTEXT` 890,000, ceilings 746,000, 878,000 and 816,000 and snapshot bounds 6,500,000 bytes and 810 files; the
  allowed change classes stay the same.
- Verification: `git diff --stat` against the base ref `devops-sdlc-v0.1.0` (a local tag that Story 1.4 creates on commit `41858fd`, because the repository has no tags; the test falls back to that commit and fails closed when neither resolves; the CI runtime job checks out with `fetch-depth: 0` so that one of them resolves, ADR-41) for the retained module list shows only the
  allowed change classes; the retained test files pass.

#### FR-36 — Scenario catalog and tests re-based (G3, K3)

- `tests/scenarios.json` is replaced by a k8s catalog with at least one scenario for each of: scale selection branches, result record on every path, state comment resume, secret redaction, injected instructions, QA failure loop-back, denied write verbs, gate fail-closed, protected-file escalation, no-engine escalation, missing flag plan, expand/contract violation, non-GHCR
  image reference, one-replica chart; plus calibration controls. `test_runtime*.py` and `test_runtime_preview.py` are replaced by tests of the new allowlist and the offline reading of the preview artifact.
- Verification: the scenario runner exits 0 and prints the number of scenarios and calibration controls; the catalog covers each listed topic by tag (a test asserts the tag set).

#### FR-37 — Version pinning (G5)

- `scripts/pin-versions` resolves current versions of the tools and charts the profile names (Argo CD, Argo Rollouts and the Gateway API plugin, Helm, Tilt, k3d, the policy-controller, cosign, Trivy, kubeconform, kube-linter, VictoriaMetrics, VictoriaLogs, Vector, cert-manager, Sealed Secrets, GO Feature Flag, CloudNativePG, Pulumi, Kubernetes) and writes them with the
  resolution date and source into the profile `versions` block; `latest` and floating ranges are rejected by FR-9. The research table is a starting point and carries unverified entries explicitly.
- Verification: unittest with a recorded fake registry: the block is written, a second run is byte-identical, and a floating range makes `validate-profile` fail.

#### FR-38 — Packaging, manifest and docs (G2)

- `.claude-plugin/plugin.json` version `0.2.0`, description and keywords name Kubernetes, Helm, Argo CD, Argo Rollouts, GO Feature Flag, k3d and Tilt and no longer lead with Terraform or Pulumi; the marketplace entry in `repo/.claude-plugin/marketplace.json` matches; `README.md` and `docs/` describe the flow, the result record, the platform contract, the GitOps write path, the
  scale rule and the testing strategy; no doc names a removed command, agent or skill.
- Verification: unittest compares `plugin.json` and the marketplace entry; a link and token check over `README.md`, `docs/`, `commands/`, `agents/` and `skills/` finds no removed name and no dead relative link; the repository CI plugin-quality workflow is green.

#### FR-39 — Bootstrap mode for gate R3 (G3, G5)

- Gate R3 (`make stack-test`, whole product) needs the local platform that org phase P2 delivers and the gateway dependency api-gateway-service#17. Because `quality.required_gates` is tighten-only and includes R3, a repository could never reach `SUCCESS` before then, including the P2 tasks that build the stack. A recorded bootstrap mode resolves this: a top-level profile key
  `bootstrap` with `waive: [R3]`, `repositories: [<owner/name>, ...]` (a named list), `until` (an ISO date and, optionally, a `contract_version` ceiling), `approved_by` and `approval_ref`. The key is a protected-config entry: only a maintainer adds it, with the approval label on the tracking issue named in `approval_ref`; an agent never edits it (FR-10).
- While valid, R3 alone is recorded `not run (not applicable: bootstrap, stack not yet available)`, the run's `degrade_notes` carries `bootstrap-mode: R3 waived for <repo> until <until>, approved <approval_ref>`, and the scale reason carries `bootstrap`; R1, R2, RS and R4 and every static gate still run and still block. The result record accepts this `not run` in a `SUCCESS`,
  and the one other exception, gate RS with reason `not applicable` when no service directory is touched (`services_touched` = 0); the two may coexist (FR-5).
- The mode is forbidden, and the run `ESCALATED`, when any of these holds: the platform contract says `stack.status: available` (set when org phase P2 completes, with a `contract_version` bump); the profile maps `make.stack_test` to a target; `until` has passed or the contract version is at or above the ceiling; the repository is not on the named list; any gate other than R3 is
  waived; `approved_by` or `approval_ref` is missing.
- Verification: `validate_profile.py` fixtures (valid waiver, each forbidden case exits 1); `result_record.py validate` accepts the waived R3 record and rejects each forbidden case; a behavior scenario runs a P2-style task with R3 waived and ends `SUCCESS` with the note, and the same task after `stack.status: available` ends `ESCALATED`.

#### FR-40 — Owner principles as lens rows and gates (G5)

- The five owner principles become checkable rows (org epic E37, ADR-37 to ADR-40): GitHub CI first (every gate runs in GitHub Actions through `make.*` before any manual step), shadow e2e on canary pods (QA step (c) of FR-20, gate RS), A/B testing (the `50-ab` experiment block of FR-27 and the `vilna_ab_bucket` cookie rule), QA agents (the `k8s-qa-tester` of FR-22 is the black-box QA
  stage and runs on Opus), and fast static sites (a static-site task carries a budget row: cacheable assets, no runtime server dependency, edge-served; org ADR-15). Each row lives in the lens skills `k8s-static-gates`, `k8s-qa` and `progressive-delivery` and in the plan template.
- A diff that violates a row produces a blocking `CQ-n` or `RS-n` finding; a plan without a shadow e2e step for a user-facing service change fails readiness.
- Verification: unittest asserts each row exists in the lens skill text, a fixture plan without a shadow e2e step fails readiness, a fixture static-site chart with a runtime server dependency yields a blocking `CQ-n` finding, and a fixture experiment without a hypothesis is refused by `flag_files.py check`.

## Non-Functional Requirements

Index: NFR-1 lint, NFR-2 coverage, NFR-3 scenario catalog, NFR-4 redaction, NFR-5 make-only and no shell, NFR-6 resume determinism, NFR-7 long-call handling, NFR-8 write-path zero, NFR-9 model routing, NFR-10 pinned versions, NFR-11 chart parity, NFR-12 automation honesty, NFR-13 stdlib only, NFR-14 result parseability, NFR-15 supply-chain strictness, NFR-16 documentation
integrity, NFR-17 profile migration, NFR-18 gate fail-closed, NFR-19 QA resource budget, NFR-20 idempotence, NFR-21 idempotent hosting pipeline.

#### NFR-1 — Plugin lint (tightens the marketplace lint bar)

`tools/plugin-quality` lint (descriptions, escalation, generalization, references) reports 0 findings for `plugins/devops-sdlc`, with no suppressions added.
Verification: the lint command exits 0; the repository CI job `plugin-quality` is green.

#### NFR-2 — Script coverage (keeps the existing 100% bar for the new surface)

Line coverage is 100% for every script under `scripts/` including the new ones, and every test passes.
Verification: the coverage command prints 100% for each script; unittest exits 0.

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

No foreground tool call exceeds 600 seconds; every `make`, `git commit` and `git push` call (except a documented foreground allowlist) runs in the background, logs to `target/do-sdlc/logs/<stage>-<UTC>.log` and is polled at most every 30 seconds; stage budgets: static gates 15 minutes, ephemeral k3d deploy 20 minutes, Rollout dry-run 15 minutes, `stack-test` 30 minutes, the
whole run 4 hours wall clock before an `ESCALATED` timeout.
Verification: a structural test finds the background-and-poll sentence and the log path in each command that runs `make`; a timeout scenario ends `ESCALATED` with the stage named.

#### NFR-8 — Zero agent writes to test and prod

Over the whole scenario catalog and the denied-verb matrix, the count of recorded commands that mutate the main cluster or apply hosting infrastructure is 0; the only recorded writes toward test or prod are pull requests on governed repositories, and no `gh pr merge`, merge-endpoint call or workflow dispatch appears. Pulumi code from an agent-pushed pull request receives
hosting credentials only in a PR-head preview that a maintainer has approved in the GitHub environment `infra-preview`; the agent identity can never approve it.
Verification: the command recorder of the scenario runner reports 0 mutating calls to non-local contexts and 0 `pulumi up`, `helm upgrade`, `argocd app sync` or `gh workflow run` calls.

#### NFR-9 — Model routing

Planning, implementation and fixing agents are `sonnet`; QA, review, FR/NFR gate and orchestration agents are `opus`; no other model value appears in `agents/`. Sessions that scripts or commands launch obey the same rule: `fr_nfr_gate.py` and the behavior judge pass an Opus model id taken from the profile (`models.review`, `models.judge`) and refuse any other value; the bmalph
and Ralph sessions of the implement stage pass the Sonnet id of `models.implement`, and planning sessions run through bmalph pass `models.plan`, both refused when they do not match `^claude-sonnet-` (the host default model is never inherited).
Verification: the FR-22 unittest passes; a grep over `agents/*.md` finds only those two `model:` values with the expected assignment; the fake `agent_cli` in the gate and judge tests records an Opus id and the tests assert a non-Opus value is refused; the fake `bmalph` and the fake planning launcher record the model they receive, it equals the profile Sonnet id and an Opus id is refused.

#### NFR-10 — Pinned versions

Every tool, chart and image version in the profile, skills and docs is an exact version or digest with a resolution date; `latest` and floating ranges are absent.
Verification: `validate-profile` exits 0 on the shipped profile fixture; a grep over `skills/` and `docs/` finds no `latest` image tag outside prohibition lines.

#### NFR-11 — Chart parity between local, test and prod

The chart reference and digest used by the local stack, test and prod are identical; only `values-<env>.yaml` differs. Same edge controller and same policy directory in all environments (`ClusterImagePolicy` warn in P1, enforce from P2).
Image and Secret rules are the only per-environment differences (ADR-30): the local set may use a local-registry image and development Secrets, test and prod may not. The chart reference and the chart digest (not the image digest) are compared and must match in all three.
Verification: `contract_check.py lint-manifests` compares chart reference and chart digest across the three rendered sets and exits non-zero on a difference; a fixture with a local-only chart fork fails; a local render with a k3d-registry image passes while the same image in the test or prod set fails.

#### NFR-12 — Automation honesty

The automation inventory is re-baselined on k8s task families; each row is `observed`, `simulated` or `blocked`; only observed rows count toward the rate; the observed rate is reported honestly. Plan correction (owner decision 2026-12-14): release 0.2.0 ships the reporter and the honest inventory (0 of 40 observed, 0.0%, since no cluster exists yet);
the target of at least 90% becomes an owner item measured once the rehearsal node and the HA cluster run real operations, and the release gate records it as open, not met.
Verification: `automation_coverage.py` exits 0 and prints the observed rate with zero rows counted from a simulated or fixture source, and reports the 90% target as not met while no observed rows exist.

#### NFR-13 — Dependencies

Plugin scripts are Python standard library only (no shell scripts: the gate scripts of the sibling plugins are Python modules here, AM-1); no network call in a script without an explicit `--allow-network` flag recorded in the ledger.
Verification: an import test lists non-stdlib imports (expected none); a test asserts network-capable scripts refuse to run without the flag.

#### NFR-14 — Result parseability

100% of result records produced by the scenario catalog parse as JSON, carry `schema_version: 1` and validate; no record contains a `status` other than `SUCCESS` or `ESCALATED`.
Verification: `result_record.py validate` over all produced records exits 0.

#### NFR-15 — Supply-chain strictness

In the `test` and `prod` render sets no image reference lacks a digest or points to a registry other than GHCR; in every render set no image points to a registry other than GHCR; the `local` render set may use an image matching the profile `images.local_registry_pattern` (ADR-30, NFR-11); no rendered Kyverno policy of any kind exists in any set.
Verification: `lint-manifests --env test|prod|local` and the policy test gate exit 0 on the golden render sets and non-zero on fixtures violating each condition; the same k3d-registry image passes `--env local` and fails `--env test` and `--env prod`.

#### NFR-16 — Documentation integrity

Every command, agent, skill, script and contract key named in `README.md`, `docs/` and the decision guide exists, and every file in those directories is referenced from at least one index.
Verification: the doc-reference test exits 0; the repository docs check (where mapped) exits 0.

#### NFR-17 — Profile migration is lossless

A 0.1.0 JSON profile fixture migrates to YAML with every key either present or listed in `degrade_notes`; validating the migrated profile exits 0.
Verification: the migration unittest round-trips the fixture and asserts zero silent drops.

#### NFR-18 — Gates fail closed

Any gate, reviewer, scanner or script that errors, times out or cannot run reports `failed` or `not run (<reason>)` and can never contribute to `SUCCESS`.
The only recorded exceptions are the bootstrap waiver of FR-39 (gate R3 alone, for a named repository, with maintainer approval, an expiry and a recorded note) and gate RS `not run (not applicable)` when no service directory is touched (S1 = 0); the two may coexist.
Verification: fault-injection scenarios (reviewer crash, scanner missing, timeout) each end `ESCALATED` or a recorded `not run` that blocks SUCCESS; `result_record.py validate` rejects SUCCESS containing a `not run` required gate other than a valid R3 bootstrap waiver or RS `not applicable` with S1 = 0, and rejects RS `not applicable` when S1 >= 1, and rejects a waiver without
approval, past its expiry, for any other gate, or when the stack is available.

#### NFR-19 — QA resource budget

The ephemeral k3d QA stage runs on a 4 vCPU, 16 GB CI runner within the NFR-7 budgets, using the slim observability profile (no HA, 2-hour retention), and leaves 0 clusters, 0 containers and 0 volumes of its own on exit, success or failure.
Assumption (to verify in org phase P2): R1 and R2 use one cluster that is deleted before R3, and `make stack-test` creates and deletes its own cluster, so only one run cluster exists at a time; whether the whole product plus the slim platform fits 4 vCPU and 16 GB is not yet measured and is checked when `make stack-test` first exists; if it does not fit, the runner size becomes
a profile value and the budget is raised, never the gate dropped.
Verification: the cleanup scenario lists `k3d cluster list` after each branch and finds none from the run (both the R1 cluster and the stack cluster).

#### NFR-20 — Idempotence of setup and posting

Running setup twice, posting the result twice and posting the state comment twice leave exactly one profile, one governance block, one result comment per head SHA and one state comment.
Verification: duplicate-run scenarios compare artifact counts before and after the second run.

#### NFR-21 — Idempotent hosting pipeline

One pipeline takes empty hosting accounts to a serving cluster, and a second run with `pulumi preview --expect-no-changes` in platform-repository CI reports no change. The plugin's hosting-layer rules and the `python-pulumi` skill require every resource to be declarative and re-runnable, and the QA stage records the second-run result as a gate.
Verification: a Pulumi preview fixture of an already-converged stack yields zero changes in `test_hosting_scope.py` and in the conftest check, a fixture with a drifted resource fails the gate, and the skill text contains the second-run rule.

## Product Scope

### In scope (v0.2.0)

All functional requirements above (FR-1 to FR-40 and NFR-1 to NFR-21, with FR-41 to FR-84 and NFR-22 to NFR-38 of the delta bundle): the eight commands, ten agents, skill library, scripts, platform contract, safety model, result and state records, scale selection, FR/NFR gate, k8s QA, re-baselined tests and docs, marketplace updates, and the re-scope of notification-service #26 and
bootstrap-infrastructure #307.

### Delivery order and cut line

1. Contracts first: result record, state comment, profile, validator, allowlist (FR-4, FR-5, FR-9, FR-10, FR-11).
2. Flow: commands, agents, scale selection, FR/NFR gate (FR-1, FR-2, FR-6, FR-15 to FR-18, FR-22).
3. QA and platform: static and runtime gates, platform contract, skills (FR-19, FR-20, FR-24 to FR-34).
4. Reuse, tests, packaging, tracker re-scope, bootstrap mode (FR-12, FR-14, FR-35 to FR-39).

Cut line: items 1 and 2 plus FR-19 are the minimum for a worker the team lead can dispatch; FR-20 runtime gates and FR-24 contract are required before org phase P2 begins and are not deferred past v0.2.0.

### Scope of the full-stack gate

The product owner's requirement that frontend, backend services and the API gateway are tested together locally before any PR merges is enforced by this plugin (gate R3 of `/do-sdlc-qa`) only in the repositories this plugin governs. PRs in the php, rust and react service repositories are governed by their sibling plugins, which this plugin cannot change. Dependency (A13): the
sibling plugins adopt `make stack-test` as a required gate in org phase P3 (PHP services) or, at the latest, when the team lead plugin exists; until then the requirement holds only for the repositories governed here. The re-scope comments (FR-14) and the roadmap notes say so.

### Out of scope

Charts, the platform repository, the platform Tiltfile repository, the flag service, Argo CD and observability installations (org phases P1 to P4; the authoring of their pull requests is in scope since the delta bundle, AM-30, and only the apply stays out); the team lead plugin, prod canary tooling at scale and the learning loop; service application changes (Kafka for SQS,
OpenFeature providers, `/metrics`); any cloud service beyond the Contabo, Cloudflare and GitHub providers and the
the choice of the production mail relay beyond the SMTP DSN interface; a paid flag-service tier and Kargo; any agent merge, any direct write to test or prod, any agent Pulumi apply.

### Infrastructure component delta (2026-12-12)

The delta bundle replaces two statements of this PRD. The Executive Summary and the 'Out of scope' list that put charts, the platform repository, Argo CD and observability installations and the other component installations outside the plugin now read: the plugin authors, verifies and reviews the pull requests that build, change, upgrade and document every component C-01 to
C-37, and the apply on any hosted target belongs to CI, Argo CD, the org GitHub App or a human (AM-30); "does not install" means that the agent does not apply, not that the worker does not write the change. Every apply, merge, direct write to test or prod and agent Pulumi apply stays out of scope. The skill library is the 31 skills of AM-31 and AM-37, and the inventory counts
are those of the Inventory paragraph above.

### Post-v0.2.0

Kargo or Argo CD Image Updater for promotion, native flag-service safe rollouts, Workflow-tool scripts matching `rs/workflows`, a team-lead read of the learning loop, a second data source for experiment analysis.

## Platform Contract

The machine-readable form is `contract/platform-contract.yml` (FR-24). Values:

| Key                              | Rule                                                                                                                                                                                                                                                                                                        |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Stack commands                   | `make stack-up`, `make stack-test`, `make stack-logs SERVICE=<name>`, `make stack-down`; final JSON line; exit codes 0 success, 1 failure, 2 environment missing, 3 timeout                                                                                                                                 |
| Environments                     | `local`, `test`, `prod`; test and prod are namespaces `<service>-test` and `<service>` on the main cluster                                                                                                                                                                                                  |
| URLs                             | `app.` and `api.` hosts under `vilnacrmtest.com` (test) and `vilnacrm.com` (prod); local `<service>.localhost`; the domains are profile values                                                                                                                                                              |
| Labels                           | `app.kubernetes.io/name`, `vilna.io/env`, `vilna.io/team`, `vilna.io/flag-set` on every workload and Service                                                                                                                                                                                                |
| Metrics                          | `http_server_requests_total{service,env,status}`; `http_server_request_duration_seconds` histogram `{service,env}`; restarts from kube-state-metrics `kube_pod_container_status_restarts_total` joined to `service`; no user or request identifiers as labels                                               |
| Derived series (recording rules) | `service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m`, `service:container_restarts:increase15m` (restarts of the service's containers over 15 minutes, built from `kube_pod_container_status_restarts_total` joined to `service`); the team lead reads these three names |
| Logs                             | JSON on stdout with `service`, `env`, `trace_id`, `request_id`, `level`, `message`                                                                                                                                                                                                                          |
| Rollout                          | Rollout name equals the service name; strategy canary; `maxUnavailable: 0`                                                                                                                                                                                                                                  |
| AnalysisTemplates                | `error-rate` (reads `service:http_error_ratio:rate5m`), `latency-p95` (reads `service:http_server_request_duration_seconds:p95_5m`), `restarts` (reads `service:container_restarts:increase15m`), plus the minimum-traffic condition in each; no data is inconclusive                                       |
| Flags                            | key `<service>.<feature>`, kebab-case segments (`^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$`), created disabled in every environment, default off                                                                                                                                                                   |
| Ladder                           | QA cohort, 1%, 5%, 25%, 50% A/B, 100%                                                                                                                                                                                                                                                                       |
| Health                           | liveness `/ping`, readiness `/api/health`, startup probe on `/ping`                                                                                                                                                                                                                                         |

> Assumption: the URL domain, the exact derived recording-rule names and the health paths follow the Rust services' existing `/ping` and `/api/health` pattern; PHP services map their `/api/health` to readiness and add a liveness check in org phase P2. The contract file is versioned so these values can change by a `contract_version` bump that the team lead reads.
>
> Assumption: the flag-key characters are accepted by GO Feature Flag (letters, digits, hyphen, dot); this is verified at implementation time against the pinned flag-service version with `flags-lint`.

## Assumptions

> Assumption: A1 to A9 of `research.md` apply (Pulumi only; ledger mirrored into state comment; `do-sdlc` prefix and YAML profile; sibling vocabulary; issue-URL dispatch; platform repos out of scope; pinned Kubernetes minor with fallback; k3s servers that run workloads; one policy directory).
>
> Assumption A11 (ADR-30): the `local` render set differs from `test` and `prod` only in image registry pattern and development Secrets; the chart reference and chart digest stay identical.
>
> Assumption A13 (full-stack gate scope): gate R3 and `make stack-test` bind the repositories this plugin governs; the php, rust and react sibling plugins adopt `make stack-test` as a required gate in org phase P3 or, at the latest, when the team lead plugin exists (see "Scope of the full-stack gate").
>
> Assumption: NFR values only tighten the existing bars (100% script coverage, 0 lint findings, at most 5 iterations per stage, 90% automation) or add new checks; no existing threshold is lowered, with one owner-approved amendment: on 2026-12-14 the owner changed the 90% automation target of NFR-12 into an open owner item. It is measured on the real cluster, and Story 7.5 records it open, not met, never as a pass, so the check reports the rate and the bar is not lowered silently.
>
> Assumption: "measurable" in NFRs means each Verification line names a command, a test, a gate, a file or a GitHub artifact whose result is pass or fail without judgement.

## Traceability

| Product-owner requirement                                                                                                             | Covered by                                                                      |
| ------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| Rewrite for k8s; worker for the org phases P1 to P4 and for the team lead                                                             | Executive Summary, FR-1, FR-2, FR-5, FR-7, FR-24, Product Scope                 |
| Contabo k3s with Cloudflare Free, 125 USD cap, greenfield; images on GHCR with cosign                                                 | FR-30, FR-31, NFR-15, NFR-21                                                    |
| In-cluster stack: Argo CD, Rollouts, GO Feature Flag with OpenFeature, observability, edge, cert-manager, secrets, data stores        | FR-24, FR-26, FR-27, FR-28, FR-30, FR-32                                        |
| Local k3d + Tilt on the same charts; full stack tested before merge                                                                   | FR-20, FR-25, NFR-11, NFR-19, Product Scope (scope of the full-stack gate), A13 |
| Zero downtime and zero errors; expand, migrate, contract; N/N-1; probes, PDB, preStop, replicas; flags default off; canary and ladder | FR-17, FR-27, FR-28, FR-29                                                      |
| Safety: git as the only write path; org App owns release, kill and prod; read-only kubeconfig; Pulumi only                            | FR-11, FR-12, FR-21, FR-26, FR-27, FR-28, NFR-8                                 |
| Owner principles: GitHub CI first, shadow e2e, A/B, QA agents, fast static sites                                                      | FR-20, FR-27, FR-40                                                             |
| Consistent SDLC flow with the other plugins; mandatory FR/NFR gate                                                                    | FR-1 to FR-4, FR-16 to FR-18, FR-21                                             |
| k8s QA: static gates, ephemeral k3d deploy, Rollout dry-runs, E2E                                                                     | FR-19, FR-20                                                                    |
| Scale choice from measurable signals with the reason recorded                                                                         | FR-6                                                                            |
| SUCCESS or ESCALATED result on issue and PR, one format for all workers                                                               | FR-5, FR-39, NFR-14, NFR-18                                                     |
| Platform contract                                                                                                                     | FR-24, FR-25, Platform Contract                                                 |
| Model routing in agent definitions and in script-launched sessions                                                                    | FR-15, FR-16, FR-18, FR-22, NFR-9                                               |
| Re-scope of notification-service #26 and bootstrap-infrastructure #307                                                                | FR-13, FR-14, research.md re-scope note                                         |
| Reuse over rewrite                                                                                                                    | FR-12, FR-34, FR-35, FR-36                                                      |
