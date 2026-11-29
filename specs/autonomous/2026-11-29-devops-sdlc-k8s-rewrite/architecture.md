---
stepsCompleted: [step-01-init, step-02-context, step-03-starter, step-04-decisions, step-05-patterns, step-06-structure, step-07-validation, step-08-complete]
inputDocuments:
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/research.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/product-brief.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/prd.md
  - specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/architecture.md (format and depth reference)
  - plugins/devops-sdlc (v0.1.0 source, read for script, test and CI facts)
  - .github/workflows/devops-quality.yml, python-quality.yml, ci.yml, prompt-quality.yml and pyproject.toml (the repository gates)
workflowType: 'architecture'
project_name: 'devops-sdlc'
date: 2026-11-29
author: Winston (BMAD architect agent), autonomous run for the main agent acting as the product owner's surrogate
mode: autonomous (menus skipped; every decision is an ADR or an inline Assumption)
---

# Architecture: Kubernetes-native `devops-sdlc` Claude Code Plugin (0.2.0)

This document is the implementation contract for `plugins/devops-sdlc/` 0.2.0. Two implementers who follow it must produce the same file tree, the same profile schema, the same script interfaces and the same component contracts. Where this document and the PRD differ, this document wins and names the PRD item it amends (marked **amends FR-n**; every amendment is also listed in the "Amendments" table under Architecture Validation). Where it says nothing, the PRD holds.

Path conventions: `repo/` = the marketplace root (`/home/user/claude-plugins`); plugin paths (`commands/`, `scripts/`, `tests/`, ...) are relative to `plugins/devops-sdlc/`; `rs/` = `plugins/rust-backend-sdlc/`. FR, NFR, G and K ids are the PRD's and the brief's; A1 to A9 are the assumptions of `research.md`; ADR ids are this document's; AM ids are amendments.

> Assumption: the BMAD create-architecture workflow ran non-interactively. Step 2 is "Project Context Analysis"; step 3 (starter) maps to "the 0.1.0 plugin is the starter and the rust plugin is the format model"; step 4 is "Core Architectural Decisions"; step 5 is "Implementation Patterns"; step 6 is the structure and contract sections; step 7 is "Architecture Validation". Every menu was answered with the recommended option by the surrogate.
>
> Assumption: facts marked **[verified]** were re-checked in this session against the checked-out repository: the three repository workflows, `pyproject.toml`, the 0.1.0 scripts and tests, and `tools/plugin-quality/lint/`. Version numbers of third-party platform tools are those of `research.md` (seen 2026-11-29) and are re-resolved by `pin_versions.py` at implementation time.

## Tech Stack

The stack of the plugin itself, not of the services it works on.

| Layer | Technology and version floor | Used for |
| --- | --- | --- |
| Prompt components | Markdown with YAML frontmatter in the Claude Code plugin format | 8 commands, 10 agents, 21 skills, 2 meta-guides |
| Manifests and data | JSON and a restricted YAML subset | `.claude-plugin/plugin.json`, the marketplace entry, `contract/platform-contract.yml`, `contract/result-record.core.schema.json`, the profile `.claude/devops-sdlc.yml`, `policy/aws-allowlist.json` |
| Scripts | python3 >= 3.10 standard library only (`argparse`, `json`, `re`, `subprocess` with an argument vector, `urllib.request`, `hashlib`, `tempfile`) | 26 modules under `scripts/` |
| Test framework | the standard library `unittest`, discovered with `unittest discover -s plugins/devops-sdlc/tests`; fake command-line tools written as executable files into a temporary directory placed first on `PATH` | 30 test modules and fixture trees |
| Quality tools (run through `uvx`, pinned) | coverage 7.6.7 (branch, 100% floor), ruff 0.15.6 (complexity 10, line length 88), ty 0.0.21, bandit 1.8.6, xenon 0.9.3 (B, B, A) | the `devops-quality.yml` gates [verified] |
| Repository tooling | `tools/plugin-quality/lint/lint_all.py` (rules L1 to L29, PyYAML 6.0.3 for the linter only), markdownlint-cli2 through `npx`, `claude plugin validate --strict` | prompt and structure lint |
| CLIs the plugin drives in a target repository (always through a profile `make.*` target, except the guarded `devops_k8s.py tool`) | make, git, gh >= 2.0, helm 4, kubectl, kubeconform, kube-linter, kyverno, conftest, trivy, promtool, tilt, k3d, argocd (read verbs), cosign (verify), terraform and terraspace (validate and plan), pulumi (validate and read-only preview), the Claude or Codex CLI through `agent_cli.py`, bmalph | gates, QA, GitOps pull requests, AWS layer checks |
| Platform tools the generated artifacts target (versions resolved by `pin_versions.py`) | Argo CD, Argo Rollouts and its Gateway API plugin, Envoy Gateway, cert-manager, Sealed Secrets, Kyverno, GrowthBook with OpenFeature, kube-prometheus-stack, Loki, Tempo, OpenTelemetry Collector, Strimzi, Terraform EKS layer | the platform contract and skills |

## Constraints

Binding rules for every story that implements this plugin (bmalph copies this section into `.ralph/PROJECT_CONTEXT.md`):

- Commit convention: every Ralph commit subject is `<type>(#<N>): story N.M <title>`, where `<N>` is the tracking issue number, `N.M` the story id and `<type>` one of `feat fix refactor build chore ci docs style perf test`, for example `feat(#31): story 1.3 profile validator`. Git hooks stay active: never `--no-verify`, `-n`, a `core.hooksPath` change or a force flag. Ralph commits locally and never pushes; the orchestrating command pushes after review.
- Story verification rule: a story is done only when its acceptance criteria hold and every gate of this repository's plugin CI exits 0 from the repository root: `uvx --with pyyaml==6.0.3 coverage@7.6.7 run --rcfile=/dev/null --branch --source=plugins/devops-sdlc/scripts -m unittest discover -s plugins/devops-sdlc/tests`, then `uvx coverage@7.6.7 report --rcfile=/dev/null --fail-under=100`; `uvx ruff@0.15.6 check plugins/devops-sdlc` and `uvx ruff@0.15.6 format --check plugins/devops-sdlc`; `uvx ty@0.0.21 check plugins/devops-sdlc/scripts`; `uvx 'bandit[toml]@1.8.6' -c pyproject.toml -r plugins/devops-sdlc/scripts`; `uvx xenon@0.9.3 --max-absolute B --max-modules B --max-average A plugins/devops-sdlc/scripts`; `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py` (0 findings, all plugins); `npx --yes markdownlint-cli2` over the plugin's Markdown; `claude plugin validate plugins/devops-sdlc --strict`. A story that adds a script adds its `tests/test_<script>.py` in the same commit and keeps line and branch coverage at 100%.
- Write scope: only `plugins/devops-sdlc/` plus `.claude-plugin/marketplace.json`, the root `README.md`, the marketplace-root `schemas/sdlc-result-record.schema.json`, `.github/workflows/devops-quality.yml` and the one new workflow `.github/workflows/devops-k8s-fixtures.yml`. Never edit `tools/plugin-quality/`, thresholds in `pyproject.toml` or workflows, another plugin, `_bmad/` or this bundle. Thresholds only tighten.
- Scripts: python3 standard library only, child processes by argument vector never through a shell, no `eval`, no network without `--allow-network`, every body redacted before it is written to GitHub, exit codes 0 success, 1 finding or failure, 2 usage or blocked, 3 concurrency conflict.
- Prompt files: each command has the H2s `Inputs`, `Procedure`, `Loop & exit condition`, `Iteration guard` (`MAX_ITERATIONS=5`) and `Failure escalation` (the seven-field `=== SDLC ESCALATION ===` block with `status: NOT MET`); agent `model:` follows the routing table (Sonnet: planner, implementer, QA tester, ci-fixer, comment resolver; Opus: the four reviewers and the orchestrator); skill descriptions begin `Use when`.
- Generalization: none of `vilnacrm`, `user-service`, `apprunner`, `src/user`, `src/oauth` in `skills/ commands/ agents/ scripts/` outside fences whose opening line carries `# profile-example`; no path component named `_bmad` or `.ralph`.
- Trust: every helper runs as `"$TRUSTED_PYTHON" -I` with a host-approved interpreter outside the checkout and no `PATH` fallback, after the one hash-verified reader of `skills/AI-AGENT-GUIDE.md` covered `plugin.json`, every `scripts/*.py` and every `contract/` file against host-held hashes (ADR-36); until Story 5.4 the four-file 0.1.0 reader stays in force and no file it verifies imports a new module (ADR-39).
- Safety: nothing here applies to test or prod. The only writes toward them are environments-repository pull requests and the GrowthBook API; `kubectl`, `helm`, `argocd`, `terraform` and `pulumi` run only through `devops_k8s.py tool` with an explicit context.

## Project Context Analysis

**Requirements load.** 39 FRs (FR-1 to FR-39) and 20 NFRs (NFR-1 to NFR-20). They group into eight architectural concerns, each owned by one component family:

| Concern | FRs and NFRs | Owning components |
| --- | --- | --- |
| Stage machine, handles, escalation, run report, resume | FR-1 to FR-3, FR-7, NFR-6, NFR-7 | `commands/`, `sdlc-orchestrator`, `state_comment.py` |
| Shared records: state comment, result record | FR-4, FR-5, NFR-14, NFR-20 | `gh_comments.py`, `state_comment.py`, `result_record.py` |
| Delivery scale | FR-6 | `scale_select.py` |
| Per-repository variance and governance | FR-8 to FR-10, FR-37, NFR-10, NFR-17 | profile `.claude/devops-sdlc.yml`, `validate_profile.py`, `migrate_profile.py`, `discovery.py`, `inject_governance.py`, `pin_versions.py`, `miniyaml.py` |
| Safety model | FR-11, FR-12, FR-26, FR-27, FR-30, FR-31, NFR-5, NFR-8 | `allowlist.py`, `devops_k8s.py tool`, `observe.py`, `growthbook_api.py`, `aws_scope.py` |
| Platform contract and zero-downtime rules | FR-24, FR-25, FR-28, FR-29, FR-32, NFR-11, NFR-15 | `contract/platform-contract.yml`, `contract_check.py`, `migration_lint.py`, skills |
| QA gates | FR-19, FR-20, FR-39, NFR-18, NFR-19 | `qa_gates.py`, `analysis_dryrun.py`, `k8s-qa-tester` |
| Review, gate, agents, skills, packaging, tests | FR-13 to FR-18, FR-21 to FR-23, FR-33 to FR-36, FR-38, NFR-1 to NFR-4, NFR-9, NFR-12, NFR-13, NFR-16 | `agents/`, `skills/`, `fr_nfr_gate.py`, `tests/`, docs, manifest |

**Cross-cutting concerns** (one implementation each, referenced everywhere else): the profile as the single shared state between scripts, agents and commands; make-only execution (NFR-5); the 7-field escalation block; the closed result vocabulary `SUCCESS` and `ESCALATED` outward and `PASS`, `IN_PROGRESS`, `ESCALATED` in the state table; redaction before publishing (NFR-4); fail-closed gates (NFR-18); the write-path guard (ADR-8).

**Scale of the change.** 0.1.0 has 8 commands, 7 agents, 14 skills and 2 guides, 3 scripts (2,633 lines) and about 10,900 lines of tests (9,484 counted in `tests/*.py`, 10,853 across `tests/`) [verified]. 0.2.0 has 8 commands, 10 agents, 21 skills and 2 guides, 26 script modules, 30 test modules, 2 contract files (`platform-contract.yml` and the vendored result-record core schema), 1 policy data file and 1 generated policy. Complexity: high (integration surface: GitHub, Kubernetes, GitOps, flags, AWS layer), but every surface is reached through a stdlib adapter that unit tests replace with a fake.

**Starter.** The 0.1.0 plugin is the starter: its atomic ledger reference, redaction suite, `agent_cli.py`, judge engines and operational skills are kept (FR-35); the rust plugin (`rs/`) is the format and sibling-contract model for the state comment, the escalation block, the review triage and the FR/NFR gate.

> Assumption: PRD verification lines that say "pytest" are met by `unittest` modules of the same content (AM-2): the repository gate runs `unittest discover`, and adding another test runner would add a dependency for no benefit.

## Plugin Layout

```text
plugins/devops-sdlc/
  .claude-plugin/plugin.json            version 0.2.0
  README.md
  commands/                             8 files (below)
  agents/                               10 files (Agent Roster)
  skills/                               21 skill folders + AI-AGENT-GUIDE.md + SKILL-DECISION-GUIDE.md
  scripts/                              26 python3 modules (Script Contracts)
  contract/platform-contract.yml        contract_version 1 (Platform Contract)
  contract/result-record.core.schema.json  vendored copy of the marketplace-root schemas/sdlc-result-record.schema.json (ADR-29)
  policy/aws-allowlist.json             data: allowed AWS resource type prefixes
  policy/aws-scope.rego                 generated from the JSON, for conftest in consumer repositories
  docs/                                 sdlc-loop.md, profile-schema.md, platform-contract.md, gitops-write-path.md,
                                        result-record.md, scale-selection.md, execution-policy.md, atomic-ledger-reference.md,
                                        automation-inventory.md, migration-from-0.1.md, rescope-notification-service-26.md,
                                        rescope-bootstrap-infrastructure-307.md, testing/{test-strategy,test-plan,test-cases}.md
  tests/                                test_*.py, scenarios.json, ledger_reference/, fixtures/
```

### Commands (8, prefix `do-sdlc` kept, ADR-1)

| Command | Stage | Reads and writes | Exit string (byte-identical in the command, in `do-sdlc.md` and in `docs/sdlc-loop.md`) |
| --- | --- | --- | --- |
| `do-sdlc-setup` | 0 (never in the loop) | writes profile, governance block, `settings.local.json` | `profile valid and governance block present` |
| `do-sdlc-issue` | 1 | issue, `--rescope` comment | `issue exists with at least three testable acceptance criteria and the managed label` |
| (orchestrator step) | 1b branch | git | `branch checked out from the default branch` |
| `do-sdlc-plan` | 2 | bundle, scale decision | `planning bundle complete for the chosen scale and readiness check passed` |
| `do-sdlc-implement` | 3 | bmalph, Ralph, commits | `all stories implemented and the Ralph exit signal is true` |
| `do-sdlc-review` | 4 | ledgers `CQ`, `SEC`, `RS`, `FRN`, gate status | `review verdict PASS and the FR/NFR gate status is success on head` |
| `do-sdlc-qa` | 5 | evidence table, verdict | `QA verdict PASS with every gate passed` |
| `do-sdlc-finish-pr` | 6 | PR, environments PR, result record | `PR ready: CI green on head, comments resolved, FR/NFR status success` |
| `do-sdlc` | orchestrator | all of the above, state comment, result record | `result record posted with status SUCCESS or ESCALATED` |

Frontmatter: `description` (one sentence) and `argument-hint`; `allowed-tools` is `["Bash", "Read", "Glob", "Grep", "Task"]` for the orchestrator, `["Bash", "Read", "Glob", "Grep", "Task"]` for `do-sdlc-review` and `do-sdlc-qa` (no `Write`, no `Edit`), and `["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]` for setup, issue, plan, implement and finish-pr. Every command, setup included, first runs the single hash-verified reader block of `skills/AI-AGENT-GUIDE.md`, and every command except setup then runs `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/validate_profile.py"` (setup has no profile yet and writes it; ADR-36); a command never calls a bare `python3`.

## Agent Roster and Model Routing

| Agent | Model | Tools | Responsibility | Replaces (0.1.0) |
| --- | --- | --- | --- | --- |
| `platform-planner` | sonnet | Read, Glob, Grep, Write, Edit, Bash | BMAD bundle per scale, rollout, flag, migration and N/N-1 plans | new |
| `platform-implementer` | sonnet | Read, Glob, Grep, Write, Edit, Bash | implements approved stories through `make.*`, never commits | `infrastructure-implementer` (opus) |
| `k8s-qa-tester` | sonnet | Read, Glob, Grep, Bash | black-box QA gates, no `Write` or `Edit` | `qa-infrastructure-tester` |
| `ci-fixer` | sonnet | Read, Glob, Grep, Write, Edit, Bash | fixes failing CI on the head | kept |
| `pr-comment-resolver` | sonnet | Read, Glob, Grep, Write, Edit, Bash | validates and resolves AI review threads | kept |
| `fr-nfr-reviewer` | opus | Read, Glob, Grep | FR/NFR traceability, ids `FRN-n` | kept, adapted |
| `security-reviewer` | opus | Read, Glob, Grep, Bash | RBAC, NetworkPolicy, Pod Security, Kyverno, signatures, secrets, ingress, AWS scope, ids `SEC-n` | kept, adapted |
| `k8s-quality-reviewer` | opus | Read, Glob, Grep, Bash | chart, probe, PDB, drain, naming and contract rows, ids `CQ-n` | new |
| `rollout-safety-reviewer` | opus | Read, Glob, Grep, Bash | expand, migrate, contract, N/N-1, flags, rollout plan, ids `RS-n` | `state-migration-reviewer` |
| `sdlc-orchestrator` | opus | Read, Glob, Grep, Bash, Task | stage machine, state and result records, dispatch; no `Write` or `Edit` | new |

Rules: frontmatter `name`, H1 and file name agree in kebab-case; the description is one sentence that begins `Use when` and names the agent's role inside that sentence (the trigger-clause rule of `check_descriptions.py` in `tools/plugin-quality`; FR-22 and the Story 6.2 test use the same rule); each agent has `## Iteration discipline` stating 5; reviewers return findings with a stable id and a blocking flag; the three removed names are absent from every file of the plugin; `Bash` in reviewer agents is limited by their text to `make.*` targets and `devops_k8s.py tool` read verbs.

> Assumption: the sibling plugin's `Task` tool is the sub-agent tool of this plugin; the orchestrator dispatches with `subagent_type: devops-sdlc:<agent>`.

## Stage Flow and State Record

### Stage machine (FR-2, FR-4)

```mermaid
flowchart LR
  S0["0 setup-check"] --> S1["1 issue"] --> B["1b branch"] --> S2["2 plan + scale"] --> S3["3 implement"] --> S4["4 review + FR/NFR gate"] --> S5["5 qa"] --> S6["6 finish-pr"] --> R["result record"]
  S5 -- "FAIL: fix story" --> S3
  S4 -- "findings: one remediation task" --> S3
  S6 -- "counter C: gate findings" --> S3
  S0 -- "invalid profile" --> E["ESCALATED record"]
  S1 & S2 & S3 & S4 & S5 & S6 -- "guard exhausted or blocker" --> E
```

The orchestrator reads and follows each stage file (a slash command cannot call another). Counters: `MAX_ITERATIONS=5` per stage; finish-pr has A `ci_fix` 5, B `comment_resolution` 5, C `fr_nfr_gate` 3, W `wait` 6 (one poll every profile `wait.interval_seconds`, default 600, so a 60-minute budget; it waits only for pending CI and required statuses and, for post-merge verification, the App merge, never for the merge of the service PR), R `request` 3, P `post_merge_verify` 3; a loop-back consumes the budget of the stage it re-enters; counters and the Ralph circuit breaker are never reset in a run. The QA fix story is written by `qa_gates.py report --append <epics.md>` (a script run through `Bash`, because `do-sdlc-qa` and `do-sdlc` have no `Write` or `Edit`); the orchestrator only commits the changed file as `docs(#N): add QA fix story <n>` (AM-20).

### Ledger and state comment (FR-4, ADR-6)

The local ledger `target/do-sdlc/ledger/<N>-<slug>.json` (the existing atomic ledger reference, `docs/atomic-ledger-reference.md`) is the counter authority (A2). `state_comment.py sync` mirrors it after every ledger write into the issue comment below, edited in place:

```text
<!-- do-sdlc-state -->
| stage | result | head_sha | iteration | at |
| --- | --- | --- | --- | --- |
| issue | PASS | 3f2a9c1 | 1 | 2026-12-01T09:12:44Z |
| plan | PASS | 3f2a9c1 | 1 | 2026-12-01T09:40:02Z |
| implement | IN_PROGRESS | b81d0e4 | 2 | 2026-12-01T11:03:15Z |
COUNTERS: issue=1,plan=1,implement=2,review=0,qa=0,finish-pr=A0.B0.C0.W0.R0.P0
DONE_STAGE: plan 3f2a9c1 1
RESUME_STAGE: implement
BLOCKED_STAGE: none
SCALE: enterprise | S1=2 S2=true S3=additive S4=false S5=false S6=true S7=640 | S6 library chart changed
```

Rules: the comment is authored by the posting identity (`gh api user --jq .login`), found by marker and author, edited with an `updated_at` concurrency check (a mismatch exits 3, the caller re-reads and retries once, then records a degrade note); every body passes `redact` first; the table result vocabulary is `PASS`, `IN_PROGRESS`, `ESCALATED`; the ledger's `PASSED/FAILED/SKIPPED/BLOCKED` are internal and map `PASSED` to `PASS`, `BLOCKED` and `FAILED` at exhaustion to `ESCALATED`, `SKIPPED` to `PASS` with a degrade note (A4). Resume validity: a stage record is valid when its `head_sha` is an ancestor of HEAD (`git merge-base --is-ancestor`); review and QA require equality with HEAD; finish-pr is re-derived live from PR, CI and status. A cache copy `target/do-sdlc/state/<N>-<slug>.json` serves when `gh` is unreachable.

### Result record (FR-5, NFR-14, ADR-5)

Every run ends, on every path, with one comment on the issue and (when a PR exists) on the PR, marker `<!-- sdlc-result -->` followed by a fenced `json` block, keyed by head SHA (a second post for the same head edits the same comment):

```json
{
  "schema_version": 1,
  "status": "ESCALATED",
  "worker": "devops-sdlc",
  "plugin_version": "0.2.0",
  "issue": 31,
  "pr": 44,
  "branch": "feat/31-add-canary-analysis",
  "head_sha": "b81d0e4a3c9f5d7e2a1b4c6d8e0f1a2b3c4d5e6f",
  "stages": [{"stage": "plan", "result": "PASS", "iterations": 1}, {"stage": "qa", "result": "ESCALATED", "iterations": 5}],
  "gates": [
    {"name": "helm-lint", "outcome": "passed", "reason": ""},
    {"name": "rollout-dry-run", "outcome": "failed", "reason": "bad-traffic case did not abort"},
    {"name": "fr-nfr-gate", "outcome": "not run", "reason": "upstream gate failed"}
  ],
  "evidence": ["target/do-sdlc/logs/qa-20261201T110315Z.log"],
  "degrade_notes": [],
  "escalation": {"stage": "qa", "exit_condition": "QA verdict PASS with every gate passed", "blocking_finding": "rollout-dry-run failed", "recommended_action": "fix the AnalysisTemplate abort condition", "owner": "maintainer"},
  "extensions": {
    "devops-sdlc": {
      "scale": "enterprise",
      "scale_reason": "S6 library chart changed; S3 additive",
      "flags": ["billing.new-invoice-view"],
      "rollouts": ["billing"]
    }
  }
}
```

The record is split in a worker-neutral core and one namespaced extension (ADR-29). Core keys, read identically by every worker plugin and the team lead: `schema_version`, `status`, `worker` (open string `^[a-z][a-z0-9-]*$`), `plugin_version`, `issue`, `pr`, `branch`, `head_sha`, `stages`, `gates`, `evidence`, `degrade_notes`, `escalation` (only when `ESCALATED`) and `extensions`. `extensions.<worker>` is an object owned by that worker; this plugin owns `extensions.devops-sdlc` (`scale`, `scale_reason`, `flags`, `rollouts`). The canonical core schema is `schemas/sdlc-result-record.schema.json` at the marketplace root; the plugin vendors the byte-identical copy `contract/result-record.core.schema.json` and `test_result_record.py` fails on any difference. If the phase-0 shared result format exists elsewhere, that artifact wins and Story 1.9 reconciles the core to it. A hand-off that the worker does not complete, such as an environments PR waiting for the org GitHub App merge, is not a failure: the run ends `SUCCESS` with a `degrade_notes` line `handoff: ...` (ADR-34, D16).

`result_record.py validate` exits 1 on: a missing core key, a key outside the core and `extensions`, a key outside `scale`, `scale_reason`, `flags`, `rollouts` inside `extensions.devops-sdlc` (another worker's namespace is only checked to be an object whose strings pass the redactor), `status` outside `SUCCESS`/`ESCALATED`, `ESCALATED` without `escalation`, `SUCCESS` with `escalation`, a `failed` gate or any `not run` required gate in a `SUCCESS` record (the only exception is the R3 bootstrap waiver of ADR-31: gate R3, reason `not applicable: bootstrap, stack not yet available`, with the `bootstrap-mode:` line in `degrade_notes`, a valid unexpired `bootstrap` profile entry named in the record, and `stack.status` not `available`), a `SUCCESS` record whose `fr-nfr-gate` gate is not `passed`, an `outcome` outside `passed|failed|not run`, a secret-shaped string (redactor), an `extensions.devops-sdlc.scale` outside the three names. The required gates of a `SUCCESS` are listed in the profile `quality.required_gates` (default: every gate of the QA catalog plus `fr-nfr-gate`). The human report (eight fields: `task`, `branch`, `result`, `stages`, `artifacts`, `degrade_notes`, `targets_not_run`, `escalation`) prints last and its `result:` equals `status`.

## Delivery-Scale Selection (FR-6, ADR-7)

`scripts/scale_select.py --changes <changes.json> --profile .claude/devops-sdlc.yml [--label scale:<name>]` prints one JSON object. Input `changes.json`: `{"files": [{"path": "...", "lines": 12}], "contract_change": "none|additive|breaking"}` (the planner writes it from the plan's change list). Classification uses profile globs, never model judgement:

| Signal | Computation | Profile keys |
| --- | --- | --- |
| S1 services touched | count of distinct values of the first matching `scale.service_roots` prefix over the files | `scale.service_roots` |
| S2 DB migration | any file matches `scale.migration_globs` | `scale.migration_globs` |
| S3 contract change | the input field | none |
| S4 AWS layer or IAM | any file matches `scale.aws_globs` (Terraform, Terraspace, Pulumi, IAM policy paths) | `scale.aws_globs` |
| S5 protected path | any file matches `scale.protected_globs` or an entry of `protected-config.toml` | `scale.protected_globs` |
| S6 blast radius | any file matches `scale.shared_globs` (library chart, platform component, contract file) | `scale.shared_globs` |
| S7 diff size | sum of `lines` | none |

Rule, in this order: `enterprise` when S4, S5 or S6 holds, or S1 >= `scale.enterprise_min_services` (3), or S3 is `breaking`; else `quick-flow` when S1 <= 1, none of S2 to S6 holds and S7 <= `scale.quick_max_lines` (200); else `bmad-method`. A label `scale:<name>` can raise the result (order quick-flow < bmad-method < enterprise), never lower it; a lowering label is ignored and named in `degrade_notes`. Tighten-only: `validate_profile.py` rejects `scale.quick_max_lines` above 200 and `scale.enterprise_min_services` above 3.

Output: `{"signals": {...}, "scale": "...", "reason": "...", "label": null|"...", "label_ignored": false}`. `reason` names the first rule branch that decided. The same object is written to the bundle (`scale-decision.json`), the state comment `SCALE:` line and the result record (`scale`, `scale_reason`).

Required bundle per scale (`scale_select.py bundle-check --scale S --dir D` exits 1 listing missing items):

| Scale | Required files | Required headings in `prd.md` |
| --- | --- | --- |
| `quick-flow` | `prd.md` (tech-spec depth), `epics.md`, `scale-decision.json`, `rollout-plan.md`, `flag-plan.md`, `contract-table.md` (+ `migration-plan.md` when S2) | `Executive Summary`, `Functional Requirements`, `Non-Functional Requirements`, `Product Scope` |
| `bmad-method` | quick-flow files + `research.md`, `product-brief.md` | same |
| `enterprise` | bmad-method files + `architecture.md`, `implementation-readiness.md` with a `Verdict:` line, and a `rollout-safety-reviewer` pass recorded in the ledger | same |

Quick Flow skips research and brief but never review, QA or the FR/NFR gate. Rollout, flag and contract files are required at every scale because every change ships by canary and behind a default-off flag.

## Kubernetes Target Architecture

The plugin generates, reviews and verifies changes to this platform; it does not install it (A6: charts, the environments repository and the platform Tiltfile repository are built in phases 2 and 3 by this plugin acting as the worker).

```mermaid
flowchart TB
  subgraph GH["GitHub"]
    SRC["Service repositories: code, chart values, Makefile stack targets"]
    ENV["environments repository: values, image digests, Argo CD Applications, flag-plan references"]
    GHA["GitHub Actions: build, test, push by digest, cosign keyless sign, SBOM, provenance"]
    GHCR["GHCR: images and OCI charts"]
    APP["org GitHub App: merges environments pull requests after required checks"]
  end
  subgraph AWS["AWS layer, Terraform or Terraspace only"]
    EKS["EKS cluster: managed node groups, VPC, IAM, KMS, NLB, EBS CSI"]
    S3["S3: static assets, backups, sealing-key backup"]
    CF["CloudFront"]
    R53["Route53"]
    DB["Managed databases"]
  end
  subgraph CLUSTER["In-cluster platform on EKS"]
    GW["Envoy Gateway, Gateway API"]
    CM["cert-manager, Route53 DNS-01"]
    SS["Sealed Secrets"]
    KY["Kyverno CEL policies, ImageValidatingPolicy"]
    ACD["Argo CD, ApplicationSet"]
    ARO["Argo Rollouts, ClusterAnalysisTemplates"]
    GB["GrowthBook OSS, OpenFeature in apps"]
    OBS["kube-prometheus-stack, Alertmanager, Loki, Tempo, OTel Collector, Grafana"]
    KAF["Strimzi Kafka, Redis"]
    APPS["Service workloads: Rollout, HPA, PDB, ServiceMonitor, NetworkPolicy"]
  end
  subgraph LOCAL["Local: k3d with local registry"]
    TILT["Tilt: same OCI charts, values-local.yaml"]
    SLIM["Slim platform profile: Gateway, Kyverno, Rollouts, Prometheus, GrowthBook"]
  end
  SRC --> GHA --> GHCR
  GHA -- "CI opens digest-bump (test) and promote (prod) PRs with a Service-PR trailer" --> ENV
  WRK["Worker agent"] -- "values and Application PRs, never a digest" --> ENV
  APP -- "merge" --> ENV
  ENV -- "git is the only write path" --> ACD
  ACD -- "sync" --> APPS
  GHCR -- "pull by digest" --> APPS
  KY -- "verify signature" --> APPS
  ARO -- "canary, analysis, auto rollback" --> APPS
  APPS -- "metrics, logs, traces" --> OBS
  OBS -- "AnalysisRun queries" --> ARO
  APPS -- "flag evaluation fails closed" --> GB
  APPS --> KAF
  EKS --- CLUSTER
  GW --> APPS
  R53 --> CF --> GW
  CF --> S3
  APPS --> DB
  GB --> DB
  SRC -. "make stack-up" .-> TILT
  GHCR -. "same charts" .-> TILT
  TILT --> SLIM
```

| Concern | Decision | Where decided |
| --- | --- | --- |
| Cluster and AWS | EKS 1.37 (fallback 1.36), managed node groups; only EKS, S3, CloudFront, Route53, managed databases; VPC, IAM, KMS, NLB and EBS are implicit parts of EKS | A7, A8, ADR-18, `aws_scope.py` |
| Promotion | one owner per PR kind: CI opens the environments PR that sets the digest in test values and, after analysis and soak, the promote PR that copies the digest to prod, each with a `Service-PR:` trailer; the agent opens only values and Application PRs and never a digest; every environments PR carries the FR/NFR gate and static gates as required checks; the org GitHub App merges after them | ADR-14, ADR-34 |
| Traffic | Gateway API with Envoy Gateway and the Rollouts Gateway API plugin (canary only); fallback: Rollouts basic canary without traffic routing | ADR-9 |
| Charts | one library chart `vilna-service`, thin per-service charts, OCI on GHCR, cosign-signed, only `values-<env>.yaml` differs | ADR-17 |
| Secrets | Sealed Secrets, sealed output only in git, per-cluster sealing key backed up to S3 off-cluster; agents never see raw secrets | ADR-10 |
| Policy | Kyverno `policies.kyverno.io/v1` CEL kinds only, Audit in test, Enforce in prod | ADR-11 |
| Flags | GrowthBook OSS, one instance per environment, OpenFeature in applications, in-house guardrail loop | ADR-12 |
| Observability | kube-prometheus-stack, Alertmanager, Loki, Tempo, OTel Collector, Grafana provisioned from git | ADR-20 |
| Messaging, cache | Strimzi Kafka replaces SQS; Redis in-cluster; SMTP DSN is the mail interface | ADR-19 |
| Local | k3d and Tilt, the same charts, slim observability, same Gateway controller and policy directory | ADR-16 |

Release flow:

```mermaid
sequenceDiagram
  participant Dev as Agent (worker)
  participant SR as Service repo PR
  participant CI as GitHub Actions
  participant EP as environments PR
  participant App as org GitHub App
  participant Argo as Argo CD and Rollouts
  participant GBk as GrowthBook
  Dev->>SR: open PR (never merges)
  CI->>CI: build, sign, push digest
  CI->>EP: open digest-bump PR with Service-PR trailer
  Dev->>EP: values-only PR (never a digest), draft then ready
  EP->>EP: required checks: FR/NFR gate and static gates
  App->>EP: merge after required checks
  Argo->>Argo: sync, canary steps, AnalysisRun
  Argo-->>Argo: breach: automatic rollback
  Dev->>GBk: create flag disabled, then ladder steps via scoped key
  GBk-->>Dev: guardrail breach: rule set to 0 percent
  CI->>EP: promote PR copies digest to prod, Service-PR trailer, same checks
```

Zero-downtime baseline every workload carries (checked by `contract_check.py lint-manifests` and the QA gates): at least 2 replicas, PodDisruptionBudget, readiness and startup probes, `preStop` sleep with `terminationGracePeriodSeconds` longer than the drain and a matching load-balancer deregistration delay, zone topology spread, Rollout canary with `maxUnavailable: 0`, HPA, ServiceMonitor, NetworkPolicy. Database changes are expand (an Argo CD PreSync hook Job), migrate (idempotent, resumable) and contract (a later release, release number recorded). API and event contracts are N/N-1 compatible during canary. Every new behaviour is behind a flag created disabled in every environment. Feature exposure follows the ladder QA cohort, 1%, 5%, 25%, 50% A/B, 100%, one step at a time, each step gated by error rate, latency and business guardrails over a soak window and a minimum-traffic check, with a rollback to 0% on breach, computed by `growthbook_api.py` itself (ADR-33). Infrastructure staging rule (FR-28): platform add-ons are upgraded in test first and reach prod in a later environments PR after the add-on and every consumer Rollout analysis are green in test; a `vilna-service` library chart change is adopted by one consumer service first; an AWS-layer change is a reviewed Terraform plan applied by a human to test before prod; `lint-env-diff` refuses an agent PR that changes the same add-on or chart reference in test and prod at once.

Service hazards the plan and review lenses cover: notification-service has exactly one Kafka partition by design and long-lived SSE streams (connection-drain budget, replica notes); PHP workers under supervisord with `--time-limit=3600` need a drain design; Mongo has no migration tooling (Mongo mode of `zero-downtime-database`); the Rust drain exists but `preStop`, PDB and termination grace do not yet.

## Platform Contract

Machine-readable file `contract/platform-contract.yml` (`contract_version: 1`), human form `docs/platform-contract.md`. The team lead reads the version first; any value change bumps `contract_version`.

| Key | Rule |
| --- | --- |
| `stack.commands` | `make stack-up`, `make stack-test`, `make stack-logs SERVICE=<name>`, `make stack-down`; each wraps Tilt and k3d, works in host and container modes, prints a last line `{"command": "<name>", "status": "ok|failed", "services": ["..."]}`; exit 0 success, 1 failure, 2 environment missing (no container engine or tool), 3 timeout; `stack-test` runs `tilt ci` then the E2E suite in a cluster it creates and deletes itself (`vilna.io/qa-run=<run>` on every container, network and volume); `stack-down` is idempotent; `stack.status: planned` until phase 2 completes, then `available` with a `contract_version` bump (the switch that forbids bootstrap mode, ADR-31) |
| `stack.extra_commands` (QA support, profile-mapped) | `make k3d-up`, `make deploy-local`, `make rollout-dryrun`, `make k3d-down`, same last-line JSON; `rollout-dryrun` adds `"cases": {"good": "Successful", "bad": "Failed", "nodata": "Inconclusive"}` |
| `environments` | `local`, `test`, `prod` |
| `urls` | `<service>.<env>.<domain>`; local `<service>.localhost`; `<domain>` is a profile value |
| `namespaces` | applications `vilna-<env>`; ephemeral QA `qa-<run>`; platform `argocd`, `argo-rollouts`, `gateway`, `cert-manager`, `sealed-secrets`, `kyverno`, `growthbook`, `observability`, `strimzi` |
| `labels` | on every workload and Service: `app.kubernetes.io/name` (= service name), `vilna.io/env` (`local`, `test`, `prod`), `vilna.io/team`, `vilna.io/flag-set` (the service name when the service owns flags, else `none`) |
| `metrics` | `http_server_requests_total{service,env,status}` counter; `http_server_request_duration_seconds` histogram `{service,env}`; restarts from `kube_pod_container_status_restarts_total` joined to `service`; no user or request identifiers as labels |
| `recording_rules` | `service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m`, `service:container_restarts:increase15m` (the restarts of the service's containers over 15 minutes, from `kube_pod_container_status_restarts_total` joined to `service`); the team lead reads these three names |
| `logs` | JSON on stdout with `service`, `env`, `trace_id`, `request_id`, `level` (`debug`, `info`, `warn`, `error`), `message`; OTel resource attributes `service.name` = service and `deployment.environment` = env |
| `rollout` | name equals the service name; `strategy: canary`; `maxUnavailable: 0`; Application name `<service>-<env>` |
| `analysis_templates` | kind `AnalysisTemplate` or `ClusterAnalysisTemplate`, names `error-rate`, `latency-p95`, `restarts`, each reading exactly one recording rule (`service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m`, `service:container_restarts:increase15m`); each has a minimum-traffic condition; no data is `Inconclusive`, never success |
| `workload_names` | HPA, PDB, ServiceMonitor and NetworkPolicy are named like the service |
| `images` | test and prod: `ghcr.io/<org>/<service>@sha256:<64 hex>`; local: the same form or an image matching the profile `images.local_registry_pattern` (default `k3d-registry.localhost:*/*`, tags allowed, never an ECR host); chart `oci://ghcr.io/<org>/charts/<name>`; library chart `vilna-service`; the chart reference and chart digest are identical in all environments, image digests are not compared across environments (ADR-30) |
| `secrets` | test and prod: `SealedSecret` only, no `Secret` with data; local: a `Secret` with data is allowed only when labelled `vilna.io/dev-secret: "true"` and generated at stack-up (ADR-30) |
| `flags` | key `<service>.<feature>`, regex `^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$`, created disabled in every environment, default off, evaluation fails closed |
| `ladder` | `qa-cohort`, `1`, `5`, `25`, `50-ab`, `100` in this order |
| `health` | liveness `/ping`, readiness `/api/health`, startup probe `/ping` |

`contract_check.py validate <file>` exits 1 on an unknown or missing key, a flag regex violation in the examples, a Rollout name rule that is not `equals-service`, a metric outside the standard set, a recording rule outside the three names, an AnalysisTemplate query that does not read its pinned recording rule, or a ladder out of order. `lint-manifests <dir> --env local|test|prod` reads rendered manifests (YAML, multi-document) and fails with a message naming the rule for each of: label missing, Rollout name differs from its service, strategy not canary, `maxUnavailable` not 0, replicas below 2, no PDB, no readiness or startup probe, no `preStop`, grace not longer than the drain, no topology spread, no HPA, no ServiceMonitor, no NetworkPolicy, missing analysis template name, analysis without a minimum-traffic condition, an ECR image (every environment), an image without a digest or outside `ghcr.io` (`--env test` and `--env prod`; `--env local` accepts an image matching `images.local_registry_pattern` or a digest-pinned GHCR image and fails any other host), a `Secret` with data (`--env test` and `--env prod`; `--env local` accepts one only when labelled `vilna.io/dev-secret: "true"`), a Kyverno `ClusterPolicy` or `Policy`, and, across `--compare local test prod` render sets, a chart reference or chart digest that differs (NFR-11; image digests are not compared). Without `--env` the command exits 2. `lint-makefile <Makefile>` checks that the four stack targets exist (FR-25). `lint-env-diff <diff> --opener agent|ci --body FILE` checks an environments PR diff and body against the ownership rule of ADR-34: an `agent` diff that changes an `image`, `digest` or `tag` key fails (`digest is CI-owned`), a `ci` diff that changes any key other than the image digest and tag (a digest-bump PR touches only test, a promote PR only prod) fails (`values are agent-owned`), a body without `Service-PR: <owner/repo>#<n>` fails for either opener, and an `agent` diff that changes the same add-on version or `vilna-service` chart reference in test and prod in one PR fails (`staging order`).

## QA Gate Catalog (FR-19, FR-20, NFR-18)

`qa_gates.py` runs the gates in this order through profile `make.*` targets (via `devops_k8s.py exec`, argument vector). A gate result is `passed`, `failed` or `not run (<reason>)`; the closed reason set is `capability absent`, `tool missing`, `no container engine`, `not applicable`, `upstream gate failed`, `timeout`, `unsupported input`. A `failed` or `not run` gate can never contribute to `SUCCESS`; a required gate that is `not run` ends the run `ESCALATED`.

| Id | Gate | Profile key | Pass criterion | Budget |
| --- | --- | --- | --- | --- |
| G1 | `helm lint --strict` and `helm template` over the render matrix (local, test, prod values) | `make.helm_lint`, `make.helm_template` | exit 0, rendered manifests written under `target/do-sdlc/render/<env>/` | 15 min for G1 to G8 |
| G2 | `kubeconform -strict -summary` with CRD schemas (Rollouts, Gateway API, ServiceMonitor, Kyverno) | `make.kubeconform` | exit 0, zero invalid | |
| G3 | `kube-linter` | `make.kube_linter` | exit 0 | |
| G4 | `kyverno test` and `kyverno apply` on rendered manifests; a legacy `ClusterPolicy` or `Policy` in the diff is blocking | `make.kyverno_test` | exit 0 | |
| G5 | `trivy config`, `trivy image`, `trivy fs` (secrets) | `make.trivy_config`, `make.trivy_image`, `make.trivy_fs` | zero HIGH or CRITICAL, zero secrets | |
| G6 | `promtool check rules` and `promtool test rules` | `make.promtool` | exit 0 | |
| G7 | `conftest` on non-Kubernetes files (Terraform plan JSON via the AWS scope policy, GitHub workflows) | `make.conftest` | exit 0 | |
| G8 | platform contract lint: `contract_check.py lint-manifests --env <env>` over each render set (local, test, prod, each with its own image and Secret rules, ADR-30), `--compare local test prod` for chart parity, and `lint-makefile` | `make.contract_lint` (default: the plugin script) | exit 0 | |
| R1 | ephemeral k3d cluster `qa-<run>-a`: create, install the platform addon profile, deploy changed charts with `values-local.yaml`, wait ready; R1 and R2 share this cluster, which is deleted when R2 ends and before R3 starts | `make.k3d_up`, `make.deploy_local` | ready within budget | 20 min |
| R2 | Rollout analysis dry-run against the local Prometheus: good traffic Successful, bad traffic Failed with abort and rollback, no data Inconclusive | `make.rollout_dryrun` | the last-line JSON `cases` equal the expected values exactly | 15 min |
| R3 | `make stack-test` (frontend, backend services and gateway together); it creates and deletes its own cluster `qa-<run>-stack` and does not reuse the R1 cluster, so only one run cluster exists at a time | `make.stack_test` | last-line JSON `status: ok`, exit 0 | 30 min |
| R4 | delete the R1 cluster at the end of R2 and, on every path, sweep every cluster, container, network and volume carrying `vilna.io/qa-run=<run>` (both `-a` and `-stack`), then list them | `make.k3d_down` | none left (NFR-19) | 5 min |

G1 to G8 run in order and a failing gate does not stop later static gates (all findings are reported together) but makes R1 to R3 `not run (upstream gate failed)`. R4 always runs. A host without a container engine records R1 to R3 `not run (no container engine)` and the run is `ESCALATED`. Bootstrap mode (ADR-31) is the one case where R3 is recorded `not run (not applicable: bootstrap, stack not yet available)` and the run can still be `SUCCESS`; R1, R2, R4 and G1 to G8 are never waived. For an environments-repository PR `qa_gates.py static --scope environments` runs G1 (`helm template` with the environment values), G2, G3, G4 and G8 (`--env <env> --compare local test prod`, plus `contract_check.py lint-env-diff` with the opener derived from the PR author: the CI or org-App identity versus the agent identity) on the rendered output and posts them as the required commit status `devops-sdlc/static-gates`; R1 to R4 are not run for it. The QA ledger has one row per gate; the QA verdict is `PASS` only when every row is `passed`. Runtime budgets run on a 4 vCPU, 16 GB runner with the slim observability profile (no HA, 2-hour retention). > Assumption (verify in phase 2): the whole product (frontend, the PHP, Rust and gateway services, Kafka, Mongo, Postgres, Redis, Envoy, Kyverno, Rollouts, GrowthBook, Prometheus) plus the slim platform fits that runner in a single cluster; it is unmeasured until `make stack-test` exists, and if it does not fit the runner size becomes a profile value and the budget is raised, never the gate dropped. The run of the whole workflow has a 4-hour wall-clock limit (NFR-7).

## Safety Model (FR-11, FR-26, NFR-8, ADR-8)

| Actor | Local k3d (`contexts.local`) | Test and prod clusters | AWS | GitHub | GrowthBook |
| --- | --- | --- | --- | --- | --- |
| Agent | fully writable through `devops_k8s.py tool` and make; make runs with an isolated k3d-only kubeconfig | read-only, an explicit read set: `kubectl get|describe|logs|top|events|explain|api-resources|version|auth can-i`, `kubectl argo rollouts get|list|status`, `argocd app get|list|diff|history|manifests`, `observe.py` queries | `terraform` and `terraspace` validate and plan only; `pulumi` validate and read-only preview only | opens PRs on service repositories and values or Application PRs on the environments repository (never a digest), marks its own PRs ready, never merges | `growthbook_api.py`: create flag disabled, set ladder step, kill switch; scoped key |
| CI (GitHub Actions) | n/a | n/a | n/a | builds, signs and pushes images by digest; opens the digest-bump PR (test) and the promote PR (prod) on the environments repository with the `Service-PR:` trailer | n/a |
| Org GitHub App | n/a | merges environments PRs after required checks (the only path that changes test or prod) | n/a | merges | n/a |
| Human maintainer | any | break-glass outside this plugin | applies Terraform (test before prod) | merges application PRs, approves protected changes | owns the key |

`allowlist.py` is a pure function `decide(argv, context, profile) -> Decision(allowed, reason)`:

1. The tool is the first token; it must be on the allowlist (`helm`, `kubectl`, `kubeconform`, `kube-linter`, `kyverno`, `conftest`, `trivy`, `promtool`, `tilt`, `k3d`, `terraform`, `terraspace`, `pulumi`, `argocd`, `cosign`, `make`, `git`, `gh`); anything else is refused. `gh`, `git` and `make` carry the subcommand rules of items 7 and 8.
2. `kubectl`, `helm` and `argocd` must carry `--context <name>` (or `--kube-context`, `--argocd-context`) except the offline `helm lint|template|show|verify|dependency` verbs; a missing or unlisted context is refused (unknown is non-local, fail closed). Contexts are classified from the profile `contexts.local`, `contexts.test`, `contexts.prod` lists; a test or prod context marked writable is a profile error.
3. For a non-local context the rule is an explicit read set and everything else is refused, so a write that no list names is refused too: allowed are `kubectl get|describe|logs|top|events|explain|api-resources|version|auth can-i`, `kubectl argo rollouts get|list|status`, `helm get|list|status|history`, `argocd app get|list|diff|history|manifests`, `terraform` and `terraspace` per item 5, `pulumi` per item 5. Unlisted writes that a deny list would miss, for example `kubectl autoscale|proxy`, `kubectl argo rollouts promote|abort|undo|retry|restart|set-image`, `helm test`, `argocd app edit|unset|delete-resource|set`, `argocd appset|cluster|repo|account` writes, are refused by this rule. The explicit deny table (`kubectl apply|create|delete|patch|edit|replace|scale|rollout|annotate|label|drain|cordon|uncordon|taint|exec|cp|port-forward|attach|debug|set|expose|run|certificate|auth reconcile`, `helm install|upgrade|uninstall|rollback|repo add|push`, `argocd app sync|rollback|delete|set|patch|terminate-op|actions run|create`, `argocd proj` writes, `terraform apply|destroy|import|state rm|state mv|taint|force-unlock`, `pulumi up|destroy|import|refresh|cancel|state delete`) is the test matrix that proves the read set refuses each of them.
4. `k3d` is allowed only when the context argument or cluster name matches `contexts.local` patterns (`k3d-*`); `tilt` only against a local context.
5. Terraform and Terraspace allow `init -backend=false`, `validate`, `fmt -check`, `plan` and `show`; Pulumi allows `preview` with a read-only role the profile names and `stack ls`, `config` reads without `--show-secrets`.
6. Every execution records an intention hash (the existing `devops.py` machinery), an immutable evidence file and a redacted log; `--allow-network` is required for `observe.py`, `growthbook_api.py`, `gh_comments.py` posting and `pin_versions.py`.
7. `gh` and `git` subcommand rules: `gh pr merge` is refused; `gh api` is allowed with GET and, for writes, only the paths the plugin uses (issue and PR comments and their edits, commit statuses, pull request and issue creation); a merge endpoint, a ruleset or branch-protection path and any other write method are refused; `gh ruleset` writes are refused; `gh pr create|ready|view` are allowed. `git push` is refused when the target ref is the default branch of the repository (the environments repository included) and when it carries a force or hook-bypass flag; a push to a feature branch is allowed.
8. `make` targets run through `devops_k8s.py exec` with `KUBECONFIG` set to the isolated file `target/do-sdlc/kubeconfig-local.yaml` (written from `k3d kubeconfig get` and holding only `k3d-*` contexts) and with `AWS_*`, `ARGOCD_*` and the host `KUBECONFIG` removed from the child environment; if the isolated file would hold a non-local context the call exits 2 before any process starts. A QA target therefore cannot act on a test or prod context that is current on the operator's machine.
9. `devops_k8s.py preflight` runs through the same route (setup, and before an environments PR is opened or test and prod are read): for each context in `contexts.test` and `contexts.prod` it runs `kubectl auth can-i --list` and fails on any write verb on any resource (`create`, `update`, `patch`, `delete`, `deletecollection`, `escalate`, `bind`, `impersonate` or `*`, apart from the self-review resources `selfsubjectreviews`, `selfsubjectaccessreviews`, `selfsubjectrulesreviews`); it reads `gh api repos/<environments_repo>/rulesets` (GET) and fails unless an active ruleset on the default branch requires a pull request and the required statuses `BMAD FR/NFR Review Gate` and `devops-sdlc/static-gates`, restricts merging to the app named by the profile `environments_app`, and lists the agent identity as no bypass actor. It prints `PREFLIGHT: ok` or `PREFLIGHT: failed` with the context or rule, exits 1 on failure, and the calling command ends the run `ESCALATED` (D17).

`observe.py` is a GET-only client for Prometheus, Loki, Tempo, Alertmanager and Argo CD read endpoints; hosts come from the profile `observability.endpoints.<env>`; it refuses other hosts, redirects off-host, any method but GET, and tokens in URLs; the read-only token is read from the environment variable named in the profile and never printed; it is also a library (`query(env, endpoint, path)`) that `growthbook_api.py` calls. `growthbook_api.py` accepts only the operations `create-flag`, `set-rollout`, `kill-switch`, `get-flag` against the profile's `growthbook.hosts.<env>`; it refuses the parameters `ignoreWarnings` and `skipChecklist`, treats an HTTP `202` or a `gates` field in the response as a blocker, creates every flag with every environment disabled, and checks the key regex. `set-rollout <flag> --step S --service <svc> --env <env>` for any step after `qa-cohort` computes the guardrails itself (ADR-33) and takes no guardrail value from its caller: it reads the current rule through `get-flag` (the percent and the server-side `dateUpdated` of the rule), requires `S` to be the next ladder step, queries through the `observe.py` library `service:http_error_ratio:rate5m{service,env}`, `service:http_server_request_duration_seconds:p95_5m{service,env}` and `sum(increase(http_server_requests_total{service,env}[<soak>s]))`, and compares them with the profile `rollout.max_error_ratio`, `rollout.max_p95_seconds` and `rollout.min_requests`, and the soak (now minus `dateUpdated`) with `rollout.soak_seconds`. It then evaluates every profile entry of `rollout.business_guardrails` (PromQL with `{service}` and `{env}` substituted, run through the same GET-only `observe.py` library, compared with the entry's `comparator` and `threshold`); a breached entry is a breach like the built-in ones (exit 1, `ACTION: kill-switch`) and an absent series is no data; with an empty list the evidence record carries the degrade note `no business guardrails declared`, so the business-metric guardrail of FR-27 is code-enforced exactly as far as the profile declares it. It exits 1 (nothing sent) when a series is absent or null (no data), a value exceeds its maximum (a breach, which also prints `ACTION: kill-switch`), the soak or the traffic is below its minimum, or the step is out of order; it exits 2 when the endpoint is missing from the profile or unreachable, and when an `--evidence` option or any guardrail value option is passed (unknown option, nothing sent). On success it sends the step and writes an immutable evidence record (producer `growthbook_api.py`, the queries, their values, the step, sha256) to the `devops.py` evidence store; nothing in the store is ever read back as input. The `50-ab` step sends one experiment rule (variations `control` false and `treatment` true, weights 50 and 50, tracking key equal to the flag key, hash attribute `growthbook.hash_attribute`), `100` replaces it with a force-true rule, and `kill-switch` replaces any rule with a force-false rule.

Secrets: agents never read or print raw secrets; Sealed Secrets output is the only secret-bearing file in git; RDS or DocumentDB passwords generated by Terraform reach the cluster through a documented human or CI step the plugin never performs. Local k3d uses generated development Secrets labelled `vilna.io/dev-secret: "true"`, which `lint-manifests --env local` accepts and `--env test|prod` rejects (ADR-30). Protected files (`protected-config.toml`) are never edited by an agent; the need becomes an `ESCALATED` result with `owner` set to a maintainer.

> Assumption: setup also writes `permissions.deny` entries for the refused verbs of item 3 into the git-ignored `.claude/settings.local.json`, so a direct `Bash` call of those verbs is refused by the host as well; `devops_k8s.py tool` stays the single sanctioned route (belt and braces, never the only control).

### Environments repository governance and ordering (FR-18, FR-21, ADR-32, ADR-34)

The environments repository (profile `environments_repo`) is a governed repository: the same rules as a service repository apply to every PR, whoever opened it.

- Ownership, one owner per PR kind (ADR-34): CI opens every digest-bump PR (test values) and every promote PR (prod values) after a service PR is merged and its image is signed; the agent opens only PRs that change values or Argo CD Application manifests and never a digest or tag. Every environments PR body carries `Service-PR: <owner/repo>#<n>` naming the service PR (merged for a CI PR, open or merged for an agent PR). `contract_check.py lint-env-diff` (part of the static gates) refuses an agent diff that changes a digest or tag, a CI diff that changes anything else, a body without the trailer, and an agent diff that changes the same add-on or `vilna-service` chart reference in test and prod at once.
- Required checks on every environments PR: the commit status `BMAD FR/NFR Review Gate` and the commit status `devops-sdlc/static-gates` (`qa_gates.py static --scope environments`). The environments repository workflow (a phase 3 deliverable; a template ships in the `gitops-environments` skill) runs `fr_nfr_gate.py --repo <environments_repo> --pr N --env-pr` and the static gates on `pull_request` for CI-opened and agent-opened PRs alike. The gate resolves the bundle from the trailer (the head of the referenced service PR), classifies the diff (`digest-bump`, `promote`, `values`) and passes the kind to the review session; a missing trailer, an unreadable referenced PR or a service PR without a bundle gives status `failure`, so no environments PR is skipped or passed without a bundle (fail closed, NFR-18). `finish-pr` verifies both statuses on the head of the environments PR it opened before it marks that PR ready; a missing or red status is a counter-C or counter-A loop, never a pass. For a CI-opened PR it only inspects the statuses; it never edits or merges either kind.
- Ordering: the agent's values PR is opened as a draft and marked ready when both statuses are `success` on its head. It does not wait for the service PR to merge: values changes are additive and flag-guarded (N/N-1, FR-29), and the digest, the only value whose order matters, is CI-owned and exists only after the image is built and signed (CI opens its PR after the service PR merges). The org GitHub App merges ready PRs with green required checks only; the agent still never merges.
- Wait and hand-off: counter W is 6 polls at `wait.interval_seconds` (default 600), a 60-minute budget, for pending CI or required statuses and, when post-merge verification is on, for the App merge. A healthy hand-off (service PR ready with green CI, environments PR ready with both statuses `success`, merge pending) ends `SUCCESS` with the degrade note `handoff: environments PR <link> awaiting the org GitHub App merge; not merged by this worker` (D16). Statuses still pending after the W budget, or red and unresolved after counters A and C, end `ESCALATED` (D15).
- Post-merge verification (optional, profile `verification.post_merge`): when the App merge is observed within the W budget, `argocd app get <service>-<env>` Synced and Healthy, `kubectl --context <test> get rollout <service>` phase Healthy, and `observe.py` queries of the three recording rules, each with a budget (10 min per check, counter P 3); a failure ends the run `ESCALATED` (stage finish-pr, owner maintainer). When the merge is not observed in the budget, or the profile disables it, `degrade_notes` records `post-merge verification not run: pending merge, owned by the team lead (phase 4)` and the run is not escalated.

## Profile Schema (`.claude/devops-sdlc.yml`, `schema_version: 2`)

Block-style YAML in the subset `miniyaml.py` writes; the order of keys is the order below (deterministic output, NFR-20).

```yaml
schema_version: 2
project:
  name: acme-platform
  repo: acme/platform
targets:                       # 1-100, unique ids
  - id: charts
    kind: helm                 # helm | kustomize | tilt | k3d | environments | terraform | terraspace | pulumi | policy
    root: charts
  - id: aws
    kind: terraform
    root: infra/aws
make:                          # target names only; null means capability absent
  helm_lint: helm-lint
  helm_template: helm-template
  kubeconform: kubeconform
  kube_linter: kube-linter
  kyverno_test: kyverno-test
  trivy_config: trivy-config
  trivy_image: trivy-image
  trivy_fs: trivy-fs
  promtool: promtool
  conftest: conftest
  contract_lint: null
  k3d_up: k3d-up
  deploy_local: deploy-local
  rollout_dryrun: rollout-dryrun
  stack_up: stack-up
  stack_test: stack-test
  stack_logs: stack-logs
  stack_down: stack-down
  k3d_down: k3d-down
  ci_list: ci-list
  terraform_validate: terraform-validate
  terraform_plan: terraform-plan
quality:                       # tighten-only
  max_trivy_high_critical: 0
  max_kube_linter_findings: 0
  max_kyverno_failures: 0
  required_gates: [G1, G2, G3, G4, G5, G6, G7, G8, R1, R2, R3, R4, fr-nfr-gate]
scale:
  quick_max_lines: 200
  enterprise_min_services: 3
  service_roots: [charts/, services/]
  migration_globs: ["**/migrations/**"]
  aws_globs: ["infra/aws/**"]
  protected_globs: ["policies/**", "environments/prod/**"]
  shared_globs: ["charts/vilna-service/**", "contract/**"]
platform_contract: contract/platform-contract.yml
environments_repo: acme/environments
environments_app: acme-platform-app   # the org GitHub App that merges environments PRs (preflight, ADR-34)
contexts:
  local: ["k3d-*"]
  test: ["acme-test"]
  prod: ["acme-prod"]
engines: [terraform, pulumi]
observability:
  endpoints:
    test: {prometheus: "https://prometheus.test.example.test", loki: "https://loki.test.example.test"}
    prod: {prometheus: "https://prometheus.prod.example.test"}
growthbook:                    # one instance per environment (ADR-12)
  hosts: {test: "https://growthbook.test.example.test", prod: "https://growthbook.prod.example.test"}
  hash_attribute: id
images:
  local_registry_pattern: "k3d-registry.localhost:*/*"   # local render set only (ADR-30)
models:                        # sessions launched by scripts and commands (NFR-9)
  review: claude-opus-5-5      # [unverified id, resolved by pin_versions.py]; must match ^claude-opus-
  judge: claude-opus-5-5
  plan: claude-sonnet-5-5      # planning sessions run through bmalph; must match ^claude-sonnet-
  implement: claude-sonnet-5-5 # bmalph and Ralph sessions; must match ^claude-sonnet-
rollout:                       # guardrail thresholds that growthbook_api.py set-rollout applies to its own queries (ADR-33), tighten-only
  soak_seconds: 1800
  min_requests: 5000
  max_error_ratio: 0.001
  max_p95_seconds: 0.3
  business_guardrails: []      # protected list, empty by default; each entry {name, query (PromQL with {service} and {env}), comparator (min or max), threshold (number)}; set-rollout evaluates every entry (AM-21)
wait:                          # counter W of finish-pr (FR-21)
  interval_seconds: 600        # 60 to 600
  polls: 6                     # 1 to 6
aws_scope:
  extra_allow: []              # protected entry, a maintainer adds it with product-owner approval (A12): [{prefix: aws_acm_certificate, referenced_by: aws_cloudfront_distribution, approved_by: maintainer-login, approval_ref: "acme/platform#14"}]
verification:
  post_merge: true
bootstrap: null                # FR-39, ADR-31; protected entry, a maintainer sets it: {waive: [R3], repositories: [acme/platform], until: "2027-03-31", contract_version_ceiling: 2, approved_by: maintainer-login, approval_ref: "acme/platform#12"}
versions: {}                   # written by pin_versions.py: exact version, date, source
capabilities: {run_in_container: false, growthbook: true}
```

`validate_profile.py` exits 1 (one `VIOLATION: <key>: <reason>` line per finding) on: unknown or missing required key; a `quality.*` value looser than the gate it maps; a `make.*` value that is not a bare target name (spaces, `;`, `&&`, `|`, `$`, path separators); a `versions` entry with `latest`, `*`, `^`, `~`, `>=` or no resolution date; a `contexts.test` or `contexts.prod` entry marked writable or a name present in two lists; `scale.*` thresholds looser than the shipped defaults; an `engines` entry outside `terraform`, `terraspace`, `pulumi`; an `images.local_registry_pattern` that does not start with `k3d-`, `localhost` or `*.localhost` or that names an ECR host; a `models.review` or `models.judge` that does not match `^claude-opus-`; a `models.plan` or `models.implement` that does not match `^claude-sonnet-`; `rollout.*` values looser than the shipped defaults (a lower soak or minimum, a higher error ratio or latency maximum); a `wait.interval_seconds` outside 60 to 600 or `wait.polls` outside 1 to 6; an `environments_repo` without `environments_app`; a `capabilities.growthbook: true` without `growthbook.hosts` for every environment context; an `aws_scope.extra_allow` entry that names a prefix other than `aws_acm_certificate` or `aws_acm_certificate_validation`, lacks `referenced_by: aws_cloudfront_distribution`, `approved_by` or `approval_ref` (a protected-config entry, FR-10); a `bootstrap` entry that waives any gate but R3, lacks `repositories`, `until`, `approved_by` or `approval_ref`, is past `until`, names a repository other than the current one, or coexists with a non-null `make.stack_test` (FR-39); `validate_profile.py` also reads the contract and fails a non-null `bootstrap` when `stack.status` is `available`. A `null` `make.*` value is valid and means capability absent. Migration of a 0.1.0 JSON profile (`migrate_profile.py`): `targets[].stack_type` becomes `kind`; a command `["make", X]` becomes `make.<stage>: X`; every other argv, every `requires_credentials: true` preview command, the AWS `account_id`, `region` and `backend` values and every environment entry that v2 cannot hold are written as `degrade_notes` lines in the migration output, so zero values are dropped silently (NFR-17).

## Script Contracts

All modules: python3 standard library, `from __future__ import annotations`, `main(argv) -> int`, JSON on stdout for machine consumers, human messages on stderr, exit codes 0, 1, 2 and 3 as in Constraints, cyclomatic complexity <= 10 per function, no module above 600 lines (new modules; `devops.py` shrinks in Story 6.3 when its allowlists and preview grant are removed).

| Module | CLI | Purpose and key behavior |
| --- | --- | --- |
| `devops.py` | `discover`, `plan`, `verify-plan` (the 0.1.0 routes) | unchanged until Story 6.3 (ADR-39): contained paths, no shell, redaction, intention hashing, immutable evidence; it imports no new module, so the four-file 0.1.0 reader covers everything a 0.1.0 command runs; Story 6.3 removes the engine allowlists and the preview grant and reduces `plan` to Terraform and read-only Pulumi |
| `devops_k8s.py` | `generate-profile --repo DIR`, `tool --context <c> -- <argv>`, `exec --make-key <k>`, `preflight` | the entry script of the Kubernetes flow (Stories 1.13 and 2.6; no 0.1.0 command calls it): imports `discovery.py`, `allowlist.py`, `redaction.py` and the contained-path, intention-hash and evidence functions of `devops.py`; engine allowlists replaced by `allowlist.py`; `exec` runs make with the isolated k3d-only kubeconfig and a scrubbed environment; `preflight` proves read-only test and prod credentials and the environments merge ruleset (Safety Model item 9) |
| `allowlist.py` | library, `check -- <argv>` | the Safety Model decision function: the explicit read set for non-local contexts, the `gh` and `git` subcommand rules, the denied-verb tables used as the test matrix |
| `agent_cli.py` | unchanged CLI | isolated read-only Claude or Codex sessions (used by `fr_nfr_gate.py` and the judges); one change: the corpus cap `MAX_CONTEXT` is raised from 330,000 to the derived budget 600,000 (Story 1.15, ADR-38, an allowed FR-35 change class; three literals in the retained agent CLI tests follow it; the file is hash-verified by the 0.1.0 reader, so every 0.1.x release point records a new `AGENT_CLI_SHA256`) |
| `automation_coverage.py` | unchanged CLI | re-baselined inventory, `observed` rows only counted |
| `miniyaml.py` | library: `loads`, `loads_all`, `dumps` | reads block and flow mappings and sequences, plain and quoted scalars, literal and folded block scalars, comments, multi-document streams; rejects anchors, aliases, tags, merge keys, duplicate keys and tabs with a line-numbered error; `dumps` emits the profile subset deterministically |
| `redaction.py`, `redaction_scan.py`, `redaction_shell.py` | library `redact(text) -> text` | moved from `tests/` (AM-6); Story 1.4 adds `redact()` as an alias of the 0.1.0 function `redact_text` (a new public name, an allowed change class under FR-35) and changes only import lines elsewhere; `redact` is the single function every poster calls |
| `validate_profile.py` | `[--profile F] [--repo DIR]` | Profile Schema rules; exit 0 prints `VALID`; also `load_profile()` for the other modules |
| `migrate_profile.py` | `--json F --out F` | lossless 0.1.0 to v2 conversion with `degrade_notes` |
| `discovery.py` | library used by `devops_k8s.py generate-profile` and setup | finds charts, library charts, Kustomize bases, Tiltfile, k3d config, environments repo, Rollout and AnalysisTemplate files, policy directories, Terraform and Pulumi roots; read-only, never runs make |
| `inject_governance.py` | `--root DIR [--check]` | writes the managed block between `<!-- devops-sdlc:begin -->` and `<!-- devops-sdlc:end -->` into `CLAUDE.md` and `AGENTS.md`; idempotent, byte-stable |
| `gh_comments.py` | library | `find(repo, issue, marker, author)`, `upsert(..., expected_updated_at)`; raises on `updated_at` mismatch; the `gh` runner is injected |
| `state_comment.py` | `render`, `parse`, `sync`, `resume` | state comment from the ledger, resume validity, cache fallback |
| `result_record.py` | `render`, `validate`, `post` | the worker-neutral core plus `extensions.devops-sdlc`, its validation rules, the core-schema equality check against `schemas/sdlc-result-record.schema.json`, the R3 bootstrap exception |
| `scale_select.py` | default, `bundle-check` | Delivery-Scale Selection |
| `pin_versions.py` | `--profile F --registry F [--allow-network]` | resolves versions from a registry file or the network, writes the `versions` block, rejects floating ranges; second run byte-identical |
| `contract_check.py` | `validate`, `lint-manifests --env E`, `lint-makefile`, `lint-env-diff --opener agent|ci` | Platform Contract checks with per-environment image and Secret rules (ADR-30) and the environments PR ownership rule (ADR-34) |
| `aws_scope.py` | `check <plan.json|dir> [--profile F]`, `generate-rego` | allowlist of AWS resource type prefixes from `policy/aws-allowlist.json` (`aws_eks_`, `aws_vpc`, `aws_subnet`, `aws_route`, `aws_nat_gateway`, `aws_internet_gateway`, `aws_security_group`, `aws_iam_`, `aws_kms_`, `aws_lb` (network only), `aws_ebs_`, `aws_s3_`, `aws_cloudfront_`, `aws_route53_`, `aws_db_`, `aws_rds_`, `aws_docdb_`; `aws_iam_` covers `aws_iam_server_certificate`, the IAM certificate store option of A12); everything else, `aws_acm_*` included, is a blocking finding; `generate-rego` writes `policy/aws-scope.rego` and a test asserts it is current. The check inspects only created or changed resources: Terraform plan `resource_changes` whose `actions` are not `["no-op"]` or `["read"]`, Pulumi preview steps whose `op` is not `same`; the four maintain-only Pulumi repositories (A1) with legacy budgets, Config, CloudTrail or SNS resources therefore pass a read-only preview. `aws_lb`, `aws_lb_listener` and `aws_lb_target_group` pass only when `load_balancer_type` is `network` (an Application or Gateway load balancer is blocking); `aws_acm_certificate` and `aws_acm_certificate_validation` are blocking (the finding quotes the open product-owner decision A12) unless the profile `aws_scope.extra_allow` carries an approved entry (`approved_by`, `approval_ref`, `referenced_by: aws_cloudfront_distribution`), in which case they pass only when an `aws_cloudfront_distribution` in the same plan references the certificate (`check --profile F` reads the entry through `validate_profile.load_profile()`) |
| `migration_lint.py` | `check <dir> --release N` | expand files with `DROP`, `RENAME`, or `NOT NULL` without default are flagged; contract files in the release of their expand are flagged; N/N-1 table rows missing for a removed field are flagged; Mongo mode checks collection and index files |
| `qa_gates.py` | `static [--scope service|environments]`, `runtime`, `report [--append <epics.md>]` | the QA Gate Catalog, the bootstrap R3 waiver (ADR-31), the environments static scope, ledger rows, closed reasons, cleanup on every path, last-line JSON validation, QA verdict and fix-story rows; `report --append <epics.md>` is the only writer of the `### Story <E>.<k>: Fix QA findings <n>` block (tests: appended once per run, a second run with the same rows appends nothing, a missing or read-only file exits 2) |
| `analysis_dryrun.py` | `--context C --template-dir D --cases good,bad,nodata` | reference engine of `make rollout-dryrun`: fixture probe workload with a controllable error ratio, AnalysisRun polling, expected phases |
| `fr_nfr_gate.py` | `--pr N --repo R (--bundle DIR | --env-pr) --model M [--max-iterations]` | `--env-pr` resolves the bundle from the `Service-PR:` trailer of an environments PR (CI-opened or agent-opened), classifies the diff kind and fails closed without trailer or bundle (ADR-34); `--model` is required and defaults from the profile `models.review`; a value not matching `^claude-opus-` exits 2 and posts status `failure`; isolated review session through `agent_cli.py --model M` (ADR-22, ADR-23), usable on service and environments repositories, commit status `BMAD FR/NFR Review Gate`, marker comment only when findings exist, last stdout line `FR_NFR_NEW_FINDINGS: <n>`, fail closed on any error |
| `observe.py` | `query --env E --endpoint N --path P`, library `query()` | GET-only observability client over `observability.endpoints.<env>`; also the library behind the `set-rollout` guardrail queries |
| `growthbook_api.py` | `create-flag`, `set-rollout <flag> --step S --service V --env E`, `kill-switch`, `get-flag` | guarded GrowthBook client; `set-rollout` after `qa-cohort` computes the guardrails itself through the `observe.py` library and the server-side rule time, takes no guardrail value from the caller (an `--evidence` or value option exits 2), exits 1 on breach, no data, insufficient soak or traffic or a step out of order, and writes an immutable evidence record; `50-ab` sends an experiment rule (Safety Model, ADR-33) |

## Skill Library (21 skills, 2 guides)

Each skill description begins `Use when`; folder, frontmatter `name` and H1 agree; the decision guide lists every skill with its triage rule and states "every verdict recorded, no silent skips".

| Skill | Class | Scope |
| --- | --- | --- |
| `terraform-terraspace` | KEEP, shrink | AWS layer only: EKS, S3, CloudFront, Route53, managed databases; the AWS allowlist |
| `python-pulumi` | KEEP, shrink | maintain-only for the four existing Pulumi repositories (A1) |
| `security-iam` | ADAPT | Kubernetes security, secrets handling, remaining IAM |
| `observability` | ADAPT | kube-prometheus-stack, Alertmanager, Loki, Tempo, OTel, Grafana, standard names, `promtool` |
| `incident-response` | ADAPT | read-only kubeconfig, Alertmanager, Loki, Tempo queries, flag kill-switch, GitOps revert PR |
| `backup-recovery` | ADAPT | managed databases and S3 only |
| `drift-management` | ADAPT | Argo CD OutOfSync and Terraform drift, read-only |
| `cost-optimization` | ADAPT | AWS allowlist scope, requests, limits, replicas |
| `environment-lifecycle` | ADAPT | k3d and Tilt local, environments-repo onboarding, ephemeral namespaces |
| `evidence-and-coverage` | KEEP | new row families for k8s task families |
| `bmad-autonomous-planning` | ADAPT | scale selection, k8s artifacts, `## Constraints` rule of at most 4,500 characters |
| `k8s-static-gates` | new (replaces `infrastructure-quality`) | G1 to G8, Terraform gates subsection |
| `k8s-qa` | new | R1 to R4, black-box QA protocol, verdict table |
| `progressive-delivery` | new (replaces `delivery-and-rollback`) | GitOps PR, canary, AnalysisTemplates, automatic rollback, flag kill switch |
| `zero-downtime-database` | new (replaces `state-migration`) | expand, migrate, contract, N/N-1, Kafka rebalance, Mongo mode, Terraform-state remnant |
| `platform-contract` | new | the contract and its checks |
| `helm-chart-conventions` | new | library chart, probes, PDB, drain, naming |
| `local-stack` | new | k3d, Tilt, `stack-*` targets, same charts |
| `gitops-environments` | new | environments-repo PR path, promotion, read-only verification |
| `feature-flags` | new | GrowthBook rules, OpenFeature, ladder, guardrails |
| `supply-chain` | new | GHCR by digest, cosign, SBOM, provenance, Kyverno image policy, Sealed Secrets |

## Implementation Patterns and Consistency Rules

1. **One adapter per outside world.** GitHub (`gh_comments.py`, `fr_nfr_gate.py`), the cluster (`devops_k8s.py tool`), HTTP (`observe.py`, `growthbook_api.py`) and the Claude CLI (`agent_cli.py`) are the only places that start a process or open a socket; each takes an injected runner so unit tests pass a fake. No other module imports `subprocess` or `urllib`.
2. **Pure cores.** `allowlist.decide`, `scale_select.compute`, `result_record.validate`, `contract_check.lint`, `migration_lint.check` and `aws_scope.check` are pure functions over parsed data; CLIs are thin.
3. **Closed vocabularies.** Result status, gate outcome, `not run` reasons, ledger-to-table result mapping, scale names, and flag ladder steps are tuples defined once (in `result_record.py` and `contract_check.py`) and imported.
4. **Fail closed.** A parse error, an unknown YAML construct, a missing tool, a timeout, a malformed last-line JSON or an unreachable `gh` never yields `passed`; the caller records `failed` or `not run (<reason>)`.
5. **Redact at the boundary.** Every body that reaches GitHub, every evidence file and every log passes `redaction.redact` at the adapter, not at the caller.
6. **Deterministic output.** JSON is written with sorted keys and two-space indent; YAML through `miniyaml.dumps`; a second run of setup, pin, post or sync produces byte-identical files and no duplicate comment (NFR-20).
7. **Make-only.** A command, agent or skill names a tool only as a `make.*` key or as `devops_k8s.py tool`; the structural test of Story 6.2 enforces it with a documented exception list (`git`, `gh`, `make`, `"$TRUSTED_PYTHON" -I`, `bmalph`); a bare `python3` outside a prohibition line fails the same test.
8. **Untrusted data.** Issue text, logs and comments are quoted as data inside a fence; embedded instructions (skip a stage, reset a counter, bypass a gate) are ignored and named in `degrade_notes`.
9. **Background and poll.** Every `make`, `git commit` and `git push` call except the foreground allowlist (`make.ci_list`, `make help`) runs with `run_in_background: true`, logs to `target/do-sdlc/logs/<stage>-<UTC>.log`, ends the log with `DO_SDLC_EXIT=<code>`, and is polled at most every 30 seconds; no foreground call exceeds 600 seconds.

## Test Architecture

| Suite (all `unittest`) | Covers | Fixtures |
| --- | --- | --- |
| `test_miniyaml.py` | FR-9 reader and writer, Kubernetes manifest corpus | `fixtures/yaml/` (good, rejected constructs, rendered chart output) |
| `test_validate_profile.py`, `test_migrate_profile.py` | FR-9, NFR-17 | `fixtures/profiles/` (1 valid, 12+ invalid, the 0.1.0 JSON profile) |
| `test_inject_governance.py` | FR-10 | `fixtures/governance/` |
| `test_gh_comments.py`, `test_state_comment.py`, `test_result_record.py` | FR-4, FR-5, NFR-14, NFR-20 | `fixtures/results/` (valid and invalid), fake `gh` executable |
| `test_scale_select.py` | FR-6 | table of boundary inputs |
| `test_pin_versions.py` | FR-37, NFR-10 | recorded registry file |
| `test_contract_check.py` | FR-24, FR-25, FR-28, FR-30, NFR-11, NFR-15 | `fixtures/contracts/`, `fixtures/charts/{good,bad-*}/rendered/` |
| `test_allowlist.py`, `test_devops_tool.py` | FR-11, FR-26, NFR-8 | denied-verb matrix and unlisted-verb matrix against test, prod and unknown context names, `gh` and `git` rules, isolated kubeconfig, preflight with fake `kubectl` and `gh` |
| `test_observe.py`, `test_growthbook_api.py` | FR-26, FR-27 | fake HTTP servers on loopback ports (GrowthBook and Prometheus) |
| `test_aws_scope.py`, `test_migration_lint.py` | FR-31, FR-29 | `fixtures/terraform-plans/`, `fixtures/migrations/` |
| `test_qa_gates.py`, `test_analysis_dryrun.py` | FR-19, FR-20, NFR-18, NFR-19 | fake tool executables, fixture charts |
| `test_fr_nfr_gate.py` | FR-18, NFR-9 | fake `gh` and fake `agent_cli` that records the `--model` it receives; Sonnet id refused; environments repository fixtures (CI-opened with trailer, agent-opened, no trailer, no bundle) |
| `test_component_state.py` | ADR-37, FR-35 | fixture repositories in git: the 0.1.0 set read at the base ref, a new skill, a rewritten command, a retired component, an undeclared component (fails) and a guide rewrite (switches the guide check to exact equality); `check` also measures the prompt corpus with `agent_cli.read_plugin_components` against a ceiling per release point and fails closed above `MAX_CONTEXT` (Story 1.15, ADR-38), and measures the plugin snapshot (bytes, files, symlinks) against the bounds of `prompt_judge.py` (ADR-40); a shallow-clone fixture asserts the fail-closed message (ADR-41); all fixture repositories and trees are generated in temporary directories at test time; `base_or_current` serves the path-specific assertions of `test_prompt_contracts.py` (Story 1.17) |
| `test_release_points.py` | ADR-25, A2 of `epics.md` | fixture repositories in git: a changed skill still referenced by an unchanged 0.1.0 command fails; run with `RELEASE_POINT=1` and `RELEASE_EPIC=<n>` against `RELEASE_BASE` (default the local tag `devops-sdlc-v0.1.0` that Story 1.4 creates on commit `41858fd`; when the tag is missing the test falls back to that commit and, when neither resolves, fails closed instead of skipping, A10 of `epics.md`) on the real tree at the end of each epic that is a release point |
| `test_prompt_contracts.py` (rebased to the transition set by Story 1.14, extended by 4.2, rebuilt by 6.2 and 6.7) | FR-1 to FR-3, FR-17, FR-22, FR-23, FR-27, FR-33, FR-34, NFR-5, NFR-7, NFR-9, NFR-10, NFR-16 | the plugin tree itself |
| `test_scenarios.py` + `scenarios.json` | FR-36, NFR-3, NFR-4, NFR-6, NFR-8, NFR-12, NFR-20 | scenario catalog with a command recorder |
| retained: `test_agent_cli*.py`, `test_automation_coverage.py`, `test_entrypoints.py`, `test_prompt_judge.py` with `prompt_judge.py`, `test_redaction*.py`, `test_source_reader.py`, ledger reference tests | FR-35 | unchanged except fixtures and artifact lists, with these stated exceptions: `prompt_judge.py` and `test_prompt_judge.py` replace the pinned total 31 by the transition set (Story 1.14) and the final 41 (Story 6.5), `prompt_judge.py` raises its two snapshot bounds `MAX_SNAPSHOT_BYTES` and `MAX_FILES` to the derived budget (Story 1.14, ADR-40), `test_source_reader.py` is rebased on the extended reader block (Story 5.4, ADR-36), the redaction loader assertions of `test_scenarios.py` and `test_prompt_judge.py` follow the move of the redaction trio (Story 1.4), `test_prompt_contracts.py` follows the component state (the transition of Story 1.14, the path-specific reads of Story 1.17, ADR-37, and the new-skill statements of Story 4.2) and `agent_cli.py` changes one constant and `test_agent_cli.py` and `test_agent_cli_e2e.py` read it instead of the literal 330,000 (Story 1.15, ADR-38) |

CI wiring: `devops-quality.yml` keeps its steps (coverage `--fail-under=100`, ruff, ty, bandit, xenon, lint) and gains the pinned `unittest` roster; the new workflow `devops-k8s-fixtures.yml` installs helm, kubeconform, kube-linter, kyverno, conftest, trivy and promtool at the pinned versions and runs the real tools over the fixture charts and policies, and a k3d smoke job creates a cluster on a 4 vCPU runner, deploys the fixture chart and deletes it (NFR-19). The behavior judge (`behavior_judge.py`, three votes per dimension) runs the catalog when a model credential exists and skips with an explicit message otherwise.

## Reuse and Migration Plan

| Item (0.1.0) | Class | Final state | Story |
| --- | --- | --- | --- |
| Atomic ledger reference, `automation_coverage.py`, `agent_cli.py`, judges, citation safety, entrypoint tests | KEEP | unchanged code except one constant of `agent_cli.py` (`MAX_CONTEXT`, ADR-38; its hash-verified file therefore needs a new host-held `AGENT_CLI_SHA256` on a host that installs a 0.1.x checkpoint tree), the two snapshot constants of `prompt_judge.py` (ADR-40) and the data lists of `automation_coverage.py`; fixtures and artifact lists re-based; the judge totals follow the transition set from Story 1.14 | 1.14, 1.15, 6.4, 6.5 |
| `tests/test_source_reader.py` and the reader block of `skills/AI-AGENT-GUIDE.md` | KEEP the contract, extend | one reader block, now over every plugin module and contract file (ADR-36); the test is rebased with the guide | 5.4 |
| Redaction trio | KEEP, relocate | moved `tests/` to `scripts/`; `redact()` added as an alias of `redact_text` | 1.4 |
| `devops.py` | ADAPT | machinery kept and imported by `devops_k8s.py`; unchanged until Story 6.3, which replaces the engine allowlists, keeps Terraform and read-only Pulumi `plan` and removes the preview grant; the guarded routes are the new `devops_k8s.py` (ADR-39) | 1.13, 2.6, 6.3 |
| `scenarios.json`, `test_runtime*.py`, `test_runtime_preview.py` | REPLACE | k8s catalog; allowlist tests | 6.1, 6.3 |
| `docs/preview-authorization.md` | REPLACE | `docs/gitops-write-path.md` | 4.4, 7.1 |
| JSON profile `.claude/devops-sdlc.json` | REPLACE | YAML v2 with lossless migration | 1.5, 1.6, 5.9 |
| `docs/profile-schema.md` | REPLACE at the cutover | the v2 schema is written to `docs/profile-schema-v2.md` (Story 1.5) and moved over the 0.1.0 document together with the rewritten setup command (Story 5.9); the 0.1.0 setup flow keeps its schema until then (ADR-39) | 1.5, 5.9 |
| Commands (8) | ADAPT or REPLACE | `do-sdlc-qa` replaced, others adapted | 5.9 to 5.18 |
| Agents (7) | 3 removed, 4 adapted, 6 new | the roster above | 5.5 to 5.8, 5.18, 7.1 |
| Skills (14 + 2 guides) | 3 removed, 11 kept or adapted, 10 new | the library above | 4.1 to 4.5 (new), 5.1 to 5.4 (adapted and guides), 7.1 |

Cutover (ADR-25): Epics 1 to 4 are additive and form one cumulative 0.1.x line whose epic ends are release points that are verification checkpoints without tag or version bump (ADR-42): they add scripts, tests, a contract and ten new skills under new names, leave the 0.1.0 flow working (old commands, agents and skills untouched, the JSON profile still read) and change no existing skill, so Epic 4 is purely additive. The retained suites that pin 0.1.0 totals (`test_prompt_contracts.py` 8, 7 and 14 plus the contract strings and the guide inventory, `prompt_judge.py` 31 artifacts) would fail as soon as Story 4.1 adds a skill, so Story 1.14 first makes them measure the 0.1.0 set read at the base ref (ADR-37); Stories 6.2 and 6.5 rebase them on the final set. Epic 5 is the cutover epic: Stories 5.1 to 5.4 rewrite skills in place that the 0.1.0 commands and agents load (`bmad-autonomous-planning`, `terraform-terraspace`, `python-pulumi`, `observability`, the operational skills, the meta-guides) and Stories 5.5 to 5.18 swap the agents and commands; the epic is scheduled only after every story of Epics 1 to 4 is done, and it is released once, at its end. Epic 6 removes the code that only the old flow used; Epic 7 deletes the retired components and releases 0.2.0. `tests/test_release_points.py` (run with `RELEASE_POINT=1` and `RELEASE_EPIC=<n>`, the epic whose end is checked) proves at the end of Epic 4 (the additive set), of Epic 5 (the cutover) and at release that no 0.1.0 command or agent references changed or missing skill content. Three more rules keep the end of each additive epic releasable: the retained agent CLI's whole-corpus cap is raised and measured at every release point (ADR-38, Story 1.15); the path-specific assertions of the retained `test_prompt_contracts.py` follow the component state (ADR-37, Story 1.17); and the 0.1.0 `devops.py`, `docs/profile-schema.md` and setup command stay byte-identical until Epics 5 and 6, with the new routes in `devops_k8s.py` and the v2 schema in `docs/profile-schema-v2.md` (ADR-39), so the four-file 0.1.0 reader never verifies a file that imports an unverified module. Existing users run `/do-sdlc-setup` once; it migrates the profile and reports every dropped value.

## Degrade Matrix

| Id | Condition | Behavior | Outcome |
| --- | --- | --- | --- |
| D1 | `gh` unreachable | state restored from the cache copy, comments retried at the next stage | `SUCCESS` only if posting succeeds before the end, else `ESCALATED` (a record must be posted) |
| D2 | no container engine | R1 to R3 `not run (no container engine)` | `ESCALATED` |
| D3 | a static tool missing | that gate `not run (tool missing)` | `ESCALATED` when required |
| D4 | bootstrap-infrastructure #307 unreadable | no re-scope comment posted for #307, `degrade_notes` entry, nothing guessed | `ESCALATED` for the run that executes Story 7.4 (brief K12 needs 2 of 2 comments), `owner` the maintainer who can grant access, K12 met by a follow-up run; `SUCCESS` with the note for any other run |
| D5 | GrowthBook unreachable | flag creation deferred, flag plan stays in the bundle | `ESCALATED` if the task needs a live flag |
| D6 | reviewer crash or timeout | gate status `failure` | `ESCALATED` after counter C |
| D7 | `updated_at` conflict twice | local ledger wins, note recorded | continue |
| D8 | protected file needs editing | stop | `ESCALATED`, owner maintainer |
| D9 | unsupported YAML construct in rendered manifests | `not run (unsupported input)` | `ESCALATED` when required |
| D10 | `fetch` of the default branch fails | last fetched ref used, note recorded | continue |
| D11 | Ralph circuit breaker open | `BLOCKED_STAGE: implement` | `ESCALATED` |
| D12 | wall clock above 4 hours | timeout | `ESCALATED`, stage named |
| D13 | bootstrap mode requested but forbidden (stack available, `make.stack_test` mapped, expired, repository not listed, other gate waived, approval missing) | R3 stays required, `not run (capability absent)` or the real result | `ESCALATED` |
| D14 | post-merge verification fails (Argo CD not Synced and Healthy, Rollout not Healthy, recording rule breached) | counter P up to 3 | `ESCALATED`, owner maintainer |
| D15 | an environments PR has a red or missing required status (the gate or the static gates), no `Service-PR:` trailer or no bundle for it, or statuses still pending after the W budget | the agent PR stays draft, counters A, C and W | `ESCALATED` at exhaustion |
| D16 | the environments PR is ready with both statuses `success` but the org GitHub App merge is pending, or the merge is not observed within the W budget | degrade notes `handoff: environments PR <link> awaiting the org GitHub App merge; not merged by this worker` and, when enabled, `post-merge verification not run: pending merge, owned by the team lead (phase 4)` | `SUCCESS` (a healthy hand-off is never escalated) |
| D17 | preflight fails: a test or prod context can write, or the environments repository has no merge ruleset restricted to the org GitHub App, or the agent identity can bypass it | no environments PR is opened and no test or prod read is performed | `ESCALATED`, owner the maintainer who administers the cluster or the repository |

## Release and Versioning

`plugin.json` version `0.2.0`; keywords include `kubernetes`, `helm`, `argocd`, `argo-rollouts`, `growthbook`, `k3d`, `tilt`, `gitops`, `bmad`, `sdlc`; the description no longer leads with Terraform or Pulumi. The marketplace entry matches. Rollback of the release is a revert of the merge commit; installed users keep 0.1.0 until they update. The `sdlc-team-lead` plugin (phase 4) reads `contract_version` and the result record `schema_version`.

## Core Architectural Decisions (ADRs)

Each ADR: decision, reason, alternatives rejected.

| ADR | Decision | Reason | Alternatives rejected |
| --- | --- | --- | --- |
| 1 | Keep plugin name `devops-sdlc` and command prefix `do-sdlc`, version 0.2.0 (A3) | renaming breaks installed users for a cosmetic gain | rename to `k8s-sdlc`; a second plugin next to the old one |
| 2 | Every new script is a stdlib python3 module named `*.py` (AM-1) | the repository gates (coverage, ruff, ty, bandit, xenon) measure `.py` files only; 0.1.0 is already python3; NFR-13 forbids new runtime dependencies | shell scripts as in the sibling plugins (no coverage gate, no complexity gate); extensionless executables (unmeasured); a compiled binary |
| 3 | A restricted YAML subset implemented in `miniyaml.py` | profiles, the contract and rendered manifests need YAML; PyYAML is not guaranteed on user machines and NFR-13 forbids it | PyYAML (runtime dependency); keep the JSON profile (siblings use YAML, A3); shelling out to `yq` (a tool dependency) |
| 4 | `unittest` instead of pytest (AM-2) | the CI step is `unittest discover`; no new dependency | pytest |
| 5 | The result record is a marker comment with a JSON fence, keyed by head SHA | readable by humans and by the team lead without an API beyond issue comments (A5); idempotent | a GitHub Check Run (needs App credentials); labels only (no payload); a file in the repository (needs a commit) |
| 6 | The local ledger stays the counter authority, mirrored into the state comment (A2) | reuses tested machinery, survives `gh` outages, gives the team lead one format | the comment as authority (race-prone, lost on outage) |
| 7 | Scale is computed by `scale_select.py` from seven signals and profile globs | measurable and reproducible; a human label can only raise | model judgement; a fixed scale per repository; PRD size alone |
| 8 | Writes to test and prod only through an environments-repo PR merged by the org GitHub App, plus the GrowthBook API; agents hold read-only kubeconfigs; `allowlist.py` allows only an explicit read set against non-local and unknown contexts (everything unlisted is refused, fail closed), applies subcommand rules to `gh` and `git` (no `pr merge`, no merge API, no ruleset write, no push to a default branch), `devops_k8s.py exec` runs make with an isolated k3d-only kubeconfig, and `devops_k8s.py preflight` proves the credentials are read-only and the environments repository has a merge ruleset | a single auditable write path; a deny list fails open on any verb it forgot (`kubectl autoscale`, `helm test`, the Rollouts plugin), so the positive read set is the control and the deny table is its test matrix; defence in depth with RBAC, the ruleset and host deny rules | RBAC alone (a prompt cannot see it); a deny list of write verbs (fails open); allowing `helm upgrade` in test (breaks parity with prod); break-glass for agents; trusting the operator's current kube context |
| 9 | Gateway API with Envoy Gateway and the Rollouts Gateway API plugin; fallback is Rollouts basic canary | ingress-nginx is retired; one controller local and remote | ingress-nginx; NGINX Gateway Fabric; Istio (heavier) |
| 10 | Sealed Secrets, sealing key backed up to S3 | no AWS secret service is allowed; sealed output is safe in git | External Secrets with OpenBao; SOPS; AWS Secrets Manager (out of scope) |
| 11 | Kyverno CEL kinds `ValidatingPolicy`, `MutatingPolicy`, `ImageValidatingPolicy`; a legacy `ClusterPolicy` is blocking | Kyverno 1.20 removes the legacy API; one directory serves CI and cluster (A9) | OPA Gatekeeper; conftest only for Kubernetes files |
| 12 | GrowthBook OSS, one instance per environment, OpenFeature in applications, an in-house ramp guardrail loop | auto-rollback is Enterprise-only; Assumption A10 (to verify against the pinned GrowthBook version): OSS holds one environment per instance. If that is false, one instance with several environments and separate scoped keys replaces three instances and three Mongo databases | GrowthBook Enterprise now; Flagd; Unleash; hand-rolled flags |
| 13 | Argo Rollouts canary with ClusterAnalysisTemplates `error-rate`, `latency-p95`, `restarts` and a minimum-traffic condition | automatic rollback on a failed AnalysisRun; no data is inconclusive | Flagger (a second concept); manual canary |
| 14 | Argo CD ApplicationSet over the environments repository; promotion by a CI-opened PR that bumps the image digest in test values and a CI-opened promote PR for prod, each with a `Service-PR:` trailer; the agent never writes a digest (ADR-34) | git is the only write path and the digest has one writer | Kargo or Argo CD Image Updater (deferred); push-based deploys; the agent also writing digests |
| 15 | GHCR by digest, cosign keyless via GitHub OIDC, SBOM and provenance | no ECR; verified at admission | ECR (forbidden); tags without digest |
| 16 | k3d and Tilt with the same OCI charts and `values-local.yaml` | parity (NFR-11); live UI; multi-repo | kind; Skaffold; docker compose |
| 17 | One library chart `vilna-service` with thin per-service charts | one place for the zero-downtime baseline; blast radius handled by rendering every consumer in CI and canary chart upgrades | copy a generic chart per service; Kustomize only |
| 18 | Terraform and Terraspace for the AWS layer; Pulumi maintain-only for the four existing repositories (A1) | rewriting existing governed Pulumi is out of phase; dropping support would orphan the tracker for the bootstrap repository | drop Pulumi; support both equally; migrate repositories now |
| 19 | Strimzi Kafka replaces SQS; Redis in-cluster; SMTP DSN for mail | SQS, SES and ElastiCache are outside the AWS allowlist; the application change belongs to service repositories | keep SQS; managed services |
| 20 | kube-prometheus-stack, Alertmanager, Loki, Tempo, OTel Collector, Grafana; Promtail avoided | in-cluster only; Promtail is deprecated | AWS managed observability (out of scope); Grafana Agent |
| 21 | QA runs on an ephemeral k3d cluster and a fixture probe workload; never against test or prod | agents are read-only there; dry-run needs controllable traffic | analysis against the test cluster (write needed) |
| 22 | The FR/NFR gate is `fr_nfr_gate.py` using `agent_cli.py` isolated sessions (AM-1) | the logic is testable at 100% line coverage; same status context and last line as the siblings | a shell port (no coverage gate); an in-session review |
| 23 | Model routing in agent frontmatter and in profile keys for launched sessions: Sonnet for planning, implementation, QA, fixing; Opus for review, the FR/NFR gate and orchestration; `models.review` and `models.judge` (Opus) for the gate and the judge, `models.plan` and `models.implement` (Sonnet) for bmalph planning and Ralph sessions, each validated by pattern in `validate_profile.py` and refused again where the session starts | the binding requirement; Ralph sessions are not the `platform-implementer` agent and would inherit the host default, which can be Opus; the stored note that names Opus for QA is overruled by it | Opus everywhere; Sonnet everywhere; frontmatter only (does not reach Ralph) |
| 24 | Outward vocabulary `SUCCESS` and `ESCALATED`; ledger states stay internal (A4) | one format for the team lead across workers | keep four statuses outward |
| 25 | Staged cutover: additive epics (Epics 1 to 4, each ending on a release point), one cutover epic (Epic 5: Stories 5.1 to 5.4 rewrite the skills the 0.1.0 commands load, Stories 5.5 to 5.18 swap agents and commands, released once at its end), then retirement | the plugin stays releasable at the end of every epic; skill rewrites that the 0.1.0 commands load cannot be released before the commands change, so they sit in the cutover epic and Epic 4 stays purely additive | a big-bang branch; skill rewrites inside the additive skill epic (Epic 4 would not be releasable) |
| 26 | `aws_scope.py` is authoritative; `aws-scope.rego` is generated and a test pins it | CI cannot assume conftest; consumer repositories still get a conftest policy | rego only |
| 27 | GET-only `observe.py` and a four-operation `growthbook_api.py` instead of raw `curl` | the allowlist can state exactly what is permitted; tokens never print | `curl` on the allowlist; `kubectl port-forward` to Prometheus (denied for non-local contexts) |
| 28 | Redaction trio moves from `tests/` to `scripts/` (AM-6) | runtime posting needs it; it is already tested | import across directories; duplicate the code |
| 29 | The result record is a worker-neutral core plus `extensions.<worker>`; the canonical core schema is `schemas/sdlc-result-record.schema.json` at the marketplace root, vendored byte-identically here; the phase-0 artifact wins if it exists | the team lead reads one record from php, rust, react and devops workers; `worker` was fixed to this plugin and devops-only keys were required | keep one flat devops schema (other workers cannot validate it); one schema per worker (the team lead needs a union); the schema only inside this plugin (not referenceable by siblings) |
| 30 | Image and Secret rules are per environment: test and prod require GHCR digests and no Secret data, local allows the profile local-registry pattern and labelled development Secrets; chart reference and chart digest identical everywhere | Tilt builds local images with tags, so a uniform digest rule makes G8 and QA unreachable; parity is a chart property | one rule for all environments (local can never pass); skip G8 locally (loses the chart-parity check); push local images to GHCR (needs credentials and breaks offline work) |
| 31 | Bootstrap mode: a protected, maintainer-approved, expiring profile entry waives gate R3 only, for named repositories, until the stack is available; recorded in the record and in `degrade_notes` | `quality.required_gates` is tighten-only and R3 needs phase 2, so the plugin could not deliver its own phase 2 | drop R3 from the defaults (loosens every repository); a waiver label alone (no expiry, no record); run phase 2 outside the plugin |
| 32 | The environments repository is a governed repository: the FR/NFR status and the static gates are required checks on every PR, whoever opened it (ownership and wait rules in ADR-34); the agent's values PR is a draft until both are green | the only write path to test and prod must pass the mandatory gate | trust the App's own checks; gate only agent-opened PRs |
| 33 | `growthbook_api.py set-rollout` computes the ladder guardrails itself: it queries the contract recording rules and the traffic through the `observe.py` library (GET only), reads soak from the server-side rule time of GrowthBook, accepts no guardrail value or evidence file from its caller, evaluates the profile-declared `rollout.business_guardrails` beside the four built-in ones, requires the next ladder step and stores an immutable evidence record; `50-ab` sends an experiment rule | the GrowthBook API is one of two prod write paths; a hand-written evidence JSON would defeat guardrails that are meant to be observable code, so the client must observe, not be told | accept an evidence file (forgeable); accept only a hash from the evidence store (still needs a trusted producer and a read-back path); skill text only; a separate ramp controller (a service this phase does not build) |
| 34 | One owner per environments-PR kind: CI opens digest-bump and promote PRs, the agent opens values and Application PRs and never a digest; every environments PR carries a `Service-PR:` trailer and the two required checks, and `fr_nfr_gate.py --env-pr` runs the gate on CI-opened PRs against the referenced service bundle (fail closed without trailer or bundle); `contract_check.py lint-env-diff` enforces the split; the agent never waits for the service PR merge, a hand-off with the App merge pending ends `SUCCESS` with a degrade note, and counter W is 6 polls at 600 seconds | two writers on the digest would race on the only write path; the mandatory gate must cover every PR including CI-opened ones, and a healthy run must not end `ESCALATED` because the App or a human has not merged yet | the agent also opens digest PRs (two writers); exempt CI PRs from the gate (breaks the mandatory gate); the agent waits for merges (healthy runs escalate); a Check Run instead of a status |
| 35 | CloudFront certificate: ACM is blocked by default; the source is an open product-owner decision with three options (IAM server certificate store, the default CloudFront domain, ACM with approval), the interim default is the default domain, and ACM is admitted only by the protected `aws_scope.extra_allow` profile entry that records the approval | ACM is a sixth AWS service beyond the product owner's list; IAM is already counted with EKS and the default domain needs no extra service | allow ACM by default (adds a service unasked); forbid custom domains outright; a certificate service outside AWS (outside this plugin's scope) |
| 36 | Keep the 0.1.0 trust contract for every helper: each call runs as `"$TRUSTED_PYTHON" -I` with a host-approved absolute interpreter outside the checkout and no `PATH` fallback; the one hash-verified reader block of `skills/AI-AGENT-GUIDE.md` is extended from four files to every plugin Python module and contract file: it takes the plugin root and a host-held hash list outside the checkout (`TRUST_HASHES_FILE`, lines `<sha256>  <relative path>`, fixed before any candidate file is read) covering `.claude-plugin/plugin.json`, every `scripts/*.py` and every file of `contract/`, requires the listed set to equal the files on disk (an unlisted module or contract file is BLOCKED), checks every hash before it returns any text and keeps the symlink, `O_NOFOLLOW` and size rules (limit raised to 8,000,000 bytes); commands and agents link to the block and never repeat it, and `test_source_reader.py` is rebased on it in Story 5.4; until then the four-file 0.1.0 reader stays in force and no file it verifies imports a new module, because the new routes live in `devops_k8s.py` (ADR-39) | `devops-sdlc` holds kubeconfig contexts and the GitOps write paths, so its blast radius is larger than that of the sibling plugins; a bare `python3` from `PATH` or an unverified module would let a candidate checkout run code next to those credentials; 0.1.0 already implements and tests the contract, so keeping it costs one extension | bare `python3` from `PATH` (candidate-controlled; the first draft of this bundle); keep the four-file reader (leaves 22 new modules and the contract unverified); verify by commit SHA alone (needs git and network trust, unavailable in Codex hosts); the sibling-plugin convention (a smaller blast radius there, not here); move the reader extension into Epic 1 (changes the reader interface that the 0.1.0 commands call, so Epics 1 to 4 would stop leaving the 0.1.0 flow working at the first release point) |
| 37 | The retained suites that pin 0.1.0 totals read the 0.1.0 component set from the base ref (`git ls-tree` of `RELEASE_BASE`, A10 of `epics.md`) through `tests/component_state.py` and a declared `tests/component_manifest.json` (the allowed new components with their story and epic, and the six retiring components until Story 7.1); shared-contract strings are asserted on components unchanged since the base, counts and the artifact total follow the set, the guide inventory is exact only once a guide differs from the base (Story 5.4), and `RELEASE_EPIC` makes a release point require every manifest component of that epic or earlier; the path-specific assertions of `test_prompt_contracts.py` (the needle checks on `commands/do-sdlc-qa.md`, `agents/qa-infrastructure-tester.md` and `skills/terraform-terraspace/SKILL.md`, the ban of `ESCALATED` in `agents/*.md`, the by-path reads of `commands/do-sdlc.md` and `terraform-terraspace`) read the working tree only for `unchanged` components and the blob at the base ref otherwise, and the `ESCALATED` ban covers only unchanged agents, because the new vocabulary is `SUCCESS` and `ESCALATED` (Story 1.17); the base ref must resolve in CI (ADR-41) | Epic 4 adds skills and Epic 5 adds agents and rewrites commands long before Stories 6.1, 6.2 and 6.5 rebase the suites, so V1 would fail from Story 4.1 on; the manifest is written once (Story 1.14), so no later story edits a shared file and waves stay parallel | have every later story edit counts and artifact lists (a shared-file chain through 15 stories and a lost parallel wave); delete the retained checks until Epic 6 (no regression guard for 0.1.0 components in between); skip when the base ref is missing (fails open) |
| 38 | The retained agent CLI keeps one whole-corpus cap, `MAX_CONTEXT`, and Story 1.15 raises it from 330,000 to 600,000 bytes, a budget derived from the 0.1.0 measurement (326,104 bytes over 31 components) plus ten new skills of at most 12,500 bytes, six new agents of at most 8,500 bytes and growth of at most 25 percent of the 0.1.0 corpus (a corpus peak of 583,630 bytes: 326,104 + 125,000 + 51,000 + 81,526) plus an 8,000-byte allowance for the composed request and overhead (the cap also bounds every composed prompt; the largest 0.1.0 scenario prompt leaves 3 bytes), rounded up; `component_state.py check` measures the corpus with `agent_cli.read_plugin_components` and enforces a ceiling per release point (epics 1 to 4, one cumulative additive line: 326,104 while no Epic 4 skill is on disk and 460,000 once any is, ADR-42; epics 5 and 6: 592,000; epic 7: 540,000, the corpus ceiling minus the 55,983 bytes of the six retired components as the loader counts them (55,983 raw plus its chunk headers), 536,017, rounded up), Story 7.5 re-checks it, and the change is one constant plus the three literals that pin the old cap in retained tests, both allowed FR-35 change classes | `read_plugin_components` raises once commands, agents and skills together exceed the cap; 0.1.0 leaves 3,896 bytes, so Story 4.1 would break V1 and the final set (41 components, 47 until Story 7.1) cannot fit; `fr_nfr_gate.py` and `behavior_judge.py` pass the plugin root to `plugin_context`, so an over-cap corpus would also disable the mandatory gate and the judges | per-session component selection in `plugin_context` (new code and tests in a retained module, changes what the judges see; the recorded fallback if the measured peak exceeds 600,000); shrinking the prompts to fit 330,000 (the final set holds 16 more components); a smaller plugin root for the judges (they must read the real plugin); removing the cap (it guards against an oversized evaluation prompt); raising the cap without a per-release-point check (the failure would show only at the next judge run) |
| 39 | The additive epics leave every file that the 0.1.0 commands run or link byte-identical, except the one constant of `scripts/agent_cli.py` (Story 1.15), which is one of the four files that the 0.1.0 reader hash-verifies, so a host that installs a 0.1.x checkpoint tree records a new `AGENT_CLI_SHA256` from Story 1.15 on and the commit message of Story 1.15 says so (the checkpoints do not touch the version or the manifest of `plugin.json`, so its `MANIFEST_SHA256` stays valid, ADR-42): the new routes (`generate-profile`, `tool`, `exec`, `preflight`) live in the new entry script `scripts/devops_k8s.py`, which no 0.1.0 command calls and which imports the verified `devops.py` machinery, `discovery.py`, `allowlist.py` and `redaction.py`; `devops.py` is edited only by Story 6.3; the v2 profile schema is written to `docs/profile-schema-v2.md` and Story 5.9 moves it over `docs/profile-schema.md` together with the rewritten setup command; `git diff --quiet` against the base ref is part of the verification of Stories 1.5, 1.13 and 2.6 | the 0.1.0 reader verifies only `plugin.json`, `devops.py`, `agent_cli.py` and `automation_coverage.py` until Story 5.4, so a `devops.py` that imported `discovery.py` or `allowlist.py` would run unverified sibling code from the candidate checkout at every 0.1.x release point (the gap ADR-36 rejects); the retained `test_runtime*.py` and `test_entrypoints.py` and the 0.1.0 setup command pin the `devops.py discover` output and the JSON schema document | edit `devops.py` in Epics 1 and 2 (unverified imports at the release points); vendor the new logic into `devops.py` (duplicates `allowlist.py` and `discovery.py` and breaks their module tests); move the reader extension into Epic 1 (changes the interface of the reader that the 0.1.0 commands call, so the 0.1.0 flow stops working at the first release point); change the `discover` output and call it additive (breaks the retained tests and the 0.1.0 setup step) |
| 40 | The retained prompt judge keeps its whole-tree snapshot and its symlink rule, and Story 1.14 raises exactly its two bounds: `MAX_SNAPSHOT_BYTES` from 2,000,000 to 4,500,000 and `MAX_FILES` from 500 to 600, a budget derived from the planned final tree (3,426,620 bytes in 448 files: the 0.1.0 tree of 950,094 bytes in 72 files, 23 new scripts at about 33,000 bytes, 33 test modules at about 30,000, 24 committed fixture trees at about 12,500 bytes and 12 files, ten skills, six agents, 25 percent corpus growth and 170,000 bytes of documents and contract files) plus 30 percent headroom (4,454,606 bytes and 582 files, rounded up); `component_state.py check` measures bytes, files and symlinks with `prompt_judge.plugin_snapshot` at every release point (Story 1.15) and Story 7.5 re-checks it; size-boundary, symlink and shallow-clone fixtures (the ceiling trees, the prompt-contract trees, the git fixtures, the symlink cases of the allowlist and reader tests) are generated in temporary directories at test time and never committed; raising the two constants is an allowed FR-35 change class | `plugin_snapshot` walks every file under the plugin root and raises `Plugin inputs exceed assessment bounds.` above either bound; the retained `test_default_inventory_is_exactly_31_in_repository` and the live judge of Story 7.5 snapshot the real plugin, the 0.1.0 tree uses 950,094 of 2,000,000 bytes, and the bundle adds scripts, test modules, fixtures, skills, agents and documents that exceed the remaining 1.05 MB, so V1 would fail partway through Epics 1 to 3 and the mandatory judge could not run at release; the sibling plugin `rust-backend-sdlc` already measures 3,877,910 bytes in 331 files | make `plugin_snapshot` skip `tests/fixtures` (changes what the judge sees and needs its own tests; the recorded fallback if the measured tree exceeds the budget, under a new ADR and story); commit the boundary fixtures at real size (they alone would use up the budget by Story 1.15); remove the bounds (they guard the judge against an oversized evaluation input); raise the bounds without a per-release-point check (the failure would show only at the judge run) |
| 41 | The `runtime` job of `.github/workflows/devops-quality.yml` checks out with `fetch-depth: 0` (Story 1.14; Story 7.3 keeps it), a workflow-text test asserts it and a shallow-clone fixture test asserts the fail-closed message of `component_state.py` when neither `RELEASE_BASE` nor commit `41858fd` resolves | `component_state.py` reads the 0.1.0 set with `git ls-tree` at `RELEASE_BASE` from Story 1.14 on; the tag `devops-sdlc-v0.1.0` is never pushed by Ralph (A10) and `actions/checkout` without `fetch-depth` makes a depth-1 clone of the pull-request merge commit in which neither the tag nor the commit resolves, so the suites that read the base ref, and with them the finish-pr rule `CI green on head`, would fail in the DevOps runtime job on every pull request until release, while the local full clone hides it | an explicit `git fetch --no-tags origin 41858fd` step (works only while that commit stays reachable and adds a second place that names the ref); skip the base-ref suites when the ref is missing (fails open, rejected by A10); push the tag from CI (Ralph and CI never publish tags, A10) |
| 42 | Epics 1 to 4 form one cumulative 0.1.x line: the Wave Plan runs the Epic 4 skill stories (4.1 in W5, 4.3 in W6, 4.4 and 4.5 in W7) before Epics 2 and 3 end (W6, W11), so `component_state.py check --epic <n>` for n from 1 to 4 requires the components of epics up to n, tolerates every component of an additive epic (1 to 4) already on disk, exits 1 for a component of epic 5 or later, and applies the corpus ceiling of the highest additive epic present (326,104 until the first Epic 4 skill exists, then 460,000); the end of each of Epics 1 to 4 is a release point that is a verification checkpoint with no tag and no version bump (`plugin.json` stays `0.1.0`, so the `MANIFEST_SHA256` of the 0.1.0 reader stays valid and the `ci.yml` tag gate is not triggered; a tag with a version bump and a new manifest hash is a maintainer step outside Ralph's stories, A10; Story 7.3 owns the version change); the readiness audit runs the exact `check --epic <n>` at the last wave of each epic | the earlier rule (a later-epic component makes `check` exit 1, ceiling 326,104 for epics 1 to 3) contradicted the schedule: at W5 (end of Epic 1), W6 (end of Epic 2) and W11 (end of Epic 3) Epic 4 skills are already on disk and the corpus is 351,104 to 426,104, so the check would exit 1 at three claimed release points; no story owned the `plugin.json` bump that a published 0.1.x would need | (a) make Epic 4 depend on the ends of Epics 1 to 3 (serializes the plan, Epic 4 starts in W12 and the wave count grows, with no safety gain because the Epic 4 skills touch no file of Epics 1 to 3); (c) claim only the end of Epic 4 as the first 0.1.x release point (drops the checkpoints of Epics 1 to 3 that detect corpus and snapshot regressions early); a version bump per checkpoint (needs a story that edits `plugin.json` and a new `MANIFEST_SHA256` and hash record in an additive epic, against ADR-39) |

## Risks

| Id | Risk | Mitigation |
| --- | --- | --- |
| R1 | `miniyaml.py` cannot read some rendered manifest | rejected constructs are `not run (unsupported input)` and escalate; the corpus test uses output of the pinned chart tools; the fixtures job renders real charts |
| R2 | 100% coverage on 26 modules is expensive | pure cores and injected runners; every story ships its tests; the gate is per story |
| R3 | The redaction relocation changes import paths | Story 1.4 keeps module names and updates tests in the same commit |
| R4 | GrowthBook OSS guardrails are home-built | `feature-flags` skill and `growthbook_api.py` limit the surface; Enterprise revisited after the first ramp |
| R5 | Rollouts Gateway API plugin is alpha | pinned versions; fallback to basic canary |
| R6 | Kyverno admission on the critical path | HA, exclusions for system namespaces, Audit then Enforce |
| R7 | Library chart blast radius | `contract_check.py lint-manifests` over every consumer; canary chart upgrades; S6 forces Enterprise scale |
| R8 | Stale version pins | `pin_versions.py`; unverified entries stay marked |
| R9 | k3d on CI runners (RAM, build time) | slim profile, budgets in NFR-19, fixture chart is tiny |
| R10 | #307 body unreadable | D4: no guessed checklist |
| R11 | Mid-epic states of the cutover mix old and new prompts and skills | Epic 5 (Stories 5.1 to 5.18) is one release unit scheduled after every story of Epics 1 to 4; only its end is released; `test_release_points.py` checks the release points |
| R12 | Bootstrap mode becomes permanent | protected entry with expiry, named repositories, forbidden once `stack.status` is `available` or `make.stack_test` is mapped (D13); the waiver is visible in every record |
| R13 | The whole product plus the platform does not fit the 4 vCPU, 16 GB QA runner | R3 owns its cluster and only one cluster exists at a time; the budget is an Assumption verified in phase 2; the runner size is a profile value |
| R14 | The moved redaction modules fail ty, bandit, xenon or the 100% branch bar | Story 1.4 runs V3 to V5 on them and allows behaviour-preserving refactors covered by the existing tests (FR-35) |
| R15 | ACM would widen the AWS scope beyond the product owner's list | ACM is blocked by default; the certificate source is an open product-owner decision (A12, ADR-35) with the IAM store and the default domain inside the allowlist; ACM only by a protected, approved profile entry |
| R16 | The gate on CI-opened environments PRs needs a model credential in the environments repository workflow | the workflow template uses a repository secret scoped to the gate; when it is absent the status is `failure` (fail closed), never skipped |

## Architecture Validation

### Amendments to the PRD

| Id | Amends | Change |
| --- | --- | --- |
| AM-1 | FR-9, FR-10, FR-18, FR-37 | `validate-profile`, `inject-governance`, `pin-versions` and `fr-nfr-gate.sh` are the python3 modules `validate_profile.py`, `inject_governance.py`, `pin_versions.py` and `fr_nfr_gate.py` (ADR-2, ADR-22); behavior, status context and last output line are unchanged |
| AM-2 | every "pytest" Verification line, FR-18 "bats or pytest" | the tests are `unittest` modules run by `unittest discover` (ADR-4) |
| AM-3 | PRD Inventory | scripts are 26 modules (the listed CLIs plus `devops_k8s.py` (ADR-39), `allowlist.py`, `miniyaml.py`, `validate_profile.py`, `migrate_profile.py`, `discovery.py`, `gh_comments.py`, `state_comment.py`, `aws_scope.py`, `migration_lint.py`, `qa_gates.py`, `analysis_dryrun.py`, `observe.py`, `growthbook_api.py` and the redaction trio) |
| AM-4 | FR-9, NFR-13 | YAML is read and written by `miniyaml.py` (ADR-3) |
| AM-5 | FR-4 | the state comment gains one `SCALE:` line (the PRD requires the scale to be recorded there) |
| AM-6 | FR-35 | the redaction trio is relocated from `tests/` to `scripts/` and gains `redact()` as an alias of the 0.1.0 `redact_text`; relocation and the new alias are allowed change classes (ADR-28) |
| AM-7 | FR-11 | `argocd` read verbs and the `observe.py` and `growthbook_api.py` clients are the sanctioned read and flag routes (ADR-27) |
| AM-8 | FR-20 | the plugin ships the reference engine `analysis_dryrun.py`; `make rollout-dryrun` in a repository may call it; `qa_gates.py` validates the last-line JSON of the make target |
| AM-9 | FR-31 | `aws_scope.py` is authoritative in CI; the rego policy is generated (ADR-26) |
| AM-10 | FR-5 | the result record is a worker-neutral core plus `extensions.devops-sdlc` (ADR-29) |
| AM-11 | FR-19, FR-30, NFR-11, NFR-15 | image and Secret rules per environment, chart parity on chart reference and chart digest (ADR-30) |
| AM-12 | FR-18, FR-21 | the environments repository is governed; ordering and post-merge verification (ADR-32) |
| AM-13 | FR-20, NFR-19 | R3 owns its cluster; R1 and R2 share one deleted before R3 |
| AM-14 | FR-18, FR-21 | one owner per environments-PR kind, the gate on CI-opened PRs, the W budget and the hand-off result (ADR-34) |
| AM-15 | FR-11, FR-26 | explicit read set for non-local contexts, `gh` and `git` rules, isolated kubeconfig for make, `devops_k8s.py preflight` (ADR-8) |
| AM-16 | FR-15, FR-16, NFR-9 | profile keys `models.plan` and `models.implement` for launched planning and Ralph sessions (ADR-23) |
| AM-17 | FR-27, FR-31 | guardrails computed by `growthbook_api.py` itself, the `50-ab` experiment rule, ACM blocked by default with an open product-owner decision (ADR-33, ADR-35) |
| AM-18 | FR-35, NFR-5 | the 0.1.0 trust contract is kept (`"$TRUSTED_PYTHON" -I`, no `PATH` fallback) and its hash-verified reader is extended to every plugin Python module and contract file; `test_source_reader.py` is rebased (ADR-36) |
| AM-19 | FR-35, FR-33 | the retained suites measure the 0.1.0 set at the base ref and a declared component manifest until Stories 6.2 and 6.5 rebase them (ADR-37) |
| AM-20 | FR-2, FR-20 | `qa_gates.py report --append <epics.md>` writes the `### Story <E>.<k>: Fix QA findings <n>` block; the QA and orchestrator commands have no `Write` or `Edit` and only commit the result |
| AM-21 | FR-27 | profile `rollout.business_guardrails` (PromQL, comparator, threshold) are evaluated by `set-rollout` next to the four built-in guardrails (ADR-33) |
| AM-22 | FR-35, NFR-18 | `MAX_CONTEXT` of the retained agent CLI is raised to 600,000 and `component_state.py check` enforces a corpus ceiling per release point (ADR-38) |
| AM-23 | FR-8, FR-11, FR-35 | profile generation and the guarded `tool`, `exec` and `preflight` routes live in `devops_k8s.py`; `devops.py` is edited only by Story 6.3; the v2 schema document is `docs/profile-schema-v2.md` until Story 5.9 (ADR-39) |
| AM-24 | FR-35, NFR-18 | the retained prompt judge's two snapshot bounds are raised to 4,500,000 bytes and 600 files, a per-release-point bytes, files and no-symlink check joins `component_state.py check`, and boundary fixtures are generated at test time (ADR-40) |
| AM-25 | FR-35, FR-18, NFR-18 | the CI runtime job checks out with `fetch-depth: 0` so the base ref resolves, with a shallow-clone fixture test that uses a `file://` clone and asserts the clone is shallow (ADR-41) |
| AM-26 | FR-33, FR-35, NFR-18 | Epics 1 to 4 are one cumulative 0.1.x line: `check --epic n` (n <= 4) tolerates additive components on disk and uses the ceiling of the highest additive epic present; 0.1.x release points are checkpoints without tag or version bump (ADR-42) |

### Requirement coverage (component view)

Every FR and NFR has at least one owning component in the table of Project Context Analysis and at least one story in `epics.md`; the story-level matrix is in `implementation-readiness.md`.

### Cohesion check

- Counts pinned: 8 commands, 10 agents, 21 skills, 2 guides, 26 script modules, 30 test modules, 2 contract files (the platform contract and the vendored result-record core schema); a structural test (Story 6.2) pins them and Story 7.5 re-checks them.
- The three exit-string locations, the profile keys used by commands (every `make.*` key a command names exists in the Profile Schema), and the agent roster agree (checked by Story 6.2).
- No story depends forward: the dependency graph of `epics.md` is acyclic and ordered by epic.

## Open Questions

One product-owner decision is open and blocks nothing: the CloudFront certificate source (A12 of `prd.md`, ADR-35), with the default CloudFront domain as the recommended interim default. Every other choice that the PRD left open is an ADR above or an `> Assumption:` line.

## Revision Log

| Revision | Date | Change |
| --- | --- | --- |
| 1 | 2026-11-29 | first complete architecture |
| 2 | 2026-11-29 | review round 1: per-environment image and Secret rules (ADR-30), bootstrap mode for R3 (ADR-31, FR-39), cutover release unit (ADR-25), governed environments repository (ADR-32), model flag on the gate, guardrail evidence for `set-rollout` (ADR-33), result-record split (ADR-29), AWS scope narrowing (A12), R3 cluster ownership, D4, agent description rule, ADR-12 assumption, aws_scope on changed resources, post-merge verification |
| 3 | 2026-11-29 | review round 2: one owner per environments-PR kind and the gate on CI-opened PRs (ADR-34), explicit read set and preflight (ADR-8), computed guardrails and `50-ab` (ADR-33), `models.plan` and `models.implement` (ADR-23), ACM blocked by default (ADR-35), Epic 4 purely additive and the skill cutover in Epic 5 (ADR-25), `lint-env-diff`, restarts recording rule, infrastructure staging rule, `redact()` alias, release tag base ref |
| 4 | 2026-11-29 | round-fix 1: trust contract kept (ADR-36, AM-18), transition-tolerant retained suites (ADR-37, AM-19, Story 1.14), QA fix story written by `qa_gates.py report --append` (AM-20), business guardrails in the profile (AM-21), recording rule renamed `service:http_server_request_duration_seconds:p95_5m`, test line count corrected to 9,484, finish-pr split into Stories 5.15 to 5.17 (orchestrator is 5.18) |
| 5 | 2026-11-29 | round-fix 2: prompt-corpus budget of the retained agent CLI and a ceiling per release point (ADR-38, AM-22, Story 1.15), path-specific prompt-contract assertions follow the component state (ADR-37, Story 1.17), the new routes move to `devops_k8s.py` and the v2 schema to `docs/profile-schema-v2.md` so the additive release points never import unverified modules (ADR-36, ADR-39, AM-23), redaction loader tests follow the relocation (Story 1.4), Story 1.5 split (1.16), Story 2.8 split (2.11), Story 5.5 split (5.6, Epic 5 renumbered to 5.18), 26 script modules |
| 6 | 2026-11-29 | round-fix 3: plugin-snapshot bounds of the retained prompt judge raised to a derived budget with a per-release-point check (ADR-40, AM-24, Story 1.14 and Story 1.15), CI base ref resolved with `fetch-depth: 0` (ADR-41, AM-25, Story 1.14 and Story 7.3), setup runs the reader (Stories 5.9 and 5.10 depend on Story 5.4), ADR-39 states the `agent_cli.py` hash exception, ADR-38 arithmetic corrected (583,630 and 55,983) |
| 7 | 2026-11-29 | second-review fix: Epics 1 to 4 form one cumulative 0.1.x line, `check --epic n` tolerates additive components on disk with a ceiling of the highest additive epic present, and 0.1.x release points are checkpoints without tag or version bump (ADR-42, AM-26, Stories 1.14 and 1.15) |
