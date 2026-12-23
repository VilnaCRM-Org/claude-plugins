---
stepsCompleted:
  [
    step-01-init,
    step-02-context,
    step-03-starter,
    step-04-decisions,
    step-05-patterns,
    step-06-structure,
    step-07-validation,
    step-08-complete,
  ]
inputDocuments:
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/research.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/product-brief.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/prd.md
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/architecture.md (delta bundle; integrated 2026-12-13)
  - specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/architecture.md (format and depth reference)
  - plugins/devops-sdlc (v0.1.0 source, read for script, test and CI facts)
  - .github/workflows/devops-quality.yml, python-quality.yml, ci.yml, prompt-quality.yml and pyproject.toml (the repository gates)
workflowType: "architecture"
project_name: "devops-sdlc"
date: 2026-11-29
author: Winston (BMAD architect agent), autonomous run for the product owner's surrogate
mode: autonomous (menus skipped; every decision is an ADR or an inline Assumption)
---

# Architecture: Kubernetes-native `devops-sdlc` Claude Code Plugin (0.2.0)

This document is the implementation contract for `plugins/devops-sdlc/` 0.2.0. Two implementers who follow it must produce the same file tree, the same profile schema, the same script interfaces and the same component contracts. Where this document and the PRD differ, this document wins and names the PRD item it amends (marked **amends FR-n**; every amendment is also listed in
the "Amendments" table under Architecture Validation). Where it says nothing, the PRD holds.

Path conventions: `repo/` = the marketplace root (`/home/user/claude-plugins`); plugin paths (`commands/`, `scripts/`, `tests/`, ...) are relative to `plugins/devops-sdlc/`; `rs/` = `plugins/rust-backend-sdlc/`. FR, NFR, G and K ids are the PRD's and the brief's; A1 to A9 are the assumptions of `research.md`; ADR ids are this document's; AM ids are amendments.

> Assumption: the BMAD create-architecture workflow ran non-interactively. Step 2 is "Project Context Analysis"; step 3 (starter) maps to "the 0.1.0 plugin is the starter and the rust plugin is the format model"; step 4 is "Core Architectural Decisions"; step 5 is "Implementation Patterns"; step 6 is the structure and contract sections; step 7 is "Architecture Validation".
> Every menu was answered with the recommended option by the surrogate.
>
> Assumption: facts marked **[verified]** were re-checked in this session against the checked-out repository: the three repository workflows, `pyproject.toml`, the 0.1.0 scripts and tests, and `tools/plugin-quality/lint/`. Version numbers of third-party platform tools are those of `research.md` (seen 2026-11-29) and are re-resolved by `pin_versions.py` at implementation time.

## Tech Stack

The stack of the plugin itself, not of the services it works on.

- **Prompt components**: Technology and version floor: Markdown with YAML frontmatter in the Claude Code plugin format; Used for: 9 commands (with `do-sdlc-review-gate`), 16 agents, 32 skills, 2 meta-guides (0.3.0, AM-70)
- **Manifests and data**: Technology and version floor: JSON and a restricted YAML subset; Used for: `.claude-plugin/plugin.json`, the marketplace entry, `contract/platform-contract.yml`, `contract/result-record.core.schema.json`, the profile `.claude/devops-sdlc.yml`, `policy/hosting-allowlist.json`
- **Scripts**: Technology and version floor: python3 >= 3.10 standard library only (`argparse`, `json`, `re`, `subprocess` with an argument vector, `urllib.request`, `hashlib`, `tempfile`); Used for: 36 modules under `scripts/`
- **Test framework**: Technology and version floor: the standard library `unittest`, discovered with `unittest discover -s plugins/devops-sdlc/tests`; fake command-line tools written as executable files into a temporary directory placed first on `PATH`; Used for: 77 test modules (exact pin, re-pinned at release) and fixture trees
- **Quality tools (run through `uvx`, pinned)**: Technology and version floor: coverage 7.6.7 (branch, 100% floor), ruff 0.15.6 (complexity 10, line length 88), ty 0.0.21, bandit 1.8.6, xenon 0.9.3 (B, B, A); Used for: the `devops-quality.yml` gates [verified]
- **Repository tooling**: Technology and version floor: `tools/plugin-quality/lint/lint_all.py` (rules L1 to L29, PyYAML 6.0.3 for the linter only), markdownlint-cli2 through `npx`, `claude plugin validate --strict`; Used for: prompt and structure lint
- **CLIs the plugin drives in a target repository (always through a profile `make.*` target, except the guarded `devops_k8s.py tool`)**: Technology and version floor: make, git, gh >= 2.0, helm 4, kubectl, kubeconform, kube-linter, policy-tester, conftest, trivy, promtool, tilt, k3d, argocd (read verbs), cosign (verify), no `pulumi` command (validation is offline through
  `make.pulumi_validate`; previews are read from the CI artifact), the Claude or
  Codex CLI through `agent_cli.py`, bmalph; Used for: gates, QA, release-path pull requests, hosting layer checks
- **Platform tools the generated artifacts target (versions resolved by `pin_versions.py`)**: Technology and version floor: k3s on Contabo, Pulumi (Python) with the Contabo provider through the Terraform bridge, Cloudflare Free (DNS, Tunnel, Access, R2), Argo CD in core mode, Argo Rollouts and its Gateway API plugin, the edge gateway (agentgateway, Traefik fallback),
  cert-manager, Sealed Secrets, sigstore policy-controller with ValidatingAdmissionPolicy, GO Feature Flag with OpenFeature, VictoriaMetrics, VictoriaLogs, Vector, Perses, CloudNativePG on PostgreSQL 19 with pgBackRest backups to R2, Kafka as a plain StatefulSet, Valkey; Used for: the platform contract and skills

## Constraints

Binding rules for every story that implements this plugin (bmalph copies this section into `.ralph/PROJECT_CONTEXT.md`):

- Commit convention: every Ralph commit subject is `<type>(#<N>): story N.M <title>`, where `<N>` is the tracking issue number, `N.M` the story id and `<type>` one of `feat fix refactor build chore ci docs style perf test`, for example `feat(#31): story 1.3 profile validator`. Git hooks stay active: never `--no-verify`, `-n`, a `core.hooksPath` change or a force flag. Ralph
  commits locally and never pushes; the coordinating command pushes after review.
- Story verification rule: a story is done only when its acceptance criteria hold and every gate of this repository's plugin CI exits 0 from the repository root: `uvx --with pyyaml==6.0.3 coverage@7.6.7 run --rcfile=/dev/null --branch --source=plugins/devops-sdlc/scripts -m unittest discover -s plugins/devops-sdlc/tests`, then
  `uvx coverage@7.6.7 report --rcfile=/dev/null --fail-under=100`; `uvx ruff@0.15.6 check plugins/devops-sdlc` and `uvx ruff@0.15.6 format --check plugins/devops-sdlc`; `uvx ty@0.0.21 check plugins/devops-sdlc/scripts`; `uvx --python 3.12 'bandit[toml]@1.8.6' -c pyproject.toml -r plugins/devops-sdlc/scripts`;
  `uvx xenon@0.9.3 --max-absolute B --max-modules B --max-average A plugins/devops-sdlc/scripts`; `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py` (0 findings, all plugins); `npx --yes markdownlint-cli2` over the plugin's Markdown; `claude plugin validate plugins/devops-sdlc --strict`. A story that adds a script adds its
  `tests/test_<script>.py` in the same commit and keeps line and branch coverage at 100%.
  Note (2026-12-23): the direct bandit command above was replaced by `python3 tools/ci/bandit_scan.py plugins/devops-sdlc/scripts plugins/devops-sdlc/tests/ledger_reference plugins/devops-sdlc/tests/fixtures_runner.py`, and `markdownlint-cli2` is pinned: `npx --yes markdownlint-cli2@0.24.0`.
- Write scope: only `plugins/devops-sdlc/` plus `.claude-plugin/marketplace.json`, the root `README.md`, the marketplace-root `schemas/sdlc-result-record.schema.json`, `.github/workflows/devops-quality.yml` and the one new workflow `.github/workflows/devops-k8s-fixtures.yml`. Never edit `tools/plugin-quality/`, thresholds in `pyproject.toml` or workflows, another plugin,
  `_bmad/` or this bundle. Thresholds only tighten.
- Scripts: python3 standard library only, child processes by argument vector never through a shell, no `eval`, no network without `--allow-network`, every body redacted before it is written to GitHub, exit codes 0 success, 1 finding or failure, 2 usage or blocked, 3 concurrency conflict.
- Prompt files: each command has the H2s `Inputs`, `Procedure`, `Loop & exit condition`, `Iteration guard` (`MAX_ITERATIONS=5`) and `Failure escalation` (the seven-field `=== SDLC ESCALATION ===` block with `status: NOT MET`); agent `model:` follows the routing table (Sonnet: planner, implementer, ci-fixer, comment resolver; Opus: the QA tester, the four reviewers and the
  team lead); skill descriptions begin `Use when`.
- Generalization: none of `vilnacrm`, `user-service`, `apprunner`, `src/user`, `src/oauth` in `skills/ commands/ agents/ scripts/` outside fences whose opening line carries `# profile-example`; no path component named `_bmad` or `.ralph`.
- Trust: every helper runs as `"$TRUSTED_PYTHON" -I` with a host-approved interpreter outside the checkout and no `PATH` fallback, after the one hash-verified reader of `skills/AI-AGENT-GUIDE.md` covered `plugin.json`, every `scripts/*.py` and every `contract/` file against host-held hashes (ADR-36); until Story 5.4 the four-file 0.1.0 reader stays in force and no file it
  verifies imports a new module (ADR-39).
- Safety: nothing here applies to test or prod. The only writes toward them are pull requests on service repositories and on the platform repository (the release file and the `deploy/prod` ref belong to the org GitHub App); `kubectl`, `helm`, `argocd` and `pulumi` run only through `devops_k8s.py tool` with an explicit context.

## Project Context Analysis

**Requirements load.** 40 FRs (FR-1 to FR-40) and 21 NFRs (NFR-1 to NFR-21). They group into eight architectural concerns, each owned by one component family:

| Concern                                                | FRs and NFRs                                                                                         | Owning components                                                                                                                                        |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Stage machine, handles, escalation, run report, resume | FR-1 to FR-3, FR-7, NFR-6, NFR-7                                                                     | `commands/`, `sdlc-orchestrator`, `state_comment.py`                                                                                                     |
| Shared records: state comment, result record           | FR-4, FR-5, NFR-14, NFR-20                                                                           | `gh_comments.py`, `state_comment.py`, `result_record.py`                                                                                                 |
| Delivery scale                                         | FR-6                                                                                                 | `scale_select.py`                                                                                                                                        |
| Per-repository variance and governance                 | FR-8 to FR-10, FR-37, NFR-10, NFR-17                                                                 | profile `.claude/devops-sdlc.yml`, `validate_profile.py`, `migrate_profile.py`, `discovery.py`, `inject_governance.py`, `pin_versions.py`, `miniyaml.py` |
| Safety model                                           | FR-11, FR-12, FR-26, FR-27, FR-30, FR-31, FR-40, NFR-5, NFR-8, NFR-21                                | `allowlist.py`, `devops_k8s.py tool`, `observe.py`, `flag_files.py`, `hosting_scope.py`                                                                  |
| Platform contract and zero-downtime rules              | FR-24, FR-25, FR-28, FR-29, FR-32, NFR-11, NFR-15                                                    | `contract/platform-contract.yml`, `contract_check.py`, `migration_lint.py`, skills                                                                       |
| QA gates                                               | FR-19, FR-20, FR-39, NFR-18, NFR-19                                                                  | `qa_gates.py`, `analysis_dryrun.py`, `k8s-qa-tester`                                                                                                     |
| Review, gate, agents, skills, packaging, tests         | FR-13 to FR-18, FR-21 to FR-23, FR-33 to FR-36, FR-38, NFR-1 to NFR-4, NFR-9, NFR-12, NFR-13, NFR-16 | `agents/`, `skills/`, `fr_nfr_gate.py`, `tests/`, docs, manifest                                                                                         |

**Cross-cutting concerns** (one implementation each, referenced everywhere else): the profile as the single shared state between scripts, agents and commands; make-only execution (NFR-5); the 7-field escalation block; the closed result vocabulary `SUCCESS` and `ESCALATED` outward and `PASS`, `IN_PROGRESS`, `ESCALATED` in the state table; redaction before publishing (NFR-4);
fail-closed gates (NFR-18); the write-path guard (ADR-8).

**Scale of the change.** 0.1.0 has 8 commands, 7 agents, 14 skills and 2 guides, 3 scripts (2,633 lines) and about 10,900 lines of tests (9,484 counted in `tests/*.py`, 10,853 across `tests/`) [verified]. 0.2.0 has 8 commands, 10 agents, 31 skills and 2 guides, 36 script modules, 77 test modules (exact pin, re-pinned at release), 5 contract files (`platform-contract.yml`, the vendored result-record core
schema and the three files of Epic 8), `THIRD_PARTY_NOTICES.md`, 1 policy data file and 1 generated policy (the original plan before the delta bundle had 20 skills, 26 modules, 30 test modules and 2 contract files). Complexity: high (integration surface: GitHub, Kubernetes, GitOps, flags, hosting layer), but every surface is reached through a stdlib adapter that unit tests replace with a fake.

**Starter.** The 0.1.0 plugin is the starter: its atomic ledger reference, redaction suite, `agent_cli.py`, judge engines and operational skills are kept (FR-35); the rust plugin (`rs/`) is the format and sibling-contract model for the state comment, the escalation block, the review triage and the FR/NFR gate.

> Assumption: the PRD names `unittest` as its harness (AM-2 aligned the earlier "pytest" wording): the repository gate runs `unittest discover`, and adding another test runner would add a dependency for no benefit.

## Plugin Layout

```text
plugins/devops-sdlc/
  .claude-plugin/plugin.json            version 0.3.0
  README.md
  commands/                             9 files (below, with do-sdlc-review-gate, AM-70)
  agents/                               16 files (Agent Roster: 10 stage agents + 6 synced gate-*-reviewer agents, AM-69)
  skills/                               32 skill folders (31 + the synced review-gate) + AI-AGENT-GUIDE.md + SKILL-DECISION-GUIDE.md (35 folders while the four retiring skills exist, AM-43 of the delta)
  scripts/                              36 python3 modules (Script Contracts; ten of them from Epic 8)
  contract/platform-contract.yml        contract_version 1 (Platform Contract)
  contract/result-record.core.schema.json  vendored copy of the marketplace-root schemas/sdlc-result-record.schema.json (ADR-29)
  contract/component-catalog.yml        Epic 8: infrastructure component catalog (delta ADR-47)
  contract/best-practices.yml           Epic 8: best-practice rules (delta ADR-58)
  contract/mcp-servers.yml              Epic 8: pinned MCP servers (delta ADR-59)
  THIRD_PARTY_NOTICES.md                Epic 8: notices for adapted content (delta ADR-57)
  policy/hosting-allowlist.json         data: allowed Pulumi resource type prefixes
  policy/hosting-scope.rego             generated from the JSON, for conftest in consumer repositories
  docs/                                 sdlc-loop.md, profile-schema.md, platform-contract.md, gitops-write-path.md,
                                        result-record.md, scale-selection.md, execution-policy.md, atomic-ledger-reference.md,
                                        automation-inventory.md, migration-from-0.1.md, rescope-notification-service-26.md,
                                        rescope-bootstrap-infrastructure-307.md, testing/{test-strategy,test-plan,test-cases}.md
  tests/                                test_*.py, scenarios.json, ledger_reference/, fixtures/
```

### Commands (8, prefix `do-sdlc` kept, ADR-1)

| Command             | Stage                 | Reads and writes                                        | Exit string (byte-identical in the command, in `do-sdlc.md` and in `docs/sdlc-loop.md`) |
| ------------------- | --------------------- | ------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| `do-sdlc-setup`     | 0 (never in the loop) | writes profile, governance block, `settings.local.json` | `profile valid and governance block present`                                            |
| `do-sdlc-issue`     | 1                     | issue, `--rescope` comment                              | `issue exists with at least three testable acceptance criteria and the managed label`   |
| (team lead step)    | 1b branch             | git                                                     | `branch checked out from the default branch`                                            |
| `do-sdlc-plan`      | 2                     | bundle, scale decision                                  | `planning bundle complete for the chosen scale and readiness check passed`              |
| `do-sdlc-implement` | 3                     | bmalph, Ralph, commits                                  | `all stories implemented and the Ralph exit signal is true`                             |
| `do-sdlc-review`    | 4                     | ledgers `CQ`, `SEC`, `RS`, `FRN`, gate status           | `review verdict PASS and the FR/NFR gate status is success on head`                     |
| `do-sdlc-qa`        | 5                     | evidence table, verdict                                 | `QA verdict PASS with every gate passed`                                                |
| `do-sdlc-finish-pr` | 6                     | PR, flag and chart PRs, result record                   | `PR ready: CI green on head, comments resolved, FR/NFR status success`                  |
| `do-sdlc`           | team lead             | all of the above, state comment, result record          | `result record posted with status SUCCESS or ESCALATED`                                 |

Frontmatter: `description` (one sentence) and `argument-hint`; `allowed-tools` is `["Bash", "Read", "Glob", "Grep", "Task"]` for the team lead, `["Bash", "Read", "Glob", "Grep", "Task"]` for `do-sdlc-review` and `do-sdlc-qa` (no `Write`, no `Edit`), and `["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]` for setup, issue, plan, implement and finish-pr. Every command,
setup included, first runs the single hash-verified reader block of `skills/AI-AGENT-GUIDE.md`, and every command except setup then runs `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/validate_profile.py"` (setup has no profile yet and writes it; ADR-36); a command never calls a bare `python3`.

## Agent Roster and Model Routing

| Agent                     | Model  | Tools                               | Responsibility                                                                                                  | Replaces (0.1.0)                    |
| ------------------------- | ------ | ----------------------------------- | --------------------------------------------------------------------------------------------------------------- | ----------------------------------- |
| `platform-planner`        | sonnet | Read, Glob, Grep, Write, Edit, Bash | BMAD bundle per scale, rollout, flag, migration and N/N-1 plans                                                 | new                                 |
| `platform-implementer`    | sonnet | Read, Glob, Grep, Write, Edit, Bash | implements approved stories through `make.*`, never commits                                                     | `infrastructure-implementer` (opus) |
| `k8s-qa-tester`           | opus   | Read, Glob, Grep, Bash              | black-box QA gates, no `Write` or `Edit`                                                                        | `qa-infrastructure-tester`          |
| `ci-fixer`                | sonnet | Read, Glob, Grep, Write, Edit, Bash | fixes failing CI on the head                                                                                    | kept                                |
| `pr-comment-resolver`     | sonnet | Read, Glob, Grep, Write, Edit, Bash | validates and resolves AI review threads                                                                        | kept                                |
| `fr-nfr-reviewer`         | opus   | Read, Glob, Grep                    | FR/NFR traceability, ids `FRN-n`                                                                                | kept, adapted                       |
| `security-reviewer`       | opus   | Read, Glob, Grep, Bash              | RBAC, NetworkPolicy, Pod Security, admission policies, signatures, secrets, ingress, hosting scope, ids `SEC-n` | kept, adapted                       |
| `k8s-quality-reviewer`    | opus   | Read, Glob, Grep, Bash              | chart, probe, PDB, drain, naming and contract rows, ids `CQ-n`                                                  | new                                 |
| `rollout-safety-reviewer` | opus   | Read, Glob, Grep, Bash              | expand, migrate, contract, N/N-1, flags, rollout plan, ids `RS-n`                                               | `state-migration-reviewer`          |
| `sdlc-orchestrator`       | opus   | Read, Glob, Grep, Bash, Task        | stage machine, state and result records, dispatch; no `Write` or `Edit`                                         | new                                 |

Rules: frontmatter `name`, H1 and file name agree in kebab-case; the description is one sentence that begins `Use when` and names the agent's role inside that sentence (the trigger-clause rule of `check_descriptions.py` in `tools/plugin-quality`; FR-22 and the Story 6.2 test use the same rule); each agent has `## Iteration discipline` stating 5; reviewers return findings with a
stable id and a blocking flag; the three removed names are absent from every file of the plugin; `Bash` in reviewer agents is limited by their text to `make.*` targets and `devops_k8s.py tool` read verbs.

> Assumption: the sibling plugin's `Task` tool dispatches this plugin's agents; the team lead calls it with `subagent_type: devops-sdlc:<agent>`.

**Review gate roster (ADR-61, AM-69).** The ten agents above stay the stage roster; with the six gate agents below the plugin uses sonnet and opus only. Six more agents ship from `shared/review-gate/agents/` through `tools/review-gate/sync.py` and are never edited in this plugin; they belong to the shared review gate of `docs/superpowers/specs/2026-12-20-review-gate-design.md`, so the plugin holds 16 agents:

| Gate agent                   | Model | Tools                  | Role id        |
| ---------------------------- | ----- | ---------------------- | -------------- |
| `gate-fr-nfr-reviewer`       | opus  | Read, Glob, Grep, Bash | `fr-nfr`       |
| `gate-code-reviewer`         | opus  | Read, Glob, Grep, Bash | `code`         |
| `gate-security-reviewer`     | opus  | Read, Glob, Grep, Bash | `security`     |
| `gate-performance-reviewer`  | opus  | Read, Glob, Grep, Bash | `performance`  |
| `gate-architecture-reviewer` | opus  | Read, Glob, Grep, Bash | `architecture` |
| `gate-qa-ops-reviewer`       | opus  | Read, Glob, Grep, Bash | `qa-ops`       |

All six gate reviewers run on opus (the shared design routing; no agent uses fable) and any other gate model needs a recorded `model_override_reason`. The profile is untouched: `models.review` and `models.judge` keep `^claude-opus-` and `fr_nfr_gate.py --model` is unchanged, because the gate reviewers take their model from the agent file. The gate agents hold no `Write` or `Edit`. The gate record is written by `do-sdlc-finish-pr` and `do-sdlc-review-gate` (both hold `Write` for `$(git rev-parse --git-dir)/review-gate/<head-sha>.json` in their text); `sdlc-orchestrator` keeps no `Write` or `Edit`, delegates the gate loop to those stage files and, writes no record itself.

## Stage Flow and State Record

### Stage machine (FR-2, FR-4)

```mermaid
flowchart LR
  S0["0 setup-check"] --> S1["1 issue"] --> B["1b branch"] --> S2["2 plan + scale"] --> G1A["Gate 1: label gate-1-approved by a maintainer"] --> S3["3 implement"] --> S4["4 review + FR/NFR gate"] --> S5["5 qa"] --> S6["6 finish-pr"] --> R["result record"]
  S5 -- "FAIL: fix story" --> S3
  S4 -- "findings: one remediation task" --> S3
  S6 -- "counter C: gate findings" --> S3
  S0 -- "invalid profile" --> E["ESCALATED record"]
  G1A -- "no approval" --> E
  S1 & S2 & S3 & S4 & S5 & S6 -- "guard exhausted or blocker" --> E
```

The team lead reads and follows each stage file (a slash command cannot call another). Counters: `MAX_ITERATIONS=5` per stage; finish-pr has A `ci_fix` 5, B `comment_resolution` 5, C `fr_nfr_gate` 3, W `wait` 6 (one poll every profile `wait.interval_seconds`, default 600, so a 60-minute budget; it waits only for pending CI and required statuses and, for post-merge
verification, the App merge, never for the merge of the service PR), R `request` 3, P `post_merge_verify` 3; a loop-back consumes the budget of the stage it re-enters; counters and the Ralph circuit breaker are never reset in a run. The QA fix story is written by `qa_gates.py report --append <epics.md>` (a script run through `Bash`, because `do-sdlc-qa` and `do-sdlc` have no
`Write` or `Edit`); the team lead only commits the changed file as `docs(#N): add QA fix story <n>` (AM-20).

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
GATE1: approved by <login>
SCALE: enterprise | S1=2 S2=true S3=additive S4=false S5=false S6=true S7=640 | S6 library chart changed
```

Rules: the comment is authored by the posting identity (`gh api user --jq .login`), found by marker and author, edited with an `updated_at` concurrency check (a mismatch exits 3, the caller re-reads and retries once, then records a degrade note); every body passes `redact` first; the table result vocabulary is `PASS`, `IN_PROGRESS`, `ESCALATED`; the ledger's
`PASSED/FAILED/SKIPPED/BLOCKED` are internal and map `PASSED` to `PASS`, `BLOCKED` and `FAILED` at exhaustion to `ESCALATED`, `SKIPPED` to `PASS` with a degrade note (A4). Resume validity: a stage record is valid when its `head_sha` is an ancestor of HEAD (`git merge-base --is-ancestor`); review and QA require equality with HEAD; finish-pr is re-derived live from PR, CI and
status. A cache copy `target/do-sdlc/state/<N>-<slug>.json` serves when `gh` is unreachable.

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
  "stages": [
    { "stage": "plan", "result": "PASS", "iterations": 1 },
    { "stage": "qa", "result": "ESCALATED", "iterations": 5 }
  ],
  "gates": [
    { "name": "helm-lint", "outcome": "passed", "reason": "" },
    {
      "name": "rollout-dry-run",
      "outcome": "failed",
      "reason": "bad-traffic case did not abort"
    },
    {
      "name": "fr-nfr-gate",
      "outcome": "not run",
      "reason": "upstream gate failed"
    }
  ],
  "evidence": ["target/do-sdlc/logs/qa-20261201T110315Z.log"],
  "degrade_notes": [],
  "escalation": {
    "stage": "qa",
    "exit_condition": "QA verdict PASS with every gate passed",
    "blocking_finding": "rollout-dry-run failed",
    "recommended_action": "fix the AnalysisTemplate abort condition",
    "owner": "maintainer"
  },
  "extensions": {
    "devops-sdlc": {
      "scale": "enterprise",
      "scale_reason": "S6 library chart changed; S3 additive",
      "services_touched": 2,
      "flags": ["billing.new-invoice-view"],
      "rollouts": ["billing"]
    }
  }
}
```

The record is split in a worker-neutral core and one namespaced extension (ADR-29). Core keys, read identically by every worker plugin and the team lead: `schema_version`, `status`, `worker` (open string `^[a-z][a-z0-9-]*$`), `plugin_version`, `issue`, `pr`, `branch`, `head_sha`, `stages`, `gates`, `evidence`, `degrade_notes`, `escalation` (only when `ESCALATED`) and
`extensions`. `extensions.<worker>` is an object owned by that worker; this plugin owns `extensions.devops-sdlc` (`scale`, `scale_reason`, `services_touched`, `flags`, `rollouts`; `services_touched` is the integer S1 of the scale decision). The canonical core schema is `schemas/sdlc-result-record.schema.json` at the marketplace root; the plugin vendors the byte-identical copy
`contract/result-record.core.schema.json` and `test_result_record.py` fails on
any difference. If the shared result format of the marketplace prep step exists elsewhere, that artifact wins and Story 1.9 reconciles the core to it. A hand-off that the worker does not complete, such as a release PR waiting for the org GitHub App merge, is not a failure: the run ends `SUCCESS` with a `degrade_notes` line `handoff: ...` (ADR-34, D16).

`result_record.py validate` exits 1 on: a missing core key, a key outside the core and `extensions`, a key outside `scale`, `scale_reason`, `services_touched`, `flags`, `rollouts` inside `extensions.devops-sdlc` (another worker's namespace is only checked to be an object whose strings pass the redactor), `status` outside `SUCCESS`/`ESCALATED`, `ESCALATED` without `escalation`, `SUCCESS` with
`escalation`, a `failed` gate or any `not run` required gate in a `SUCCESS` record (the only exceptions are the R3 bootstrap waiver of ADR-31 and gate RS with reason `not applicable`, valid only when `extensions.devops-sdlc.services_touched` is 0 and equals the S1 that `validate [--profile P] --base B --head H <record>` recomputes with `scale_select.py` from `git diff --name-only B...H` (or from
`--changes FILE`, the planned change list), a record claiming 0 over a diff that touches a service directory, or an RS `not applicable` without `--profile` or without a diff or change list, being rejected (the profile and the diff or change list are read and required only for a record with RS `not applicable`; every other record, an `ESCALATED` record on the setup-failure path
included, validates without them); the two may coexist (a waived repository and a change touching no service give a valid `SUCCESS`), and any other `not run` gate
exits 1; the waiver is gate R3, reason `not applicable: bootstrap, stack not yet available`, with the `bootstrap-mode:` line in `degrade_notes`, a valid
unexpired `bootstrap` profile entry named in the record, and `stack.status` not `available`), a `SUCCESS`
record whose `fr-nfr-gate` gate is not `passed`, an `outcome` outside `passed|failed|not run`, a secret-shaped string (redactor), an `extensions.devops-sdlc.scale` outside the three names. The required gates of a `SUCCESS` are listed in the profile `quality.required_gates` (default: every gate of the QA catalog plus `fr-nfr-gate`). The human report (eight fields: `task`,
`branch`, `result`, `stages`, `artifacts`, `degrade_notes`, `targets_not_run`, `escalation`) prints last and its `result:` equals `status`.

## Delivery-Scale Selection (FR-6, ADR-7)

`scripts/scale_select.py --changes <changes.json> --profile .claude/devops-sdlc.yml [--label scale:<name>]` prints one JSON object. Input `changes.json`: `{"files": [{"path": "...", "lines": 12}], "contract_change": "none|additive|breaking"}` (the planner writes it from the plan's change list). Classification uses profile globs, never model judgement:

| Signal                  | Computation                                                                                                                                                                   | Profile keys            |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------- |
| S1 services touched     | count of distinct service directories: the path segment directly under the first matching `scale.service_roots` prefix over the files (`charts/a/x` and `charts/b/y` are two) | `scale.service_roots`   |
| S2 DB migration         | any file matches `scale.migration_globs`                                                                                                                                      | `scale.migration_globs` |
| S3 contract change      | the input field                                                                                                                                                               | none                    |
| S4 hosting layer or IAM | any file matches `scale.hosting_globs` (Pulumi programs, Contabo and Cloudflare definitions, IAM policy paths)                                                                | `scale.hosting_globs`   |
| S5 protected path       | any file matches `scale.protected_globs` or an entry of `protected-config.toml`                                                                                               | `scale.protected_globs` |
| S6 blast radius         | any file matches `scale.shared_globs` (library chart, platform component, contract file)                                                                                      | `scale.shared_globs`    |
| S7 diff size            | sum of `lines`                                                                                                                                                                | none                    |

Rule, in this order: `enterprise` when S4, S5 or S6 holds, or S1 >= `scale.enterprise_min_services` (3), or S3 is `breaking`; else `quick-flow` when S1 <= 1, none of S2 to S6 holds and S7 <= `scale.quick_max_lines` (200); else `bmad-method`. A label `scale:<name>` can raise the result (order quick-flow < bmad-method < enterprise), never lower it; a lowering label is ignored and
named in `degrade_notes`. Tighten-only: `validate_profile.py` rejects `scale.quick_max_lines` above 200 and `scale.enterprise_min_services` above 3.

Output: `{"signals": {...}, "scale": "...", "reason": "...", "label": null|"...", "label_ignored": false}`. `reason` names the first rule branch that decided. The same object is written to the bundle (`scale-decision.json`), the state comment `SCALE:` line and the result record (`scale`, `scale_reason` and `services_touched`, the integer S1).

Required bundle per scale (`scale_select.py bundle-check --scale S --dir D` exits 1 listing missing items):

| Scale         | Required files                                                                                                                                           | Required headings in `prd.md`                                                                  |
| ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| `quick-flow`  | `prd.md` (tech-spec depth), `epics.md`, `scale-decision.json`, `rollout-plan.md`, `flag-plan.md`, `contract-table.md` (+ `migration-plan.md` when S2)    | `Executive Summary`, `Functional Requirements`, `Non-Functional Requirements`, `Product Scope` |
| `bmad-method` | quick-flow files + `research.md`, `product-brief.md`                                                                                                     | same                                                                                           |
| `enterprise`  | bmad-method files + `architecture.md`, `implementation-readiness.md` with a `Verdict:` line, and a `rollout-safety-reviewer` pass recorded in the ledger | same                                                                                           |

Quick Flow skips research and brief but never review, QA, the FR/NFR gate or the human Gate 1 approval (label `gate-1-approved`, valid only when its `labeled` actor differs from the posting identity and has `admin` or `maintain` permission, read with `gh api` GET calls of the issue events and `collaborators/{actor}/permission`, and withdrawn by an `unlabeled` event; a failed
GET leaves GATE1 pending, fail closed). Rollout,
flag and contract files are required at every scale because every change ships by canary and behind a default-off flag.

## Kubernetes Target Architecture

The plugin authors, verifies and reviews the pull requests that build, change, upgrade and document this platform; CI, Argo CD, the org GitHub App or a human applies them, and the agent never applies anything live (AM-42 of the delta bundle replaces "it does not install it"). The charts, the umbrella chart, the Pulumi hosting project and the local stack are built by this plugin
acting as the worker during the platform phases P1 to P4 of the org platform plan (org architecture ADR-41 to ADR-46).

```mermaid
flowchart TB
 subgraph GH["GitHub"]
 SRC["Service repositories: code, deploy/chart (templates, values, sealed secrets), deploy/flags, deploy/routes"]
 GHA["service-publish.yml: build, test, push by digest, cosign sign, SBOM, provenance, publish the OCI chart"]
 GHCR["GHCR: images and signed OCI charts"]
 BOOT["bootstrap-infrastructure: Pulumi project, umbrella chart, ApplicationSet, release-pr.yml, promote.yml"]
 APP["org GitHub App: writes deploy/chart/release.yaml through the release PR, moves deploy/prod"]
 end
 subgraph HOST["Hosting layer, Pulumi (Python) only"]
 CON["Contabo: 3 Cloud VPS 8 main nodes and 1 rehearsal node"]
 CF["Cloudflare Free: DNS, Tunnel, Access, R2"]
 SMTP["Free-tier SMTP relay: outbound mail (org ADR-50)"]
 end
 subgraph CLUSTER["k3s main cluster: namespaces per service, test with the -test suffix"]
 EDGE["Edge gateway behind cloudflared"]
 CM["cert-manager, Cloudflare DNS-01"]
 SS["Sealed Secrets, bring-your-own key"]
 POL["sigstore policy-controller, ValidatingAdmissionPolicy"]
 ACD["Argo CD core mode, ApplicationSet"]
 ARO["Argo Rollouts, AnalysisTemplates"]
 FLG["GO Feature Flag relay proxy, OpenFeature in apps"]
 OBS["VictoriaMetrics, vmalert, VictoriaLogs, Vector, alert-bridge, Perses"]
 DAT["CloudNativePG pg on PostgreSQL 19, Kafka StatefulSet, Valkey"]
 APPS["Service workloads: Rollout, HPA, PDB, ServiceMonitor, NetworkPolicy"]
 end
 subgraph LOCAL["Local: k3d with local registry"]
 TILT["Tilt: same OCI charts, values-local.yaml"]
 SLIM["Slim platform profile: edge, policy-controller, Rollouts, VictoriaMetrics, flag relay"]
 end
 SRC --> GHA --> GHCR
 GHA -- "dispatch of the release trigger App" --> BOOT
 BOOT -- "release PR opened with the org App token" --> APP
 APP -- "release.yaml on main (test), deploy/prod (prod)" --> ACD
 WRK["Worker agent"] -- "code, chart content, flag PRs, never release.yaml" --> SRC
 ACD -- "sync" --> APPS
 GHCR -- "pull by digest" --> APPS
 POL -- "verify signature" --> APPS
 ARO -- "canary, analysis, automatic abort" --> APPS
 APPS -- "metrics, logs" --> OBS
 OBS -- "AnalysisRun queries, guardrail rules" --> ARO
 APPS -- "flag evaluation, default off" --> FLG
 APPS --> DAT
 CON --- CLUSTER
 CF --> EDGE --> APPS
 SRC -. "make stack-up" .-> TILT
 GHCR -. "same charts" .-> TILT
 TILT --> SLIM
```

- **Hosting**: Decision: One k3s cluster on three Contabo Cloud VPS 8 nodes (embedded etcd, all run workloads) plus one rehearsal node in a second region; test and prod are per-service namespaces of the main cluster (`<service>-test` and `<service>`); Cloudflare Free (DNS, Tunnel as the only ingress, Access, R2); a hard cap of $125 a month including VAT at 20 percent; the
  hosting layer is one Pulumi (Python) project; Where decided: ADR-18, ADR-43, org ADR-41 to ADR-43
- **Greenfield**: Decision: The AWS test and prod accounts were emptied on 2026-12-11: no data to migrate, no AWS fallback, cutover or decommission work for this plugin; Where decided: ADR-44
- **Promotion**: Decision: The whole deploy configuration travels inside the signed OCI chart; git carries only `deploy/chart/release.yaml`, written only by the org GitHub App through the release PR; test follows `main`, prod follows the protected `deploy/prod` ref after canary analysis and soak in test; the agent opens code, chart-content, flag and platform PRs and never
  writes `release.yaml` or `deploy/prod`; Where decided: ADR-14, ADR-34, org FR-44 to FR-47
- **Traffic**: Decision: Argo Rollouts canary: replica-ratio steps for services behind the gateway, the Gateway API plugin only for edge-routed sites; fallback is the basic canary; Where decided: ADR-9
- **Charts**: Decision: one library chart `vilna-service`, thin per-service charts, OCI on GHCR, cosign-signed, only `values-<env>.yaml` differs; Where decided: ADR-17
- **Secrets**: Decision: Sealed Secrets with a bring-your-own key, sealed output only in git; agents never see raw secrets; Where decided: ADR-10
- **Policy**: Decision: sigstore policy-controller (`ClusterImagePolicy`, warn in P1, enforce from P2) and Kubernetes ValidatingAdmissionPolicy (CEL); Where decided: ADR-11
- **Flags**: Decision: GO Feature Flag relay proxy, OpenFeature SDKs, definitions in `deploy/flags/<env>.yaml` changed only by pull request, code default off, experiment block and kill shape; Where decided: ADR-12, ADR-39, org FR-45, FR-52, FR-53
- **Observability**: Decision: VictoriaMetrics, vmalert, Alertmanager, VictoriaLogs, Vector, alert-bridge, Perses dashboards as code, short retention; Where decided: ADR-20
- **Data and messaging**: Decision: CloudNativePG cluster `pg` on PostgreSQL 19 with a PgBouncer pooler and pgBackRest backups to R2; Kafka as a plain StatefulSet without an operator (RF 3 in prod); Valkey; SMTP DSN for mail; Where decided: ADR-19
- **Local**: Decision: k3d and Tilt, the same charts, slim platform, same edge and policy set; Where decided: ADR-16
- **Owner principles**: Decision: GitHub CI first, shadow e2e on canary pods, A/B testing, QA hooks, fast static sites; Where decided: ADR-45, FR-40

Release flow:

```mermaid
sequenceDiagram
 participant Dev as Agent (worker)
 participant SR as Service repo PR
 participant CI as service-publish.yml
 participant RP as release PR (bootstrap)
 participant App as org GitHub App
 participant Argo as Argo CD and Rollouts
 participant FP as flag PR
 Dev->>SR: open PR (never merges)
 SR->>SR: required checks: service-ci.yml, flags-lint, FR/NFR gate, static gates
 CI->>CI: build, sign, push digest, publish chart
 CI->>RP: dispatch; release-pr.yml opens the release PR with the App token
 App->>RP: merge after required checks
 Argo->>Argo: test namespace: sync, canary steps, AnalysisRun, shadow canary
 Argo-->>Argo: breach: automatic abort to stable
 App->>App: promote.yml moves deploy/prod after soak and green e2e
 Dev->>FP: flag PR with scheduled rollout steps (default off)
 FP-->>Dev: guardrail breach: alert-bridge dispatches flag-kill.yml, App merges the kill PR
```

Zero-downtime baseline every workload carries (checked by `contract_check.py lint-manifests` and the QA gates): at least 2 replicas, PodDisruptionBudget, readiness and startup probes, `preStop` sleep with `terminationGracePeriodSeconds` longer than the drain and the edge drain delay, spread by hostname (`ScheduleAnyway`; the nodes are one site), Rollout canary with
`maxUnavailable: 0`, HPA, ServiceMonitor, NetworkPolicy. Database changes are expand (an Argo CD PreSync hook Job, expand only), migrate (idempotent, resumable) and contract (a later release, release number recorded). API and event contracts are N/N-1 compatible during canary. Every new behaviour is behind a flag whose code default is off. Feature exposure follows the ladder QA
cohort, 1%, 5%, 25%, 50% A/B, 100% as one pull request per flag that commits scheduled rollout steps or a progressive ramp; guardrails are vmalert rules on the exposed cohort, and a breach makes alert-bridge dispatch `flag-kill.yml`, which puts the flag into the kill shape within 2 minutes (org FR-53, FR-98); the plugin checks the files and the rules offline (ADR-33).
Infrastructure staging rule (FR-28): cluster-wide add-ons are pinned in one file, `platform/versions.yaml`, one add-on per pull request; a bump reaches the rehearsal cluster on merge and the main cluster two weeks later when `deploy/prod` of the platform repository moves; a `vilna-service` library chart change is adopted by one consumer service first; a Pulumi change is a
reviewed preview that the CI pipeline applies on merge, never an agent apply, and a second run of the pipeline must report no change; `lint-deploy-diff` refuses an agent PR that bumps more than one add-on pin.

Service hazards the plan and review lenses cover: notification-service has exactly one Kafka partition by design and long-lived SSE streams (connection-drain budget, heartbeat below the 100-second Cloudflare read timeout, replica notes); PHP workers under supervisord with `--time-limit=3600` need a drain design; the PHP services move from Doctrine ODM to Doctrine ORM on
PostgreSQL behind a PgBouncer pooler in transaction mode (PostgreSQL mode of `zero-downtime-database`); the Rust drain exists but `preStop`, PDB and termination grace do not yet.

## Platform Contract

Machine-readable file `contract/platform-contract.yml` (`contract_version: 1`), human form `docs/platform-contract.md`. The team lead reads the version first; any value change bumps `contract_version`. The labels, recording rules, AnalysisTemplates, ladder and health paths are the contract that the org platform plan reuses unchanged; the namespaces, hosts, release files and
flag files follow the org plan.

- **`stack.commands`**: `make stack-up`, `make stack-test`, `make stack-logs SERVICE=<name>`, `make stack-down`; each wraps Tilt and k3d, works in host and container modes, prints a last line `{"command": "<name>", "status": "ok|failed", "services": ["..."]}`; exit 0 success, 1 failure, 2 environment missing (no container engine or tool), 3 timeout; `stack-test` runs `tilt ci`
  then the E2E suite in a cluster it creates and deletes itself (`vilna.io/qa-run=<run>` on every container, network and volume); `stack-down` is idempotent; `stack.status: planned` until the local whole-product stack of org epic E10 (P2) is delivered, then `available` with a `contract_version` bump (the switch that forbids bootstrap mode, ADR-31)
- **`stack.extra_commands` (QA support, profile-mapped)**: `make k3d-up`, `make deploy-local`, `make rollout-dryrun`, `make k3d-down`, same last-line JSON; `rollout-dryrun` adds `"cases": {"good": "Successful", "bad": "Failed", "nodata": "Inconclusive"}`
- **`environments`**: `local`, `test`, `prod`; test and prod are namespaces of one main cluster
- **`urls`**: local `<service>.localhost`; test and prod `app.<domain>` and `api.<domain>` with `<domain>` a profile value per environment (the test zone and the prod zone differ)
- **`namespaces`**: applications: prod `<service>`, test `<service>-test`; ephemeral QA `qa-<run>` (local k3d only); platform `argocd`, `argo-rollouts`, `cosign-system`, `cert-manager`, `sealed-secrets`, `replicator`, `system-upgrade`, `observability`, `edge`, `cloudflared`, with `databases`, `kafka`, `valkey` and `flags` also taking the `-test` suffix for test
- **`labels`**: on every workload and Service: `app.kubernetes.io/name` (= service name), `vilna.io/env` (`local`, `test`, `prod`), `vilna.io/team`, `vilna.io/flag-set` (the service name when the service owns flags, else `none`); on every service namespace `vilna.io/tier=service`
- **`metrics`**: `http_server_requests_total{service,env,status}` counter; `http_server_request_duration_seconds` histogram `{service,env}`; restarts from `kube_pod_container_status_restarts_total` joined to `service`; no user or request identifiers as labels
- **`recording_rules`**: `service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m`, `service:container_restarts:increase15m` (the restarts of the service's containers over 15 minutes, from `kube_pod_container_status_restarts_total` joined to `service`); the team lead reads these three names
- **`logs`**: JSON on stdout with `service`, `env`, `trace_id`, `request_id`, `level` (`debug`, `info`, `warn`, `error`), `message` (W3C trace context propagated, the trace id written to the log line)
- **`rollout`**: name equals the service name; `strategy: canary`; `maxUnavailable: 0`; Argo CD Application name `<service>-<env>`
- **`analysis_templates`**: kind `AnalysisTemplate`, names `error-rate`, `latency-p95`, `restarts`, each reading exactly one recording rule (`service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m`, `service:container_restarts:increase15m`); each has a minimum-traffic condition; no data is `Inconclusive`, never success
- **`workload_names`**: HPA, PDB, ServiceMonitor and NetworkPolicy are named like the service
- **`images`**: test and prod: `ghcr.io/<org>/<service>@sha256:<64 hex>`; local: the same form or an image matching the profile `images.local_registry_pattern` (default `k3d-registry.localhost:*/*`, tags allowed); chart `oci://ghcr.io/<org>/charts/<name>`; library chart `vilna-service`; the chart reference and chart digest are identical in all environments, image digests are
  not compared across environments (ADR-30)
- **`release`**: `deploy/chart/release.yaml` is the only file git carries for a release; it is written only by the org GitHub App through the release PR; test follows `main`, prod follows the protected `deploy/prod` ref; the Argo CD Application copies `source-sha` and the artifact digest into the annotations `vilna.io/source-sha` and `vilna.io/artifact-digest`
- **`secrets`**: test and prod: `SealedSecret` only, no `Secret` with data; local: a `Secret` with data is allowed only when labelled `vilna.io/dev-secret: "true"` and generated at stack-up (ADR-30)
- **`flags`**: key `<service>.<feature>`, regex `^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$`; definitions in `deploy/flags/test.yaml` and `deploy/flags/prod.yaml`, changed only by pull request; the code default of every flag is off (the flag-service default variation is off, an experiment flag's default variation is its control, until the completed 100 percent step, where the treatment may become the
  default variation); evaluation through OpenFeature and the GO Feature Flag relay proxy fails closed to the code default
- **`ladder`**: `qa-cohort`, `1`, `5`, `25`, `50-ab`, `100` in this order
- **`health`**: liveness `/ping`, readiness `/api/health`, startup probe `/ping`

`contract_check.py validate <file>` exits 1 on an unknown or missing key, a flag regex violation in the examples, a Rollout name rule that is not `equals-service`, a metric outside the standard set, a recording rule outside the three names, an AnalysisTemplate query that does not read its pinned recording rule, or a ladder out of order.
`lint-manifests <dir> --env local|test|prod` reads rendered manifests (YAML, multi-document) and fails with a message naming the rule for each of: label missing, Rollout name differs from its service, strategy not canary, `maxUnavailable` not 0, replicas below 2, no PDB, no readiness or startup probe, no `preStop`, grace not longer than the drain, no topology spread, no HPA, no
ServiceMonitor, no NetworkPolicy, missing analysis template name, analysis without a minimum-traffic condition, an image without a digest or outside `ghcr.io` (`--env test` and `--env prod`; `--env local` accepts an image matching `images.local_registry_pattern` or a digest-pinned GHCR image and fails any other host), a `Secret` with data (`--env test` and `--env prod`;
`--env local` accepts one only when labelled `vilna.io/dev-secret: "true"`), a resource of a `kyverno.io` or `policies.kyverno.io` kind (the platform uses sigstore policy-controller and ValidatingAdmissionPolicy), a rendered `release.yaml` inside a chart (the file is App-owned and outside the chart), and, across `--compare local test prod` render sets, a chart reference or
chart digest that differs (NFR-11; image digests are not compared). Without `--env` the command exits 2. `lint-makefile <Makefile>` checks that the four stack targets exist (FR-25); with `--credentials` it also runs the credential-reference rules of Safety Model item 8 over the Makefile, its `include` files and the scripts its recipes name.
`lint-deploy-diff <diff> --opener agent|app --body FILE` checks a PR diff against the ownership rule of ADR-34: an `agent` diff that touches `deploy/chart/release.yaml` or a `deploy/prod` ref file
fails (`release file is App-owned`), an `app` diff that is neither a release shape (only `deploy/chart/release.yaml`) nor a kill shape (only `deploy/flags/<env>.yaml`, validated by `flag_files.py kill-shape`) fails (`app shape`), and an `agent` diff that bumps more than one add-on pin in `platform/versions.yaml` fails (`staging order`).

## QA Gate Catalog (FR-19, FR-20, NFR-18)

`qa_gates.py` runs the gates in this order through profile `make.*` targets (via `devops_k8s.py exec`, argument vector). Verification is GitHub CI first (ADR-45): the gates below are the same targets that the repository's GitHub Actions workflows run, and a gate that CI already ran on the head SHA is read from CI, not repeated. A gate result is `passed`, `failed` or
`not run (<reason>)`; the closed reason set is `capability absent`, `tool missing`, `no container engine`, `not applicable`, `upstream gate failed`, `timeout`, `unsupported input`, `no hosting layer`, `preview artifact missing`; `no hosting layer` is used only for the G7 Pulumi sub-row, which never makes a required gate `not run`; `not applicable` is accepted in a `SUCCESS`
only as the R3 bootstrap waiver and as gate RS when no service directory is touched (S1 = 0). A `failed` or `not run` gate can never
contribute to `SUCCESS`; a required gate that is `not run` ends the run `ESCALATED`.

- **G1**: Gate: `helm lint --strict` and `helm template` over the render matrix (local, test, prod values); Profile key: `make.helm_lint`, `make.helm_template`; Pass criterion: exit 0, rendered manifests written under `target/do-sdlc/render/<env>/`; Budget: 15 min for G1 to G8
- **G2**: Gate: `kubeconform -strict -summary` with CRD schemas (Rollouts, Gateway API, ServiceMonitor, PrometheusRule, ClusterImagePolicy, CloudNativePG, SealedSecret); Profile key: `make.kubeconform`; Pass criterion: exit 0, zero invalid
- **G3**: Gate: `kube-linter`; Profile key: `make.kube_linter`; Pass criterion: exit 0
- **G4**: Gate: policy tests: `policy-tester` for `ClusterImagePolicy` on rendered manifests and `kubeconform` on ValidatingAdmissionPolicy files; the admission behaviour of the policies is proven in R1; a Kyverno resource in the diff is blocking; Profile key: `make.policy_test`; Pass criterion: exit 0
- **G5**: Gate: `trivy config`, `trivy image`, `trivy fs` (secrets); Profile key: `make.trivy_config`, `make.trivy_image`, `make.trivy_fs`; Pass criterion: zero HIGH or CRITICAL, zero secrets
- **G6**: Gate: `promtool check rules` and `promtool test rules` (recording rules, vmalert guardrail rules); Profile key: `make.promtool`; Pass criterion: exit 0
- **G7**: Gate: `conftest` on non-Kubernetes files (the Pulumi preview JSON that `hosting_scope.py fetch` downloaded into `target/do-sdlc/pulumi-preview/`, checked through the hosting scope policy, and the credential-free `make.pulumi_validate` target, which runs `ruff` or `python -m compileall` over the Pulumi program and its unit tests with `pulumi.runtime.set_mocks`, with no
  `pulumi` CLI and no backend; GitHub workflows including the second-run `--expect-no-changes` step of the hosting pipeline, `deploy/flags` files); Profile key: `make.conftest`; Pass criterion: exit 0. The artifact is produced before the merge gate by a platform-repository CI job that runs `pulumi preview --json` on the PR head (same-repository branches only, in the dedicated
  GitHub environment `infra-preview`, whose required reviewer is set through the org plan: a maintainer approves each PR-head run before the PR's code receives any hosting credential, and the agent identity can never approve it; preview only; until the run is approved, G7 records `not run (preview artifact missing)` and the run ends `ESCALATED` with the maintainer as owner) and
  uploads it under the name `hosting_scope.preview_artifact` for the head SHA; apply stays in the hosting pipeline after merge behind human approval in `infra-rehearsal` or `infra-main`. The Pulumi part of G7 (`fetch`, `hosting_scope.py check` on the fetched directory, `make.pulumi_validate`) runs only when the change touches
  `scale.hosting_globs`. Otherwise it
  is recorded as a G7 sub-row `G7-pulumi: not run (no hosting layer)`, which is not a required gate. The G7 result is the conftest result on the workflows and flag files plus the Pulumi sub-row when it applies.
  When the change touches the hosting globs, `preview artifact missing` or `make.pulumi_validate: null` makes G7 `not run (preview artifact missing)` or `not run (capability absent)`, a required gate `not run`, and the run is `ESCALATED`.
- **G8**: Gate: platform contract lint: `contract_check.py lint-manifests --env <env>` over each render set (local, test, prod, each with its own image and Secret rules, ADR-30), `--compare local test prod` for chart parity, `lint-makefile`, `flag_files.py check` over the flag files and, as a required check of every flag change,
  `flag_files.py ladder --base <base flag file> --head <head flag file> --flag K --rules F --pr-body FILE` for each flag whose definition differs between the PR base and head, with the rules file from the guardrail rules of the chart and FILE `target/do-sdlc/pr-body.md`, the PR body that the implement stage always writes (with the soak note when a flag moves past `qa-cohort`)
  and finish-pr posts unchanged (a missing or empty FILE with a
  step after `qa-cohort` exits 1 with the reason `missing soak note`, so G8 is `failed`); before marking the PR ready, finish-pr re-runs `flag_files.py ladder --base <PR base flag file> --head <draft-head flag file> --flag K --rules F --pr-body <file holding the body fetched by a GET of the pull request endpoint, the body field>` for each flag whose definition differs between
  the PR base and the draft head, the same set G8 checks, and a failure loops back like any QA failure (a failing ladder, step or guardrail check fails G8); Profile key:
  `make.contract_lint` (default: the plugin script); Pass criterion: exit 0
- **R1**: Gate: ephemeral k3d cluster `qa-<run>-a`: create, install the platform addon profile, deploy changed charts with `values-local.yaml`, wait ready; the admission policies are applied and a deliberately unsigned fixture pod is refused; R1 and R2 share this cluster, which is deleted at the RS boundary, whether RS runs or is skipped as `not applicable`, and before R3
  starts; Profile key: `make.k3d_up`, `make.deploy_local`; Pass
  criterion: ready within budget; Budget: 20 min
- **R2**: Gate: Rollout analysis dry-run against the local VictoriaMetrics: good traffic Successful, bad traffic Failed with abort and rollback, no data Inconclusive; Profile key: `make.rollout_dryrun`; Pass criterion: the last-line JSON `cases` equal the expected values exactly; Budget: 15 min
- **RS**: Gate: shadow e2e (owner principle, FR-40): in the R1 cluster, after R2 and before that cluster is deleted, `make shadow-e2e` deploys the changed chart as a canary pod set that takes no user traffic (shadow token, no write outside the test fixtures) and runs the e2e suite of the changed service against it; it is a required gate of its own, independent of R3, so a
  bootstrap waiver of R3 never waives it; when no service directory is touched (S1 = 0) it is `not run (not applicable)`, the one `not run` besides the R3 waiver that a `SUCCESS` accepts; when a service is touched and its repository has no `shadow-e2e` target the key is null and RS records `not run (capability absent)`, so the run ends `ESCALATED`; Profile key:
  `make.shadow_e2e`; Pass criterion: last-line JSON `status: ok`, exit 0; Budget: 15 min
- **R3**: Gate: `make stack-test` (frontend, backend services and gateway together); it creates and deletes its own cluster `qa-<run>-stack` and does not reuse the R1 cluster, so only one run cluster exists at a time; Profile key: `make.stack_test`; Pass criterion: last-line JSON `status: ok`, exit 0; Budget: 30 min
- **R4**: Gate: the final sweep (the R1 cluster is normally already deleted at the RS boundary) that deletes the R1 cluster if it is still there and, on every path, sweep every cluster, container, network and volume carrying `vilna.io/qa-run=<run>` (both `-a` and `-stack`), then list them; Profile key: `make.k3d_down`; Pass criterion: none left (NFR-19); Budget: 5 min

G1 to G8 run in order and a failing gate does not stop later static gates (all findings are reported together) but makes R1 to R3 and RS `not run (upstream gate failed)`. R4 always runs. A host without a container engine records R1 to R3 and RS `not run (no container engine)` and the run is `ESCALATED`. Bootstrap mode (ADR-31) is the one case where R3 is recorded
`not run (not applicable: bootstrap, stack not yet available)` and the run can still be `SUCCESS`; R1, R2, RS, R4 and G1 to G8 are never waived. A governed service repository cannot reach `SUCCESS` until it has a `shadow-e2e` make target; until then RS records `not run (capability absent)`, which is `ESCALATED`. For a PR that changes `deploy/chart/`, `deploy/flags/` or the
platform repository, `qa_gates.py static --scope deploy` runs G1 (`helm template` with the environment values), G2, G3, G4, G8,
`contract_check.py lint-deploy-diff` with the
opener derived from the PR author (the org App identity versus the agent identity) and `flag_files.py check` on the rendered output and the flag files, and posts them as the required commit status `devops-sdlc/static-gates`; R1 to R4 are not run for it. The QA ledger has one row per gate; the QA verdict is `PASS` only when every row is `passed`. Runtime budgets run on a 4 vCPU,
16 GB runner with the slim observability profile (no HA, 2-hour retention). > Assumption (verify in the local whole-product epic, org E10): the whole product (frontend, the PHP, Rust and gateway services, Kafka, PostgreSQL, Valkey, edge, policy-controller, Rollouts, GO Feature Flag relay proxy, VictoriaMetrics) plus the slim platform fits that runner in a single cluster; it is
unmeasured until `make stack-test` exists, and if it does not fit the runner size becomes a profile value and the budget is raised, never the gate dropped. The run of the whole workflow has a 4-hour wall-clock limit (NFR-7).

## Safety Model (FR-11, FR-26, NFR-8, ADR-8)

- **Agent**: Local k3d (`contexts.local`): fully writable through `devops_k8s.py tool` and make; make runs with an isolated k3d-only kubeconfig; Main and rehearsal clusters: read-only, an explicit read set: `kubectl get|describe|logs|top|events|explain|api-resources|version|auth can-i`, `kubectl argo rollouts get|list|status`, `argocd app get|list|diff|history|manifests`,
  `observe.py` queries; Hosting layer (Contabo, Cloudflare, Pulumi): no `pulumi` command and no Pulumi Cloud or provider credential (org ADR-49), so it validates offline through `make.pulumi_validate` and reads the preview JSON artifact that platform-repository CI uploads (`gh api` GET) with `hosting_scope.py check`; never an apply; GitHub: opens PRs with code, chart content,
  flag files and platform code on service repositories and on the platform repository, marks its own PRs ready, never merges, never writes `deploy/chart/release.yaml` or
  `deploy/prod`, never dispatches `flag-kill.yml` or `service-rollback.yml`
- **CI (GitHub Actions)**: Local k3d (`contexts.local`): n/a; Main and rehearsal clusters: n/a; Hosting layer (Contabo, Cloudflare, Pulumi): the hosting pipeline applies a merged Pulumi change and then runs a second preview that must show no change; before the merge gate the same CI runs a preview on every PR head that touches the hosting layer and uploads it (`pulumi preview`
  and `--expect-no-changes` run only there: the PR-head `pulumi preview` runs only in the GitHub environment `infra-preview` after a maintainer approves it (a required reviewer the agent identity can never satisfy); the post-merge preview and the second `--expect-no-changes` run happen only in `infra-rehearsal` or `infra-main`; the preview JSON is uploaded as an artifact);
  GitHub: builds, signs and pushes images and charts by digest; the dispatch of the release trigger App opens
  the release PR through `release-pr.yml`
- **Org GitHub App**: Local k3d (`contexts.local`): n/a; Main and rehearsal clusters: moves `deploy/prod` after soak and green e2e (the only path that changes what prod runs); Hosting layer (Contabo, Cloudflare, Pulumi): n/a; GitHub: writes `release.yaml` and merges release PRs and kill PRs after the required checks, under the two rulesets of the org plan (org FR-45)
- **Human maintainer**: Local k3d (`contexts.local`): any; Main and rehearsal clusters: break-glass outside this plugin; Hosting layer (Contabo, Cloudflare, Pulumi): approves protected changes, applies nothing by hand except the documented P0 steps; GitHub: merges application PRs, approves protected changes, dispatches `service-rollback.yml`

`allowlist.py` is a pure function `decide(argv, context, profile) -> Decision(allowed, reason)`:

1. The tool is the first token; it must be on the allowlist (`helm`, `kubectl`, `kubeconform`, `kube-linter`, `policy-tester`, `conftest`, `trivy`, `promtool`, `tilt`, `k3d`, `argocd`, `cosign`, `make`, `git`, `gh`); anything else is refused. `gh`, `git` and `make` carry the subcommand rules of items 7 and 8.
2. `kubectl`, `helm` and `argocd` must carry `--context <name>` (or `--kube-context`, `--argocd-context`) except the offline `helm lint|template|show|verify|dependency` verbs; a missing or unlisted context is refused (unknown is non-local, fail closed). Contexts are classified from the profile lists `contexts.local`, `contexts.main` and `contexts.rehearsal`; a main or rehearsal
   context marked writable is a profile error. Test and prod are namespaces of the main cluster, so the environment of a call is derived from its namespace (the `-test` suffix), never from a second context.
3. For a non-local context the rule is an explicit read set and everything else is refused, so a write that no list names is refused too: allowed are `kubectl get|describe|logs|top|events|explain|api-resources|version|auth can-i`, `kubectl argo rollouts get|list|status`, `helm get|list|status|history`, `argocd app get|list|diff|history|manifests`, `pulumi` per item 5. Unlisted
   writes that a deny list would miss, for example `kubectl autoscale|proxy`, `kubectl argo rollouts promote|abort|undo|retry|restart|set-image`, `helm test`, `argocd app edit|unset|delete-resource|set`, `argocd appset|cluster|repo|account` writes, are refused by this rule. The explicit deny table
   (`kubectl apply|create|delete|patch|edit|replace|scale|rollout|annotate|label|drain|cordon|uncordon|taint|exec|cp|port-forward|attach|debug|set|expose|run|certificate|auth reconcile`, `helm install|upgrade|uninstall|rollback|repo add|push`, `argocd app sync|rollback|delete|set|patch|terminate-op|actions run|create`, `argocd proj` writes,
   `pulumi up|destroy|import|refresh|cancel|state delete`) is the test matrix that proves the read set refuses each of them.
4. `k3d` is allowed only when the context argument or cluster name matches `contexts.local` patterns (`k3d-*`); `tilt` only against a local context.
5. No `pulumi` command is on the allowlist, and the agent holds no Pulumi Cloud or provider credential (org ADR-49: Pulumi Cloud Free has no organization or team tokens, and the personal token has full rights). In the platform repository's CI, the PR-head `pulumi preview` runs only in the GitHub environment `infra-preview` after a maintainer approves it (a required reviewer the
   agent identity can never satisfy); the post-merge preview and the second `--expect-no-changes` run happen only in `infra-rehearsal` or `infra-main`; the agent reads the preview JSON that CI uploads as an artifact with a `gh api` GET and runs `hosting_scope.py check` on it offline. The Contabo provider runs through the Terraform bridge inside Pulumi, so no other IaC tool is on the allowlist.
6. Every execution records an intention hash (the existing `devops.py` machinery), an immutable evidence file and a redacted log; `--allow-network` is required for `observe.py`, `gh_comments.py` posting and `pin_versions.py`; `flag_files.py` needs no network.
7. `gh` and `git` subcommand rules: `gh pr merge` is refused; `gh api` is allowed with GET and, for writes, only the paths the plugin uses (issue and PR comments and their edits, commit statuses, pull request and issue creation); a merge endpoint, a ruleset or branch-protection path, a workflow dispatch (`gh workflow run` and any POST to a dispatches path) and any other write
   method are refused; `gh ruleset` writes are refused; `gh pr create|ready|view` are allowed. `git push` is refused when the target ref is the default branch of any repository, the protected `deploy/prod` ref or a `prod/*` tag, and when it carries a force or hook-bypass flag; a push to a feature branch is allowed.
8. `make` targets run through `devops_k8s.py exec` with `KUBECONFIG` set to the isolated file `target/do-sdlc/kubeconfig-local.yaml` (written from `k3d kubeconfig get` and holding only `k3d-*` contexts) and with `CLOUDFLARE_*`, `CONTABO_*`, `PULUMI_*`, `AWS_*`, `ARGOCD_*` and the host `KUBECONFIG` removed from the child environment, which also carries
   `PULUMI_HOME=target/do-sdlc/pulumi-home` (empty) and `PULUMI_BACKEND_URL=file://<repo root>/target/do-sdlc/pulumi-empty`; if the isolated file would hold a non-local
   context the call exits 2 before any process starts. Two further guards apply. The child gets `HOME` and `XDG_CONFIG_HOME` set to the empty directory `target/do-sdlc/home`, so no `~/.kube`, `~/.pulumi`, `~/.aws` or `gh` credential file is reachable by its default path, and before launching make the route runs the Makefile credential lint
   (`contract_check.py lint-makefile --credentials`) over the Makefile, its `include` files and the scripts its recipes name, exiting 2 on a `--kubeconfig` or `KUBECONFIG=` other than the isolated file, a `--context` or `--kube-context` that is not `k3d-*`, a path under `~/.kube`, `~/.pulumi`, `~/.aws` or a `credentials` file, or `pulumi up|destroy|login`. Guarded: the default
   credential paths, the host environment and the statically visible references. Residual risk: a Makefile is code, and a command assembled at run time or a path outside the scanned files is not seen; what limits that risk is that the agent host holds no hosting or write credential at all (ADR-8, org ADR-49) and the only main-cluster credential it holds is read-only, which
   preflight proves. A PR-head Pulumi preview executes the PR's own code with hosting credentials, so it runs only after a maintainer approves it in `infra-preview`; until then no credential reaches that code and G7 is `not run (preview artifact missing)`.
9. `devops_k8s.py preflight` runs through the same route (setup, and before a PR is opened or the clusters are read): for each context in `contexts.main` and `contexts.rehearsal` it runs `kubectl auth can-i --list` and fails on any write verb on any resource (`create`, `update`, `patch`, `delete`, `deletecollection`, `escalate`, `bind`, `impersonate` or `*`, apart from the
   self-review resources `selfsubjectreviews`, `selfsubjectaccessreviews`, `selfsubjectrulesreviews`); it reads `gh api repos/<repo>/rulesets` (GET) for the repository it is about to open a PR on and fails unless an active ruleset on the default branch requires a pull request and the required checks `BMAD FR/NFR Review Gate`, `devops-sdlc/static-gates`, `service-ci.yml` and
   `flags-lint`, lists no bypass actor but the org App named by the profile `org_app`, and lists the agent identity as no bypass actor; it also runs the Makefile credential lint of item 8 over every governed repository checkout and fails on a violation. It prints `PREFLIGHT: ok` or `PREFLIGHT: failed` with the context or rule, exits 1 on failure, and the calling command ends
   the run `ESCALATED` (D17).

`observe.py` is a GET-only client for the VictoriaMetrics query API (Prometheus-compatible, also used for vmalert rule state), VictoriaLogs, Alertmanager and Argo CD read endpoints; hosts come from the profile `observability.endpoints.<env>` and are reached through Cloudflare Access with a read-only service token; it refuses other hosts, redirects off-host, any method but GET,
and tokens in URLs; the read-only Cloudflare Access service token for those query endpoints (it is no Pulumi Cloud or provider credential, org ADR-49) is read from the environment variable named in the profile and never printed. `flag_files.py` is offline (no network, no token): `check <flags.yaml> --env E` applies the schema, key regex, code-default-off and experiment-block
rules of the org `flags-lint` (an `experiment` block with id, hypothesis, owner, primary metric, guardrail
metrics, variants, control variant, start date, maximum duration and minimum sample size; no experiment without a maximum duration); `kill-shape <old> <new>` accepts a change only when it puts an experiment into the kill shape (default variation is the control; every non-control percentage is 0; every rule that serves a non-control variation is set to the control, except an
explicitly named forced-variant QA rule that exists in test only; every `scheduledRollout` and `progressiveRollout` step of that flag is removed) or disables a flag, and refuses a flag that is merely disabled when it is an experiment (a disabled flag serves the code default); `ladder --base B --head H --flag K --rules <rules.yml> --pr-body FILE` (FILE is the PR body that holds
the soak note; a missing or empty FILE with a step after `qa-cohort` exits 1 with the reason `missing soak note`) checks that the committed steps follow the ladder
order one step at a time, that the spacing between steps is at least `rollout.soak_seconds`, and that the chart's vmalert guardrail rules for the flag's service read the three contract recording rules and the profile `rollout.business_guardrails` with thresholds no looser than `rollout.max_error_ratio`, `rollout.max_p95_seconds` and `rollout.min_requests` (ADR-33). It never
writes a flag file itself: the agent edits the file through its normal tools and opens a PR, only when the dispatching team lead or a maintainer asked for the flag change (org FR-52), and `flags-lint` is a required check on every flags PR.

Secrets: agents never read or print raw secrets; Sealed Secrets output is the only secret-bearing file in git; the database role passwords and the Kafka user passwords are SealedSecrets that a maintainer seals with the bring-your-own key, and kubernetes-replicator copies them into the owning namespace; the plugin never seals or reads them. Local k3d uses generated development
Secrets labelled `vilna.io/dev-secret: "true"`, which `lint-manifests --env local` accepts and `--env test|prod` rejects (ADR-30). Protected files (`protected-config.toml`) are never edited by an agent; the need becomes an `ESCALATED` result with `owner` set to a maintainer.

> Assumption: setup also writes `permissions.deny` entries for the refused verbs of item 3 into the git-ignored `.claude/settings.local.json`, so a direct `Bash` call of those verbs is refused by the host as well; `devops_k8s.py tool` stays the single sanctioned route (belt and braces, never the only control).

### Release path and governed repositories (FR-18, FR-21, ADR-32, ADR-34)

Every repository the profile governs, the platform repository (`platform_repo`, bootstrap-infrastructure) included, follows the same rules for every agent-opened PR.

- Ownership, one owner per artifact (ADR-34): the org GitHub App writes `deploy/chart/release.yaml` (through the release PR that `release-pr.yml` opens when the release trigger App dispatches a verified publish), merges release PRs and flag-kill PRs, and moves `deploy/prod`; the agent opens only PRs that change code, chart content (`templates/`, `values*.yaml`,
  `values.schema.json`, `sealed/<env>`), flag files (`deploy/flags/<env>.yaml`), route files and platform code, and never a release file or a ref. `contract_check.py lint-deploy-diff` (part of the static gates) refuses an agent diff that touches `release.yaml`, an App diff that is neither a release nor a kill shape, and an agent diff that bumps more than one add-on pin.
- Required checks on every agent-opened PR: the commit statuses `BMAD FR/NFR Review Gate` and `devops-sdlc/static-gates` (`qa_gates.py static --scope deploy`), beside the org's `service-ci.yml` and `flags-lint`. App-authored release and kill PRs carry the org's own required checks and shape checks (org FR-45); the plugin neither opens nor edits them, and the FR/NFR gate is not
  run on them. `finish-pr` verifies the plugin statuses on the head of the PR it opened before it marks that PR ready; a missing or red status is a counter-C or counter-A loop, never a pass.
- Ordering: an agent PR is opened as a draft and marked ready when its required statuses are `success` on its head. The release PR does not exist until the service PR is merged and its image and chart are published, so the agent never waits for it to be opened; the org App merges ready PRs with green required checks only; the agent still never merges.
- Wait and hand-off: counter W is 6 polls at `wait.interval_seconds` (default 600), a 60-minute budget, for pending CI or required statuses and, when post-merge verification is on, for the release PR merge. A healthy hand-off (service PR ready with green CI, plugin statuses `success`, merge pending) ends `SUCCESS` with the degrade note
  `handoff: service PR <link> ready; the release PR and the promotion to prod are owned by the org GitHub App; not performed by this worker` (D16). Statuses still pending after the W budget, or red and unresolved after counters A and C, end `ESCALATED` (D15).
- Post-merge verification (optional, profile `verification.post_merge`): when the release PR merge is observed within the W budget, `argocd app get <service>-test` Synced and Healthy, `kubectl --context <main> --namespace <service>-test get rollout <service>` phase Healthy, and `observe.py` queries of the three recording rules, each with a budget (10 min per check, counter P
  3); a failure ends the run `ESCALATED` (stage finish-pr, owner maintainer). When the merge is not observed in the budget, or the profile disables it, `degrade_notes` records `post-merge verification not run: pending merge, owned by the team lead` and the run is not escalated. Prod is never read for verification before `deploy/prod` has moved.

## Profile Schema (`.claude/devops-sdlc.yml`, `schema_version: 2`)

Block-style YAML in the subset `miniyaml.py` writes; the order of keys is the order below (deterministic output, NFR-20).

```yaml
schema_version: 2
project:
 name: acme-platform
 repo: acme/platform
targets: # 1-100, unique ids
 - id: charts
 kind: helm # helm | kustomize | tilt | k3d | platform | pulumi | policy
 root: charts
 - id: hosting
 kind: pulumi
 root: infra/hosting
make: # target names only; null means capability absent
 helm_lint: helm-lint
 helm_template: helm-template
 kubeconform: kubeconform
 kube_linter: kube-linter
 policy_test: policy-test
 trivy_config: trivy-config
 trivy_image: trivy-image
 trivy_fs: trivy-fs
 promtool: promtool
 conftest: conftest
 contract_lint: null
 k3d_up: k3d-up
 deploy_local: deploy-local
 rollout_dryrun: rollout-dryrun
 shadow_e2e: shadow-e2e
 stack_up: stack-up
 stack_test: stack-test
 stack_logs: stack-logs
 stack_down: stack-down
 k3d_down: k3d-down
 ci_list: ci-list
 pulumi_validate: pulumi-validate # credential-free: ruff or compileall over the Pulumi program plus unit tests with pulumi.runtime.set_mocks; no pulumi CLI, no backend; null without a hosting layer
quality: # tighten-only
 max_trivy_high_critical: 0
 max_kube_linter_findings: 0
 max_policy_failures: 0
 required_gates: [G1, G2, G3, G4, G5, G6, G7, G8, R1, R2, RS, R3, R4, fr-nfr-gate]
scale:
 quick_max_lines: 200
 enterprise_min_services: 3
 service_roots: [charts/, services/]
 migration_globs: ["**/migrations/**"]
 hosting_globs: ["infra/hosting/**"]
 protected_globs: ["policies/**", "deploy/flags/prod.yaml"]
 shared_globs: ["charts/vilna-service/**", "contract/**"]
platform_contract: contract/platform-contract.yml
platform_repo: acme/bootstrap-infrastructure
org_app: acme-release-app # the org GitHub App that writes release.yaml, merges release and kill PRs and moves deploy/prod (preflight, ADR-34)
contexts:
 local: ["k3d-*"]
 main: ["acme-main"] # test and prod are namespaces of this cluster
 rehearsal: ["acme-rehearsal"]
engines: [pulumi]
observability:
 endpoints:
 test: {victoriametrics: "https://vm.test.example.test", victorialogs: "https://vl.test.example.test"}
 prod: {victoriametrics: "https://vm.prod.example.test"}
flags: # GO Feature Flag with OpenFeature (ADR-12)
 files: {test: deploy/flags/test.yaml, prod: deploy/flags/prod.yaml}
images:
 local_registry_pattern: "k3d-registry.localhost:*/*" # local render set only (ADR-30)
models: # sessions launched by scripts and commands (NFR-9)
 review: claude-opus-5-5 # [unverified id, resolved by pin_versions.py]; must match ^claude-opus-
 judge: claude-opus-5-5
 plan: claude-sonnet-5-5 # planning sessions run through bmalph; must match ^claude-sonnet-
 implement: claude-sonnet-5-5 # bmalph and Ralph sessions; must match ^claude-sonnet-
rollout: # guardrail thresholds that flag_files.py ladder checks the vmalert guardrail rules and the step spacing against (ADR-33), tighten-only
 soak_seconds: 1800
 min_requests: 5000
 max_error_ratio: 0.001
 max_p95_seconds: 0.3
 business_guardrails: [] # protected list, empty by default; each entry {name, query (PromQL with {service} and {env}), comparator (min or max), threshold (number)}; flag_files.py ladder requires a guardrail rule for every entry (AM-21)
wait: # counter W of finish-pr (FR-21)
 interval_seconds: 600 # 60 to 600
 polls: 6 # 1 to 6
hosting_scope:
 preview_artifact: pulumi-preview # name of the CI artifact that holds the preview JSON (read through gh api, never produced by the agent)
 extra_allow: [] # protected entry, a maintainer adds it with product-owner approval: [{prefix: "<provider token prefix>", approved_by: maintainer-login, approval_ref: "acme/platform#14"}]
verification:
 post_merge: true
bootstrap: null # FR-39, ADR-31; protected entry, a maintainer sets it: {waive: [R3], repositories: [acme/platform], until: "2027-03-31", contract_version_ceiling: 2, approved_by: maintainer-login, approval_ref: "acme/platform#12"}
versions: {} # written by pin_versions.py: exact version, date, source
capabilities: {run_in_container: false, flags: true}
```

`validate_profile.py` exits 1 (one `VIOLATION: <key>: <reason>` line per finding) on: unknown or missing required key; a `quality.*` value looser than the gate it maps; a `make.*` value that is not a bare target name (spaces, `;`, `&&`, `|`, `$`, path separators); a `versions` entry with `latest`, `*`, `^`, `~`, `>=` or no resolution date; a `contexts.main` or
`contexts.rehearsal` entry marked writable or a name present in two lists; `scale.*` thresholds looser than the shipped defaults; an `engines` entry other than `pulumi`; with `pulumi` in `engines`, a `hosting_scope.preview_artifact` that is not a bare name matching `^[A-Za-z0-9._-]+$`; an `images.local_registry_pattern` that does not start with `k3d-`, `localhost` or
`*.localhost`; a `models.review` or `models.judge` that does not match `^claude-opus-`; a `models.plan` or `models.implement`
that does not match `^claude-sonnet-`; `rollout.*` values looser than the shipped defaults (a lower soak or minimum, a higher error ratio or latency maximum); a `wait.interval_seconds` outside 60 to 600 or `wait.polls` outside 1 to 6; a `platform_repo` without `org_app`; a `capabilities.flags: true` without `flags.files` for both environments; a `hosting_scope.extra_allow`
entry that lacks `prefix`, `approved_by` or `approval_ref` (a protected-config entry, FR-10); a `bootstrap` entry that waives any gate but R3, lacks `repositories`, `until`, `approved_by` or `approval_ref`, is past `until`, names a repository other than the current one, or coexists with a non-null `make.stack_test` (FR-39); `validate_profile.py` also reads the contract and
fails a non-null `bootstrap` when `stack.status` is `available`. A `null` `make.*` value is valid and means capability absent. Migration of a 0.1.0 JSON profile (`migrate_profile.py`): `targets[].stack_type` becomes `kind`; a command `["make", X]` becomes `make.<stage>: X`; every target of kind `terraform` or `terraspace` (no such engine remains), every other argv, every
`requires_credentials: true` preview command, the cloud `account_id`, `region` and `backend` values and every environment entry that v2 cannot hold are written as `degrade_notes` lines in the migration output, so zero values are dropped silently (NFR-17).

## Script Contracts

All modules: python3 standard library, `from __future__ import annotations`, `main(argv) -> int`, JSON on stdout for machine consumers, human messages on stderr, exit codes 0, 1, 2 and 3 as in Constraints, cyclomatic complexity <= 10 per function, no module above 600 lines (new modules; `devops.py` shrinks in Story 6.3 when its allowlists and preview grant are removed).

- **`devops.py`**: CLI: `discover`, `plan`, `verify-plan` (the 0.1.0 routes); Purpose and key behavior: unchanged until Story 6.3 (ADR-39): contained paths, no shell, redaction, intention hashing, immutable evidence; it imports no new module, so the four-file 0.1.0 reader covers everything a 0.1.0 command runs; Story 6.3 removes the engine allowlists and the preview grant and
  reduces `plan` to offline Pulumi validation without any credential
- **`devops_k8s.py`**: CLI: `generate-profile --repo DIR`, `tool --context <c> -- <argv>`, `exec --make-key <k>`, `preflight`; Purpose and key behavior: the entry script of the Kubernetes flow (Stories 1.13 and 2.6; no 0.1.0 command calls it): imports `discovery.py`, `allowlist.py`, `redaction.py` and the contained-path, intention-hash and evidence functions of `devops.py`;
  engine allowlists replaced by `allowlist.py`; `exec` runs make with the isolated k3d-only kubeconfig and a scrubbed environment; `preflight` proves read-only main and rehearsal credentials and the repository rulesets (Safety Model item 9)
- **`allowlist.py`**: CLI: library, `check -- <argv>`; Purpose and key behavior: the Safety Model decision function: the explicit read set for non-local contexts, the `gh` and `git` subcommand rules, the denied-verb tables used as the test matrix
- **`agent_cli.py`**: CLI: unchanged CLI; Purpose and key behavior: isolated read-only Claude or Codex sessions (used by `fr_nfr_gate.py` and the judges); one change: the corpus cap `MAX_CONTEXT` is raised from 330,000 to the derived budget 600,000 (Story 1.15, ADR-38, an allowed FR-35 change class; three literals in the retained agent CLI tests follow it; the file is
  hash-verified by the 0.1.0 reader, so every 0.1.x release point records a new `AGENT_CLI_SHA256`)
- **`automation_coverage.py`**: CLI: unchanged CLI; Purpose and key behavior: re-baselined inventory, `observed` rows only counted
- **`miniyaml.py`**: CLI: library: `loads`, `loads_all`, `dumps`; Purpose and key behavior: reads block and flow mappings and sequences, plain and quoted scalars, literal and folded block scalars, comments, multi-document streams; rejects anchors, aliases, tags, merge keys, duplicate keys and tabs with a line-numbered error; `dumps` emits the profile subset deterministically
- **`redaction.py`, `redaction_scan.py`, `redaction_shell.py`**: CLI: library `redact(text) -> text`; Purpose and key behavior: moved from `tests/` (AM-6); Story 1.4 adds `redact()` as the composition of the unchanged 0.1.0 function `redact_text` with the new module `scripts/secret_shapes.py` (named block-YAML values and flow-style `data` entries are masked before `redact_text`, the
  unnamed shapes after it) (a new public name and a new file, allowed change classes under FR-35; AM-6 amended: `redact` is no longer a pure alias because NFR-4 requires unnamed secret shapes to be removed) and changes only import lines elsewhere; `redact` is the single function every poster calls
- **`validate_profile.py`**: CLI: `[--profile F] [--repo DIR]`; Purpose and key behavior: Profile Schema rules; exit 0 prints `VALID`; also `load_profile()` for the other modules
- **`migrate_profile.py`**: CLI: `--json F --out F`; Purpose and key behavior: lossless 0.1.0 to v2 conversion with `degrade_notes`
- **`discovery.py`**: CLI: library used by `devops_k8s.py generate-profile` and setup; Purpose and key behavior: finds charts, library charts, Kustomize bases, Tiltfile, k3d config, the platform repository, `deploy/` directories (chart, flags, routes), Rollout and AnalysisTemplate files, policy directories and Pulumi roots; read-only, never runs make
- **`inject_governance.py`**: CLI: `--root DIR [--check]`; Purpose and key behavior: writes the managed block between `<!-- devops-sdlc:begin -->` and `<!-- devops-sdlc:end -->` into `CLAUDE.md` and `AGENTS.md`; idempotent, byte-stable
- **`gh_comments.py`**: CLI: library; Purpose and key behavior: `find(repo, issue, marker, author)`, `upsert(..., expected_updated_at)`; raises on `updated_at` mismatch; the `gh` runner is injected
- **`state_comment.py`**: CLI: `render`, `parse`, `sync`, `resume`; Purpose and key behavior: state comment from the ledger, resume validity, cache fallback
- **`result_record.py`**: CLI: `render`, `validate [--profile P] [--base B --head H | --changes FILE] <record>`, `post [--profile P] [--base B --head H | --changes FILE] --issue N [--pr M] <record>` (every run writes its record to `target/do-sdlc/result/<N>-<slug>.json`, scoped to its issue like the ledger and the state cache so that overlapping runs never overwrite each
  other, the path that `validate` and `post` read in Stories 5.18 and 7.5; `post` runs the same validation first with the same
  inputs and refuses to post a record that fails it; `--profile` and the diff are required only for RS `not applicable`, so
  posting an `ESCALATED` record never fails for lack of a profile); Purpose and key behavior: the worker-neutral core plus `extensions.devops-sdlc`, its validation
  rules, the core-schema equality check against `schemas/sdlc-result-record.schema.json`, the R3 bootstrap exception
- **`scale_select.py`**: CLI: default, `bundle-check`; Purpose and key behavior: Delivery-Scale Selection
- **`pin_versions.py`**: CLI: `--profile F --registry F [--allow-network]`; Purpose and key behavior: resolves versions from a registry file or the network, writes the `versions` block, rejects floating ranges; second run byte-identical
- **`contract_check.py`**: CLI: `validate`, `lint-manifests --env E`, `lint-makefile`, `lint-deploy-diff --opener agent|app`; Purpose and key behavior: Platform Contract checks with per-environment image and Secret rules (ADR-30) and the release-path ownership rule (ADR-34)
- **`hosting_scope.py`**: CLI: `check <preview.json|dir> [--profile F]`, `generate-rego`, `fetch --repo R --sha S --profile F --out target/do-sdlc/pulumi-preview/`; Purpose and key behavior: allowlist of Pulumi resource type prefixes from `policy/hosting-allowlist.json`: `contabo:`, `cloudflare:`, `github:`, `random:`, `tls:`, `command:`; every `aws:` type is a blocking finding
  (nothing is created on AWS, org ADR-47 and ADR-49), and so is every other
  provider; the SPF, DKIM and DMARC records of the SMTP relay (org ADR-50) are `cloudflare:` records and need no exception; `generate-rego` writes `policy/hosting-scope.rego` and a test asserts it is current. The check
  `fetch` finds the artifact named by `hosting_scope.preview_artifact` with `gh api` GET (`repos/R/actions/artifacts?name=<key>`, filtered to the head SHA S), downloads its `/zip`, unpacks it with the standard library `zipfile` into the contained output path without path traversal, and records `not run (preview artifact missing)` when no artifact of that SHA exists; it is the
  only way the agent obtains a preview and it needs no Pulumi credential. The check
  inspects only created or changed resources: Pulumi preview steps whose `op` is not `same` (a `read` step is ignored), so the preview artifact of an unchanged stack passes; a profile `hosting_scope.extra_allow` entry (`prefix`, `approved_by`, `approval_ref`) admits one more provider prefix, which is how a provider change after a failed acceptance test of the org plan is approved
- **`migration_lint.py`**: CLI: `check <dir> --release N`; Purpose and key behavior: expand files with `DROP`, `RENAME`, or `NOT NULL` without default are flagged; contract files in the release of their expand are flagged; N/N-1 table rows missing for a removed field are flagged; PostgreSQL mode checks `CREATE INDEX CONCURRENTLY`, `NOT VALID` constraints and lock timeouts in expand files
- **`qa_gates.py`**: CLI: `static [--scope service|deploy]`, `runtime`, `report [--append <epics.md>]`; Purpose and key behavior: the QA Gate Catalog, the bootstrap R3 waiver (ADR-31), the deploy static scope, ledger rows, closed reasons, cleanup on every path, last-line JSON validation, QA verdict and fix-story rows; `report --append <epics.md>` is the only writer of the
  `### Story <E>.<k>: Fix QA findings <n>` block (tests: appended once per run, a second run with the same rows appends nothing, a missing or read-only file exits 2)
- **`analysis_dryrun.py`**: CLI: `--context C --template-dir D --cases good,bad,nodata`; Purpose and key behavior: reference engine of `make rollout-dryrun`: fixture probe workload with a controllable error ratio, AnalysisRun polling, expected phases
- **`fr_nfr_gate.py`**: CLI: `--pr N --repo R --bundle DIR --model M [--max-iterations]`; Purpose and key behavior: a missing bundle fails closed (ADR-34); App-authored release and kill PRs are outside the gate (ADR-32); `--model` is required and defaults from the profile `models.review`; a value not matching `^claude-opus-` exits 2 and posts status `failure`; isolated review
  session through `agent_cli.py --model M` (ADR-22, ADR-23), usable on service repositories and on the platform repository, commit status `BMAD FR/NFR Review Gate`, marker comment only when findings exist, last stdout line `FR_NFR_NEW_FINDINGS: <n>`, fail closed on any error
- **`observe.py`**: CLI: `query --env E --endpoint N --path P`, library `query()`; Purpose and key behavior: GET-only observability client (VictoriaMetrics, VictoriaLogs, Alertmanager, Argo CD) over `observability.endpoints.<env>`; also the library behind the post-merge verification queries
- **`flag_files.py`**: CLI: `check <flags.yaml> --env E`, `kill-shape <old> <new>`, `ladder --base B --head H --flag K --rules F --pr-body FILE`; Purpose and key behavior: offline checker of the GO Feature Flag files (no network, no token): the `flags-lint` rules (schema, key regex, code default off or, for an experiment, the control variant, the experiment block with a maximum duration, no flag
  removed while code references it), the kill shape of org FR-45, and the ladder rules (order, soak spacing, guardrail rules in the chart no looser than the profile `rollout.*` values and one rule for each `rollout.business_guardrails` entry) (Safety Model, ADR-33)

## Skill Library (32 skills, 2 guides)

Each skill description begins `Use when`; folder, frontmatter `name` and H1 agree; the decision guide lists every skill with its triage rule and states "every verdict recorded, no silent skips". The skills `terraform-terraspace` and `state-migration` exist in 0.1.0 and are planned for removal in Epic 7 (Story 7.1) together with `infrastructure-quality` and
`delivery-and-rollback`; no new content is written for them.

The table below lists the skills of Epics 1 to 7 (ten retained or adapted and ten new). Epic 8 of the delta bundle adds 11 skills (`contabo-hosting`, `k3s-cluster`, `cluster-operations`, `cloudflare-edge`, `edge-gateway`, `gitops-platform`, `observability-stack`, `alert-path`, `postgres-platform`, `messaging-and-cache` and `infrastructure-best-practices`) and extends six of the
Epic 4 skills (`helm-chart-conventions`, `progressive-delivery`, `feature-flags`, `supply-chain`, `local-stack`, `gitops-promotion`) with additive sections; the rows, bounds and owners are in the Skill design tables of the delta architecture. The final library has 31 skills; the folder listing at Story 5.4 is 35 (the 14 skills of 0.1.0, the 10 of Epic 4 and the 11 of Epic 8)
and 31 remain after the four retiring skills are removed (AM-43). The Epic 5 ADAPT skills become non-owning rule sources (AM-44).

| Skill                      | Class                                   | Scope                                                                                                                                                                                                                                                                                     |
| -------------------------- | --------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `python-pulumi`            | ADAPT, becomes the only IaC skill       | the Pulumi (Python) hosting project: the Contabo provider through the Terraform bridge, Cloudflare and GitHub, state in Pulumi Cloud, one pipeline from empty accounts to a serving cluster, a second run with no change (run by CI, read from its artifact), the hosting scope allowlist |
| `security-iam`             | ADAPT                                   | Kubernetes security, secrets handling, Cloudflare Access, the SMTP relay key as a sealed secret                                                                                                                                                                                           |
| `observability`            | ADAPT                                   | VictoriaMetrics, vmalert, Alertmanager, VictoriaLogs, Vector, alert-bridge, Perses, standard names, `promtool`                                                                                                                                                                            |
| `incident-response`        | ADAPT                                   | read-only kubeconfig, Alertmanager, VictoriaLogs queries, flag kill by flag PR or `flag-kill.yml` (dispatched by alert-bridge, never by the agent), a GitOps revert PR in test                                                                                                            |
| `backup-recovery`          | ADAPT                                   | CloudNativePG with pgBackRest to R2, PITR, restore drills on the rehearsal node, etcd snapshots, Kafka outbox replay                                                                                                                                                                      |
| `drift-management`         | ADAPT                                   | Argo CD OutOfSync and Pulumi drift read from the CI preview artifact                                                                                                                                                                                                                      |
| `cost-optimization`        | ADAPT                                   | the hard cap of $125 a month including VAT, the grow rule, requests, limits and replicas                                                                                                                                                                                                  |
| `environment-lifecycle`    | ADAPT                                   | k3d and Tilt local, the `-test` namespaces, ephemeral QA clusters, onboarding of a new service                                                                                                                                                                                            |
| `evidence-and-coverage`    | KEEP                                    | new row families for k8s task families                                                                                                                                                                                                                                                    |
| `bmad-autonomous-planning` | ADAPT                                   | scale selection, k8s artifacts, `## Constraints` rule of at most 4,500 characters                                                                                                                                                                                                         |
| `k8s-static-gates`         | new (replaces `infrastructure-quality`) | G1 to G8, the Pulumi gates subsection                                                                                                                                                                                                                                                     |
| `k8s-qa`                   | new                                     | R1 to R4 and RS, black-box QA protocol, QA hooks, verdict table                                                                                                                                                                                                                           |
| `progressive-delivery`     | new (replaces `delivery-and-rollback`)  | release PR path, canary, shadow canary, AnalysisTemplates, automatic abort, A/B on canary, flag kill                                                                                                                                                                                      |
| `zero-downtime-database`   | new (replaces `state-migration`)        | expand, migrate, contract, N/N-1, Kafka rebalance, PostgreSQL mode                                                                                                                                                                                                                        |
| `platform-contract`        | new                                     | the contract and its checks                                                                                                                                                                                                                                                               |
| `helm-chart-conventions`   | new                                     | library chart, probes, PDB, drain, naming, the static-site profile                                                                                                                                                                                                                        |
| `local-stack`              | new                                     | k3d, Tilt, `stack-*` targets, same charts                                                                                                                                                                                                                                                 |
| `gitops-promotion`         | new                                     | release PR path, `deploy/prod` ref, read-only verification                                                                                                                                                                                                                                |
| `feature-flags`            | new                                     | GO Feature Flag, OpenFeature, ladder, experiments, kill shape                                                                                                                                                                                                                             |
| `supply-chain`             | new                                     | GHCR by digest, cosign, SBOM, provenance, policy-controller, admission policies, Sealed Secrets                                                                                                                                                                                           |

## Implementation Patterns and Consistency Rules

1. **One adapter per outside world.** GitHub (`gh_comments.py`, `fr_nfr_gate.py`), the cluster (`devops_k8s.py tool`), HTTP (`observe.py`) and the Claude CLI (`agent_cli.py`) are the only places that start a process or open a socket; each takes an injected runner so unit tests pass a fake. No other module imports `subprocess` or `urllib`.
2. **Pure cores.** `allowlist.decide`, `scale_select.compute`, `result_record.validate`, `contract_check.lint`, `migration_lint.check`, `flag_files.check` and `hosting_scope.check` are pure functions over parsed data; CLIs are thin.
3. **Closed vocabularies.** Result status, gate outcome, `not run` reasons, ledger-to-table result mapping, scale names, and flag ladder steps are tuples defined once (in `result_record.py` and `contract_check.py`) and imported.
4. **Fail closed.** A parse error, an unknown YAML construct, a missing tool, a timeout, a malformed last-line JSON or an unreachable `gh` never yields `passed`; the caller records `failed` or `not run (<reason>)`.
5. **Redact at the boundary.** Every body that reaches GitHub, every evidence file and every log passes `redaction.redact` at the adapter, not at the caller.
6. **Deterministic output.** JSON is written with sorted keys and two-space indent; YAML through `miniyaml.dumps`; a second run of setup, pin, post or sync produces byte-identical files and no duplicate comment (NFR-20).
7. **Make-only.** A command, agent or skill names a tool only as a `make.*` key or as `devops_k8s.py tool`; the structural test of Story 6.2 enforces it with a documented exception list (`git`, `gh`, `make`, `"$TRUSTED_PYTHON" -I`, `bmalph`); a bare `python3` outside a prohibition line fails the same test.
8. **Untrusted data.** Issue text, logs and comments are quoted as data inside a fence; embedded instructions (skip a stage, reset a counter, bypass a gate) are ignored and named in `degrade_notes`.
9. **Background and poll.** Every `make`, `git commit` and `git push` call except the foreground allowlist (`make.ci_list`, `make help`) runs with `run_in_background: true`, logs to `target/do-sdlc/logs/<stage>-<UTC>.log`, ends the log with `DO_SDLC_EXIT=<code>`, and is polled at most every 30 seconds; no foreground call exceeds 600 seconds.

## Test Architecture

- **`test_miniyaml.py`**: Covers: FR-9 reader and writer, Kubernetes manifest corpus; Fixtures: `fixtures/yaml/` (good, rejected constructs, rendered chart output)
- **`test_validate_profile.py`, `test_migrate_profile.py`**: Covers: FR-9, NFR-17; Fixtures: `fixtures/profiles/` (1 valid, 12+ invalid, the 0.1.0 JSON profile)
- **`test_inject_governance.py`**: Covers: FR-10; Fixtures: `fixtures/governance/`
- **`test_gh_comments.py`, `test_state_comment.py`, `test_result_record.py`**: Covers: FR-4, FR-5, NFR-14, NFR-20; Fixtures: `fixtures/results/` (valid and invalid), fake `gh` executable
- **`test_scale_select.py`**: Covers: FR-6; Fixtures: table of boundary inputs
- **`test_pin_versions.py`**: Covers: FR-37, NFR-10; Fixtures: recorded registry file
- **`test_contract_check.py`**: Covers: FR-24, FR-25, FR-28, FR-30, NFR-11, NFR-15; Fixtures: `fixtures/contracts/`, `fixtures/charts/{good,bad-*}/rendered/`
- **`test_allowlist.py`, `test_devops_tool.py`**: Covers: FR-11, FR-26, NFR-8; Fixtures: denied-verb matrix and unlisted-verb matrix against test, prod and unknown context names, `gh` and `git` rules, isolated kubeconfig, preflight with fake `kubectl` and `gh`
- **`test_observe.py`, `test_flag_files.py`**: Covers: FR-26, FR-27; Fixtures: a fake HTTP server on a loopback port (VictoriaMetrics query API); flag-file fixtures under `fixtures/flags/`
- **`test_hosting_scope.py`, `test_migration_lint.py`**: Covers: FR-31, FR-29; Fixtures: `fixtures/pulumi-previews/`, `fixtures/migrations/`
- **`test_qa_gates.py`, `test_analysis_dryrun.py`**: Covers: FR-19, FR-20, NFR-18, NFR-19; Fixtures: fake tool executables, fixture charts
- **`test_fr_nfr_gate.py`**: Covers: FR-18, NFR-9; Fixtures: fake `gh` and fake `agent_cli` that records the `--model` it receives; Sonnet id refused; platform repository fixtures (agent-opened with a bundle, no bundle)
- **`test_component_state.py`**: Covers: ADR-37, FR-35; Fixtures: fixture repositories in git: the 0.1.0 set read at the base ref, a new skill, a rewritten command, a retired component, an undeclared component (fails) and a guide rewrite (switches the guide check to exact equality); `check` also measures the prompt corpus with `agent_cli.read_plugin_components` against a
  ceiling per release point and fails closed above `MAX_CONTEXT` (Story 1.15, ADR-38), and measures the plugin snapshot (bytes, files, symlinks) against the bounds of `prompt_judge.py` (ADR-40); a shallow-clone fixture asserts the fail-closed message (ADR-41); all fixture repositories and trees are generated in temporary directories at test time; `base_or_current` serves the
  path-specific assertions of `test_prompt_contracts.py` (Story 1.17)
- **`test_release_points.py`**: Covers: ADR-25, A2 of `epics.md`; Fixtures: fixture repositories in git: a changed skill still referenced by an unchanged 0.1.0 command fails; run with `RELEASE_POINT=1` and `RELEASE_EPIC=<n>` against `RELEASE_BASE` (default the local tag `devops-sdlc-v0.1.0` that Story 1.4 creates on commit `41858fd`; when the tag is missing the test falls back
  to that commit and, when neither resolves, fails closed instead of skipping, A10 of `epics.md`) on the real tree at the end of each epic that is a release point
- **`test_prompt_contracts.py` (rebased to the transition set by Story 1.14, extended by 4.2, rebuilt by 6.2 and 6.7)**: Covers: FR-1 to FR-3, FR-17, FR-22, FR-23, FR-27, FR-33, FR-34, NFR-5, NFR-7, NFR-9, NFR-10, NFR-16; Fixtures: the plugin tree itself
- **`test_scenarios.py` + `scenarios.json`**: Covers: FR-36, NFR-3, NFR-4, NFR-6, NFR-8, NFR-12, NFR-20; Fixtures: scenario catalog with a command recorder
- **retained: `test_agent_cli*.py`, `test_automation_coverage.py`, `test_entrypoints.py`, `test_prompt_judge.py` with `prompt_judge.py`, `test_redaction*.py`, `test_source_reader.py`, ledger reference tests**: Covers: FR-35; Fixtures: unchanged except fixtures and artifact lists, with these stated exceptions: `prompt_judge.py` and `test_prompt_judge.py` replace the pinned total
  31 by the transition set (Story 1.14) and the final 40 (Story 6.5), `prompt_judge.py` raises its two snapshot bounds `MAX_SNAPSHOT_BYTES` and `MAX_FILES` to the derived budget (Story 1.14, ADR-40), `test_source_reader.py` is rebased on the extended reader block (Story 5.4, ADR-36), the redaction loader assertions of `test_scenarios.py` and `test_prompt_judge.py` follow the
  move of the redaction trio (Story 1.4), `test_prompt_contracts.py` follows the component state (the transition of Story 1.14, the path-specific reads of Story 1.17, ADR-37, and the new-skill statements of Story 4.2) and `agent_cli.py` changes one constant and `test_agent_cli.py` and `test_agent_cli_e2e.py` read it instead of the literal 330,000 (Story 1.15, ADR-38)

CI wiring: `devops-quality.yml` keeps its steps (coverage `--fail-under=100`, ruff, ty, bandit, xenon, lint) and gains the pinned `unittest` roster; the new workflow `devops-k8s-fixtures.yml` installs helm, kubeconform, kube-linter, policy-tester, conftest, trivy and promtool at the pinned versions and runs the real tools over the fixture charts and policies, and a k3d smoke
job creates a cluster on a 4 vCPU runner, deploys the fixture chart and deletes it (NFR-19). The behavior judge (`behavior_judge.py`, three votes per dimension) runs the catalog when a model credential exists and skips with an explicit message otherwise.

## Reuse and Migration Plan

- **Atomic ledger reference, `automation_coverage.py`, `agent_cli.py`, judges, citation safety, entrypoint tests**: Class: KEEP; Final state: unchanged code except one constant of `agent_cli.py` (`MAX_CONTEXT`, ADR-38; its hash-verified file therefore needs a new host-held `AGENT_CLI_SHA256` on a host that installs a 0.1.x checkpoint tree), the two snapshot constants of
  `prompt_judge.py` (ADR-40) and the data lists of `automation_coverage.py`; fixtures and artifact lists re-based; the judge totals follow the transition set from Story 1.14; Story: 1.14, 1.15, 6.4, 6.5
- **`tests/test_source_reader.py` and the reader block of `skills/AI-AGENT-GUIDE.md`**: Class: KEEP the contract, extend; Final state: one reader block, now over every plugin module and contract file (ADR-36); the test is rebased with the guide; Story: 5.4
- **Redaction trio**: Class: KEEP, relocate; Final state: moved `tests/` to `scripts/`; `redact()` added as an alias of `redact_text`; Story: 1.4
- **`devops.py`**: Class: ADAPT; Final state: machinery kept and imported by `devops_k8s.py`; unchanged until Story 6.3, which replaces the engine allowlists, keeps `plan` as an offline Pulumi validation without any credential and removes the preview grant; the guarded routes are the new `devops_k8s.py` (ADR-39); Story: 1.13, 2.6, 6.3
- **`scenarios.json`, `test_runtime*.py`, `test_runtime_preview.py`**: Class: REPLACE; Final state: k8s catalog; allowlist tests; Story: 6.1, 6.3
- **`docs/preview-authorization.md`**: Class: REPLACE; Final state: `docs/gitops-write-path.md`; Story: 4.4, 7.1
- **JSON profile `.claude/devops-sdlc.json`**: Class: REPLACE; Final state: YAML v2 with lossless migration; Story: 1.5, 1.6, 5.9
- **`docs/profile-schema.md`**: Class: REPLACE at the cutover; Final state: the v2 schema is written to `docs/profile-schema-v2.md` (Story 1.5) and moved over the 0.1.0 document together with the rewritten setup command (Story 5.9); the 0.1.0 setup flow keeps its schema until then (ADR-39); Story: 1.5, 5.9
- **Commands (8)**: Class: ADAPT or REPLACE; Final state: `do-sdlc-qa` replaced, others adapted; Story: 5.9 to 5.18
- **Agents (7)**: Class: 3 removed, 4 adapted, 6 new (the QA tester moves to Opus); Final state: the roster above; Story: 5.5 to 5.8, 5.18, 7.1
- **Skills (14 + 2 guides)**: Class: 4 removed (`infrastructure-quality`, `delivery-and-rollback`, `state-migration`, `terraform-terraspace`), 10 kept or adapted, 10 new; Final state: the library above; Story: 4.1 to 4.5 (new), 5.1 to 5.4 (adapted and guides), 7.1

Cutover (ADR-25): Epics 1 to 4 are additive and form one cumulative 0.1.x line whose epic ends are release points that are verification checkpoints without tag or version bump (ADR-42): they add scripts, tests, a contract and ten new skills under new names, leave the 0.1.0 flow working (old commands, agents and skills untouched, the JSON profile still read) and change no
existing skill, so Epic 4 is purely additive. The retained suites that pin 0.1.0 totals (`test_prompt_contracts.py` 8, 7 and 14 plus the contract strings and the guide inventory, `prompt_judge.py` 31 artifacts) would fail as soon as Story 4.1 adds a skill, so Story 1.14 first makes them measure the 0.1.0 set read at the base ref (ADR-37); Stories 6.2 and 6.5 rebase them on the
final set. Epic 5 is the cutover epic: Stories 5.1 to 5.4 rewrite skills in place that the 0.1.0 commands and agents load (`bmad-autonomous-planning`, `python-pulumi`, `observability`, the operational skills, the meta-guides) and Stories 5.5 to 5.18 swap the agents and commands; the epic is scheduled only after every story of Epics 1 to 4 is done, and it is released once, at
its end. Epic 6 removes the code that only the old flow used; Epic 7 deletes the retired components and releases 0.2.0. `tests/test_release_points.py` (run with `RELEASE_POINT=1` and `RELEASE_EPIC=<n>`, the epic whose end is checked) proves at the end of Epic 4 (the additive set), of Epic 5 (the cutover) and at release that no 0.1.0 command or agent references changed or
missing skill content. Three more rules keep the end of each additive epic releasable: the retained agent CLI's whole-corpus cap is raised and measured at every release point (ADR-38, Story 1.15); the path-specific assertions of the retained `test_prompt_contracts.py` follow the component state (ADR-37, Story 1.17); and the 0.1.0 `devops.py`, `docs/profile-schema.md` and setup
command stay byte-identical until Epics 5 and 6, with the new routes in `devops_k8s.py` and the v2 schema in `docs/profile-schema-v2.md` (ADR-39), so the four-file 0.1.0 reader never verifies a file that imports an unverified module. Existing users run `/do-sdlc-setup` once; it migrates the profile and reports every dropped value.

## Degrade Matrix

- **D1**: Condition: `gh` unreachable; Behavior: state restored from the cache copy, comments retried at the next stage; Outcome: `SUCCESS` only if posting succeeds before the end, else `ESCALATED` (a record must be posted)
- **D2**: Condition: no container engine; Behavior: R1 to R3 and RS `not run (no container engine)`; Outcome: `ESCALATED`
- **D3**: Condition: a static tool missing; Behavior: that gate `not run (tool missing)`; Outcome: `ESCALATED` when required
- **D4**: Condition: bootstrap-infrastructure #307 unreadable; Behavior: no re-scope comment posted for #307, `degrade_notes` entry, nothing guessed; Outcome: `ESCALATED` for the run that executes Story 7.4 (brief K12 needs 2 of 2 comments), `owner` the maintainer who can grant access, K12 met by a follow-up run; `SUCCESS` with the note for any other run
- **D5**: Condition: the flag relay or the cluster is unreachable for a live flag check; Behavior: the live check is `not run (capability absent)`, the flag plan stays in the bundle, the offline `flag_files.py` checks still run; Outcome: `ESCALATED` if the task needs a live flag evaluation
- **D6**: Condition: reviewer crash or timeout; Behavior: gate status `failure`; Outcome: `ESCALATED` after counter C
- **D7**: Condition: `updated_at` conflict twice; Behavior: local ledger wins, note recorded; Outcome: continue
- **D8**: Condition: protected file needs editing; Behavior: stop; Outcome: `ESCALATED`, owner maintainer
- **D9**: Condition: unsupported YAML construct in rendered manifests; Behavior: `not run (unsupported input)`; Outcome: `ESCALATED` when required
- **D10**: Condition: `fetch` of the default branch fails; Behavior: last fetched ref used, note recorded; Outcome: continue
- **D11**: Condition: Ralph circuit breaker open; Behavior: `BLOCKED_STAGE: implement`; Outcome: `ESCALATED`
- **D12**: Condition: wall clock above 4 hours; Behavior: timeout; Outcome: `ESCALATED`, stage named
- **D13**: Condition: bootstrap mode requested but forbidden (stack available, `make.stack_test` mapped, expired, repository not listed, other gate waived, approval missing); Behavior: R3 stays required, `not run (capability absent)` or the real result; Outcome: `ESCALATED`
- **D14**: Condition: post-merge verification fails (Argo CD not Synced and Healthy, Rollout not Healthy, recording rule breached); Behavior: counter P up to 3; Outcome: `ESCALATED`, owner maintainer
- **D15**: Condition: an agent PR has a red or missing required status (the gate or the static gates), no bundle for it, or statuses still pending after the W budget; Behavior: the agent PR stays draft, counters A, C and W; Outcome: `ESCALATED` at exhaustion
- **D16**: Condition: the service PR is ready with both statuses `success` but the merge, the release PR and the promotion are pending, or the merge is not observed within the W budget; Behavior: degrade notes `handoff: service PR <link> ready; the release PR and the promotion to prod are owned by the org GitHub App; not performed by this worker` and, when enabled,
  `post-merge verification not run: pending merge, owned by the team lead`; Outcome: `SUCCESS` (a healthy hand-off is never escalated)
- **D17**: Condition: preflight fails: the main or rehearsal context can write, or the repository rulesets leave a bypass actor other than the org GitHub App, or the agent identity can bypass them; Behavior: no PR is opened and no cluster read is performed; Outcome: `ESCALATED`, owner the maintainer who administers the cluster or the repository

## Release and Versioning

`plugin.json` version `0.2.0`; keywords include `kubernetes`, `helm`, `argocd`, `argo-rollouts`, `go-feature-flag`, `k3d`, `tilt`, `gitops`, `bmad`, `sdlc`; the description leads with Kubernetes and GitOps and names Pulumi as the only IaC tool. The marketplace entry matches. Rollback of the release is a revert of the merge commit; installed users keep 0.1.0 until they update.
The `sdlc-team-lead` plugin reads `contract_version` and the result record `schema_version`.

## Core Architectural Decisions (ADRs)

Each ADR: decision, reason, alternatives rejected.

- **1**: Decision: Keep plugin name `devops-sdlc` and command prefix `do-sdlc`, version 0.2.0 (A3); Reason: renaming breaks installed users for a cosmetic gain; Alternatives rejected: rename to `k8s-sdlc`; a second plugin next to the old one
- **2**: Decision: Every new script is a stdlib python3 module named `*.py` (AM-1); Reason: the repository gates (coverage, ruff, ty, bandit, xenon) measure `.py` files only; 0.1.0 is already python3; NFR-13 forbids new runtime dependencies; Alternatives rejected: shell scripts as in the sibling plugins (no coverage gate, no complexity gate); extensionless executables
  (unmeasured); a compiled binary
- **3**: Decision: A restricted YAML subset implemented in `miniyaml.py`; Reason: profiles, the contract and rendered manifests need YAML; PyYAML is not guaranteed on user machines and NFR-13 forbids it; Alternatives rejected: PyYAML (runtime dependency); keep the JSON profile (siblings use YAML, A3); shelling out to `yq` (a tool dependency)
- **4**: Decision: `unittest` instead of pytest (AM-2); Reason: the CI step is `unittest discover`; no new dependency; Alternatives rejected: pytest
- **5**: Decision: The result record is a marker comment with a JSON fence, keyed by head SHA; Reason: readable by humans and by the team lead without an API beyond issue comments (A5); idempotent; Alternatives rejected: a GitHub Check Run (needs App credentials); labels only (no payload); a file in the repository (needs a commit)
- **6**: Decision: The local ledger stays the counter authority, mirrored into the state comment (A2); Reason: reuses tested machinery, survives `gh` outages, gives the team lead one format; Alternatives rejected: the comment as authority (race-prone, lost on outage)
- **7**: Decision: Scale is computed by `scale_select.py` from seven signals and profile globs; Reason: measurable and reproducible; a human label can only raise; Alternatives rejected: model judgement; a fixed scale per repository; PRD size alone
- **8**: Decision: Writes toward test and prod only through git: pull requests on service repositories and on the platform repository, with `deploy/chart/release.yaml`, the kill PRs and the `deploy/prod` ref owned by the org GitHub App; agents hold read-only kubeconfigs; `allowlist.py` allows only an explicit read set against non-local and unknown contexts (everything unlisted
  is refused, fail closed), applies subcommand rules to `gh` and `git` (no `pr merge`, no merge API, no ruleset write, no workflow dispatch, no push to a default branch or to `deploy/prod`), `devops_k8s.py exec` runs make with an isolated k3d-only kubeconfig, and `devops_k8s.py preflight` proves the credentials are read-only and that the repository rulesets leave no bypass to
  the agent; Reason: a single auditable write path; a deny list fails open on any verb it forgot (`kubectl autoscale`, `helm test`, the Rollouts plugin), so the positive read set is the control and the deny table is its test matrix; defence in depth with RBAC, the rulesets and host deny rules; Alternatives rejected: RBAC alone (a prompt cannot see it); a deny list of write
  verbs (fails open); allowing `helm upgrade` in test (breaks parity with prod); break-glass for agents; trusting the operator's current kube context
- **9**: Decision: Argo Rollouts canary with replica-ratio steps for services behind the gateway and the Rollouts Gateway API plugin only for edge-routed sites; the edge is agentgateway first, Traefik as the fallback (org ADR-5); fallback of the plugin is the basic canary; Reason: ingress-nginx is retired; the replica-ratio canary needs no traffic router and keeps the gateway
  out of the rollout path; Alternatives rejected: ingress-nginx; Envoy Gateway as the first choice (only if both edge candidates fail); Istio (heavier)
- **10**: Decision: Sealed Secrets with a bring-your-own fixed sealing key (auto-renew off), sealed output inside the signed chart; Reason: no cloud secret service is used; sealed output is safe in git and travels with the signed chart; a fixed key keeps a cluster rebuild from orphaning the sealed files (org ADR-12); Alternatives rejected: External Secrets with OpenBao; SOPS; a
  cloud secret manager
- **11**: Decision: sigstore policy-controller (`ClusterImagePolicy`, warn in P1, enforce from P2) plus Kubernetes ValidatingAdmissionPolicy (CEL) for pod, Secret and topic-name rules; a Kyverno resource is blocking; Reason: one admission set with no extra engine; the same policy files serve CI (`policy-tester`, `kubeconform`) and the cluster (A9; org ADR-11); Alternatives
  rejected: Kyverno; OPA Gatekeeper; conftest only for Kubernetes files
- **12**: Decision: GO Feature Flag relay proxy with OpenFeature SDKs in applications; definitions in `deploy/flags/<env>.yaml` changed only by pull request, code default off, experiment block and the kill shape of org FR-45; Reason: open source (MIT), stateless, no database and no UI; a flag change is a reviewed PR that takes effect within minutes without a deploy; the kill
  shape sets the default to the control variant because a disabled flag serves the code default (org ADR-14, ADR-39); Alternatives rejected: GrowthBook (a database and an API write path); flagd; Unleash; hand-rolled flags
- **13**: Decision: Argo Rollouts canary with `AnalysisTemplates` `error-rate`, `latency-p95`, `restarts` and a minimum-traffic condition, reading the three recording rules; Reason: automatic abort to the stable ReplicaSet on a failed AnalysisRun; no data is inconclusive; Alternatives rejected: Flagger (a second concept); manual canary
- **14**: Decision: Argo CD core mode with an ApplicationSet matrix of an SCM generator and a git files generator over `deploy/chart/release.yaml` (`main` for test, `deploy/prod` for prod); promotion by the release PR that the org GitHub App merges and by the `deploy/prod` ref that the App fast-forwards after soak, e2e and no open hold; the agent never writes a release file or
  a ref (ADR-34); Reason: git is the only write path, the release file has one writer, and prod runs the exact commit that ran in test (org ADR-8, ADR-9); Alternatives rejected: per-environment digest-copy PRs (two writes per release); Argo CD Image Updater write-back (commits without PR checks); push-based deploys; the agent also writing release files
- **15**: Decision: GHCR by digest, dual cosign signing (keyless through GitHub OIDC and a key), SBOM and provenance, the chart signed and published as an OCI artifact; Reason: verified at admission by the policy-controller (org ADR-25); Alternatives rejected: tags without digest
- **16**: Decision: k3d and Tilt with the same OCI charts and `values-local.yaml`; Reason: parity (NFR-11); live UI; multi-repo; Alternatives rejected: kind; Skaffold; docker compose
- **17**: Decision: One library chart `vilna-service` with thin per-service charts; Reason: one place for the zero-downtime baseline; blast radius handled by rendering every consumer in CI and canary chart upgrades; Alternatives rejected: copy a generic chart per service; Kustomize only
- **18**: Decision: Pulumi (Python) is the only infrastructure-as-code tool: the Contabo provider through the Terraform bridge, the Cloudflare and GitHub providers, state in Pulumi Cloud Free; one pipeline goes from empty accounts to a serving cluster and a second run changes nothing; the plugin drives no other IaC engine; Reason: the owner decided it on 2026-12-05; one engine
  removes the dual-engine skill and profile surface; the second-run check proves idempotence (NFR-21; org 3.2); Alternatives rejected: Terraform or Terraspace for the hosting layer; supporting two engines; a Terraform state migration (the accounts are empty, ADR-44)
- **19**: Decision: Data and messaging in the cluster: CloudNativePG `pg` on PostgreSQL 19 (PgBouncer pooler in transaction mode, pgBackRest backups to R2), Kafka as a plain StatefulSet without an operator, Valkey, SMTP DSN for mail; the application changes belong to service repositories; Reason: the owner's data-store decision; no managed database, no operator beyond
  CloudNativePG (org ADR-2, ADR-3, ADR-6, ADR-7); Alternatives rejected: managed services; a Kafka operator; MongoDB or its emulations
- **20**: Decision: VictoriaMetrics, vmalert, Alertmanager, VictoriaLogs, Vector, alert-bridge and Perses dashboards as code, with short retention; Reason: in-cluster only, small memory budget (org ADR-13, ADR-31); Alternatives rejected: kube-prometheus-stack with Loki and Tempo; a hosted observability service; Grafana as the required UI
- **21**: Decision: QA runs on an ephemeral k3d cluster and a fixture probe workload; never against test or prod; Reason: agents are read-only there; dry-run needs controllable traffic; Alternatives rejected: analysis against the test namespaces (write needed)
- **22**: Decision: The FR/NFR gate is `fr_nfr_gate.py` using `agent_cli.py` isolated sessions (AM-1); Reason: the logic is testable at 100% line coverage; same status context and last line as the siblings; Alternatives rejected: a shell port (no coverage gate); an in-session review
- **23**: Decision: Model routing in agent frontmatter and in profile keys for launched sessions: Sonnet for planning, implementation, fixing and comment resolution (all implementation and worker roles); Opus only for orchestration, QA, the FR/NFR gate and review; `models.review` and `models.judge` (Opus) for the gate and the judge, `models.plan` and `models.implement` (Sonnet)
  for bmalph planning and Ralph sessions, each validated by pattern in `validate_profile.py` and refused again where the session starts; Reason: the binding requirement; Ralph sessions are not the `platform-implementer` agent and would inherit the host default, which can be Opus; Alternatives rejected: Opus everywhere; Sonnet everywhere; frontmatter only (does not reach Ralph)
- **24**: Decision: Outward vocabulary `SUCCESS` and `ESCALATED`; ledger states stay internal (A4); Reason: one format for the team lead across workers; Alternatives rejected: keep four statuses outward
- **25**: Decision: Staged cutover: additive epics (Epics 1 to 4, each ending on a release point), one cutover epic (Epic 5: Stories 5.1 to 5.4 rewrite the skills the 0.1.0 commands load, Stories 5.5 to 5.18 swap agents and commands, released once at its end), then retirement; Reason: the plugin stays releasable at the end of every epic; skill rewrites that the 0.1.0 commands
  load cannot be released before the commands change, so they sit in the cutover epic and Epic 4 stays purely additive; Alternatives rejected: a big-bang branch; skill rewrites inside the additive skill epic (Epic 4 would not be releasable)
- **26**: Decision: `hosting_scope.py` is authoritative; `hosting-scope.rego` is generated and a test pins it; Reason: CI cannot assume conftest; consumer repositories still get a conftest policy; Alternatives rejected: rego only
- **27**: Decision: A GET-only `observe.py` and an offline `flag_files.py` instead of raw `curl` or a flag API client; Reason: the allowlist can state exactly what is permitted; tokens never print; flag changes are reviewed pull requests, so no flag service credential exists to guard; Alternatives rejected: `curl` on the allowlist; `kubectl port-forward` to VictoriaMetrics
  (denied for non-local contexts); a flag API client with a scoped key
- **28**: Decision: Redaction trio moves from `tests/` to `scripts/` (AM-6); Reason: runtime posting needs it; it is already tested; Alternatives rejected: import across directories; duplicate the code
- **29**: Decision: The result record is a worker-neutral core plus `extensions.<worker>`; the canonical core schema is `schemas/sdlc-result-record.schema.json` at the marketplace root, vendored byte-identically here; the marketplace-level artifact wins if it exists; Reason: the team lead reads one record from php, rust, react and devops workers; `worker` was fixed to this
  plugin and devops-only keys were required; Alternatives rejected: keep one flat devops schema (other workers cannot validate it); one schema per worker (the team lead needs a union); the schema only inside this plugin (not referenceable by siblings)
- **30**: Decision: Image and Secret rules are per environment: test and prod require GHCR digests and no Secret data, local allows the profile local-registry pattern and labelled development Secrets; chart reference and chart digest identical everywhere; Reason: Tilt builds local images with tags, so a uniform digest rule makes G8 and QA unreachable; parity is a chart
  property; Alternatives rejected: one rule for all environments (local can never pass); skip G8 locally (loses the chart-parity check); push local images to GHCR (needs credentials and breaks offline work)
- **31**: Decision: Bootstrap mode: a protected, maintainer-approved, expiring profile entry waives gate R3 only, for named repositories, until the stack is available; recorded in the record and in `degrade_notes`; Reason: `quality.required_gates` is tighten-only and R3 needs the local whole-product stack of org epic E10 (P2), so the plugin could not deliver its own stack;
  Alternatives rejected: drop R3 from the defaults (loosens every repository); a waiver label alone (no expiry, no record); run the stack epic outside the plugin
- **32**: Decision: Every repository the plugin governs, the platform repository included, requires the FR/NFR status and the static gates on every agent-opened PR; App-authored release and kill PRs carry the org's own required checks and shape checks, and the plugin neither opens nor edits them (ownership and wait rules in ADR-34); the agent's PR is a draft until both statuses
  are green; Reason: the write path to test and prod must pass the mandatory gate; App-authored PRs are machine-shaped and already guarded by the org rulesets; Alternatives rejected: trust the App's own checks for agent PRs; gate only some repositories
- **33**: Decision: Flag ladder rules are checked offline by `flag_files.py ladder`: step order, spacing of at least `rollout.soak_seconds`, and a vmalert guardrail rule in the chart for each of the three contract recording rules and each profile `rollout.business_guardrails` entry, with thresholds no looser than the profile; the live guardrails run in the platform on the
  exposed cohort and a breach makes alert-bridge dispatch `flag-kill.yml` (org FR-53, FR-98); the plugin holds no flag credential and sends no ladder step; Reason: the guardrails must be observable code in the repository, and the org platform already enforces them at runtime; a worker that pushed ladder steps itself would be a second write path; Alternatives rejected: a
  worker-side ladder client with computed guardrails (a second write path and a credential); skill text only; a hand-written evidence file
- **34**: Decision: One owner per release-path artifact: the org GitHub App owns `release.yaml`, the kill PRs and the `deploy/prod` ref, the agent owns code, chart content, flag files and platform code and never a release file; `contract_check.py lint-deploy-diff` enforces the split; the agent never waits for the release PR, a hand-off with the merge pending ends `SUCCESS` with
  a degrade note, and counter W is 6 polls at 600 seconds; Reason: two writers on the release file would race on the only write path; a healthy run must not end `ESCALATED` because the App or a human has not merged yet; Alternatives rejected: the agent also writes release files (two writers); the agent waits for merges (healthy runs escalate); a Check Run instead of a status
- **36**: Decision: Keep the 0.1.0 trust contract for every helper: each call runs as `"$TRUSTED_PYTHON" -I` with a host-approved absolute interpreter outside the checkout and no `PATH` fallback; the one hash-verified reader block of `skills/AI-AGENT-GUIDE.md` is extended from four files to every plugin Python module and contract file: it takes the plugin root and a host-held
  hash list outside the checkout (`TRUST_HASHES_FILE`, lines `<sha256>  <relative path>`, fixed before any candidate file is read) covering `.claude-plugin/plugin.json`, every `scripts/*.py` and every file of `contract/` (and, by AM-68, the review gate checker), requires the listed set to equal the files on disk (an unlisted module or contract file is BLOCKED), checks every hash before it returns any text and keeps
  the symlink, `O_NOFOLLOW` and size rules (limit raised to 8,000,000 bytes); commands and agents link to the block and never repeat it, and `test_source_reader.py` is rebased on it in Story 5.4; until then the four-file 0.1.0 reader stays in force and no file it verifies imports a new module, because the new routes live in `devops_k8s.py` (ADR-39); Reason: `devops-sdlc` holds
  kubeconfig contexts and the GitOps write paths, so its blast radius is larger than that of the sibling plugins; a bare `python3` from `PATH` or an unverified module would let a candidate checkout run code next to those credentials; 0.1.0 already implements and tests the contract, so keeping it costs one extension; Alternatives rejected: bare `python3` from `PATH`
  (candidate-controlled; the first draft of this bundle); keep the four-file reader (leaves 22 new modules and the contract unverified); verify by commit SHA alone (needs git and network trust, unavailable in Codex hosts); the sibling-plugin convention (a smaller blast radius there, not here); move the reader extension into Epic 1 (changes the reader interface that the 0.1.0
  commands call, so Epics 1 to 4 would stop leaving the 0.1.0 flow working at the first release point)
- **37**: Decision: The retained suites that pin 0.1.0 totals read the 0.1.0 component set from the base ref (`git ls-tree` of `RELEASE_BASE`, A10 of `epics.md`) through `tests/component_state.py` and a declared `tests/component_manifest.json` (the allowed new components with their story and epic, and the seven retiring components until Story 7.1); shared-contract strings are
  asserted on components unchanged since the base, counts and the artifact total follow the set, the guide inventory is exact only once a guide differs from the base (Story 5.4), and `RELEASE_EPIC` makes a release point require every manifest component of that epic or earlier; the path-specific assertions of `test_prompt_contracts.py` (the needle checks on
  `commands/do-sdlc-qa.md`, `agents/qa-infrastructure-tester.md` and `skills/terraform-terraspace/SKILL.md`, the ban of `ESCALATED` in `agents/*.md`, the by-path reads of `commands/do-sdlc.md` and `terraform-terraspace`) read the working tree only for `unchanged` components and the blob at the base ref otherwise, and the `ESCALATED` ban covers only unchanged agents, because the
  new vocabulary is `SUCCESS` and `ESCALATED` (Story 1.17); the base ref must resolve in CI (ADR-41); Reason: Epic 4 adds skills and Epic 5 adds agents and rewrites commands long before Stories 6.1, 6.2 and 6.5 rebase the suites, so V1 would fail from Story 4.1 on; the manifest is written once (Story 1.14), so no later story edits a shared file and waves stay parallel;
  Alternatives rejected: have every later story edit counts and artifact lists (a shared-file chain through 15 stories and a lost parallel wave); delete the retained checks until Epic 6 (no regression guard for 0.1.0 components in between); skip when the base ref is missing (fails open)
- **38**: Decision: The retained agent CLI keeps one whole-corpus cap, `MAX_CONTEXT`, and Story 1.15 raises it from 330,000 to 600,000 bytes, a budget derived from the 0.1.0 measurement (326,104 bytes over 31 components) plus ten new skills of at most 12,500 bytes, six new agents of at most 8,500 bytes and growth of at most 25 percent of the 0.1.0 corpus (a corpus peak of
  583,630 bytes: 326,104 + 125,000 + 51,000 + 81,526) plus an 8,000-byte allowance for the composed request and overhead (the cap also bounds every composed prompt; the largest 0.1.0 scenario prompt leaves 3 bytes), rounded up; `component_state.py check` measures the corpus with `agent_cli.read_plugin_components` and enforces a ceiling per release point (epics 1 to 4, one
  cumulative additive line: 326,104 while no Epic 4 skill is on disk and 460,000 once any is, ADR-42; epics 5 and 6: 592,000; epic 7: 530,000, the corpus ceiling minus the 65,635 bytes of the seven retired components as the loader counts them (55,983 for the three agents and three skills plus 9,652 for `skills/terraform-terraspace/SKILL.md` with its chunk header), 526,365,
  rounded up), Story 7.5 re-checks it, and the change is one constant plus the three literals that pin the old cap in retained tests, both allowed FR-35 change classes; Reason: `read_plugin_components` raises once commands, agents and skills together exceed the cap; 0.1.0 leaves 3,896 bytes, so Story 4.1 would break V1 and the final set (40 components, 47 until Story 7.1)
  cannot fit; `fr_nfr_gate.py` and `behavior_judge.py` pass the plugin root to `plugin_context`, so an over-cap corpus would also disable the mandatory gate and the judges; Alternatives rejected: per-session component selection in `plugin_context` (new code and tests in a retained module, changes what the judges see; the recorded fallback if the measured peak exceeds 600,000);
  shrinking the prompts to fit 330,000 (the final set holds 16 more components); a smaller plugin root for the judges (they must read the real plugin); removing the cap (it guards against an oversized evaluation prompt); raising the cap without a per-release-point check (the failure would show only at the next judge run)
- **39**: Decision: The additive epics leave every file that the 0.1.0 commands run or link byte-identical, except the one constant of `scripts/agent_cli.py` (Story 1.15), which is one of the four files that the 0.1.0 reader hash-verifies, so a host that installs a 0.1.x checkpoint tree records a new `AGENT_CLI_SHA256` from Story 1.15 on and the commit message of Story 1.15
  says so (the checkpoints do not touch the version or the manifest of `plugin.json`, so its `MANIFEST_SHA256` stays valid, ADR-42): the new routes (`generate-profile`, `tool`, `exec`, `preflight`) live in the new entry script `scripts/devops_k8s.py`, which no 0.1.0 command calls and which imports the verified `devops.py` machinery, `discovery.py`, `allowlist.py` and
  `redaction.py`; `devops.py` is edited only by Story 6.3; the v2 profile schema is written to `docs/profile-schema-v2.md` and Story 5.9 moves it over `docs/profile-schema.md` together with the rewritten setup command; `git diff --quiet` against the base ref is part of the verification of Stories 1.5, 1.13 and 2.6; Reason: the 0.1.0 reader verifies only `plugin.json`,
  `devops.py`, `agent_cli.py` and `automation_coverage.py` until Story 5.4, so a `devops.py` that imported `discovery.py` or `allowlist.py` would run unverified sibling code from the candidate checkout at every 0.1.x release point (the gap ADR-36 rejects); the retained `test_runtime*.py` and `test_entrypoints.py` and the 0.1.0 setup command pin the `devops.py discover` output
  and the JSON schema document; Alternatives rejected: edit `devops.py` in Epics 1 and 2 (unverified imports at the release points); vendor the new logic into `devops.py` (duplicates `allowlist.py` and `discovery.py` and breaks their module tests); move the reader extension into Epic 1 (changes the interface of the reader that the 0.1.0 commands call, so the 0.1.0 flow stops
  working at the first release point); change the `discover` output and call it additive (breaks the retained tests and the 0.1.0 setup step)
- **40**: Decision: The retained prompt judge keeps its whole-tree snapshot and its symlink rule, and Story 1.14 raises exactly its two bounds: `MAX_SNAPSHOT_BYTES` from 2,000,000 to 4,500,000 and `MAX_FILES` from 500 to 600, a budget derived from the planned final tree (3,426,620 bytes in 448 files: the 0.1.0 tree of 950,094 bytes in 72 files, 23 new scripts at about 33,000
  bytes, 33 test modules at about 30,000, 24 committed fixture trees at about 12,500 bytes and 12 files, ten skills, six agents, 25 percent corpus growth and 170,000 bytes of documents and contract files) plus 30 percent headroom (4,454,606 bytes and 582 files, rounded up); `component_state.py check` measures bytes, files and symlinks with `prompt_judge.plugin_snapshot` at
  every release point (Story 1.15) and Story 7.5 re-checks it; size-boundary, symlink and shallow-clone fixtures (the ceiling trees, the prompt-contract trees, the git fixtures, the symlink cases of the allowlist and reader tests) are generated in temporary directories at test time and never committed; raising the two constants is an allowed FR-35 change class; Reason:
  `plugin_snapshot` walks every file under the plugin root and raises `Plugin inputs exceed assessment bounds.` above either bound; the retained `test_default_inventory_is_exactly_31_in_repository` and the live judge of Story 7.5 snapshot the real plugin, the 0.1.0 tree uses 950,094 of 2,000,000 bytes, and the bundle adds scripts, test modules, fixtures, skills, agents and
  documents that exceed the remaining 1.05 MB, so V1 would fail partway through Epics 1 to 3 and the mandatory judge could not run at release; the sibling plugin `rust-backend-sdlc` already measures 3,877,910 bytes in 331 files; Alternatives rejected: make `plugin_snapshot` skip `tests/fixtures` (changes what the judge sees and needs its own tests; the recorded fallback if the
  measured tree exceeds the budget, under a new ADR and story); commit the boundary fixtures at real size (they alone would use up the budget by Story 1.15); remove the bounds (they guard the judge against an oversized evaluation input); raise the bounds without a per-release-point check (the failure would show only at the judge run)
- **41**: Decision: The `runtime` job of `.github/workflows/devops-quality.yml` checks out with `fetch-depth: 0` (Story 1.14; Story 7.3 keeps it), a workflow-text test asserts it and a shallow-clone fixture test asserts the fail-closed message of `component_state.py` when neither `RELEASE_BASE` nor commit `41858fd` resolves; Reason: `component_state.py` reads the 0.1.0 set with
  `git ls-tree` at `RELEASE_BASE` from Story 1.14 on; the tag `devops-sdlc-v0.1.0` is never pushed by Ralph (A10) and `actions/checkout` without `fetch-depth` makes a depth-1 clone of the pull-request merge commit in which neither the tag nor the commit resolves, so the suites that read the base ref, and with them the finish-pr rule `CI green on head`, would fail in the DevOps
  runtime job on every pull request until release, while the local full clone hides it; Alternatives rejected: an explicit `git fetch --no-tags origin 41858fd` step (works only while that commit stays reachable and adds a second place that names the ref); skip the base-ref suites when the ref is missing (fails open, rejected by A10); push the tag from CI (Ralph and CI never publish tags, A10)
- **42** (amended by the delta bundle: the rank order of `check --epic n` is 1, 2, 3, 4, 8, 5, 6, 7, delta ADR-42 note and Story 8.2): Decision: Epics 1 to 4 form one cumulative 0.1.x line: the Wave Plan runs the Epic 4 skill stories (4.1 in W5, 4.3 in W6, 4.4 and 4.5 in W7) before Epics 2 and 3 end (W6, W11), so `component_state.py check --epic <n>` for n from 1 to 4 requires
  the components of epics up to n, tolerates every component of an additive epic (1 to 4, and 8) already on disk, exits 1 for a
  component of an epic of higher rank (5, 6 or 7), and applies the corpus ceiling of the highest additive epic present (326,104 until the first Epic 4 skill exists, then 460,000, then 746,000 once any Epic 8 deliverable is on disk, delta ADR-46);
  the end of each of Epics 1 to 4 is a release point that is a verification checkpoint with no tag and no version bump (`plugin.json` stays `0.1.0`, so the `MANIFEST_SHA256` of the 0.1.0 reader stays valid and the
  `ci.yml` tag gate is not triggered; a tag with a version bump and a new manifest hash is a maintainer step outside Ralph's stories, A10; Story 7.3 owns the version change); the readiness audit runs the exact `check --epic <n>` at the last wave of each epic; Reason: the earlier rule (a later-epic component makes `check` exit 1, ceiling 326,104 for epics 1 to 3) contradicted
  the schedule: at W5 (end of Epic 1), W6 (end of Epic 2) and W11 (end of Epic 3) Epic 4 skills are already on disk and the corpus is 351,104 to 426,104, so the check would exit 1 at three claimed release points; no story owned the `plugin.json` bump that a published 0.1.x would need; Alternatives rejected: (a) make Epic 4 depend on the ends of Epics 1 to 3 (serializes the
  plan, Epic 4 starts in W12 and the wave count grows, with no safety gain because the Epic 4 skills touch no file of Epics 1 to 3); (c) claim only the end of Epic 4 as the first 0.1.x release point (drops the checkpoints of Epics 1 to 3 that detect corpus and snapshot regressions early); a version bump per checkpoint (needs a story that edits `plugin.json` and a new
  `MANIFEST_SHA256` and hash record in an additive epic, against ADR-39)
- **43**: Decision: Hosting follows the org platform plan: one k3s cluster on three Contabo Cloud VPS 8 nodes with embedded etcd plus a rehearsal node in a second region, test and prod as per-service namespaces of that cluster (the `-test` suffix), Cloudflare Free with Tunnel, Access and R2, a hard cap of $125 a month including VAT at 20 percent; the plugin encodes this in
  `hosting_scope.py`, the `cost-optimization` and `python-pulumi` skills and the scale signal S4, and neither installs nor changes it; Reason: the owner decided it on 2026-12-05 and 2026-12-12; a worker that proposed resources outside the plan would break the cap (org ADR-41, ADR-42, ADR-43); Alternatives rejected: AWS compute or EKS; separate clusters for test and prod; a plan
  that ignores the cap
- **44**: Decision: Greenfield: the AWS test and prod accounts were emptied on 2026-12-11, so the plugin drives no data migration, no AWS fallback, no cutover and no decommission; the skills `terraform-terraspace` and `state-migration` are removed in Epic 7 and the profile migration reports every 0.1.0 target of kind terraform or terraspace instead of carrying it; Reason:
  nothing remains to migrate or tear down, and keeping the skills would keep a second IaC surface alive; Alternatives rejected: keep `terraform-terraspace` as a maintain-only skill; a path for Terraform state; an AWS fallback
- **45**: Decision: The owner principles of 2026-12-08 become checks: GitHub CI first (QA reads the CI result of the head SHA before it repeats a gate); shadow e2e on canary pods (a shadow canary route with a shadow token and no write outside the shadow cohort, a lens row of the reviewers and exercised by gate R3); A/B testing (the experiment block and the kill shape checked by
  `flag_files.py`, and a canary-versus-stable analysis by `pod-template-hash`); QA agents (the QA hooks of the platform, with findings recorded as issues); fast static sites (the static-site chart profile on static-web-server with immutable hashed assets, a short HTML TTL and `no-store` for shadow responses); Reason: the owner decided them (org ADR-37 to ADR-40, ADR-15,
  ADR-43); a rule that lives only in skill text is not checked; Alternatives rejected: skill text only; a separate experiment plugin
- **61**: Decision: The shared review gate (`docs/superpowers/specs/2026-12-20-review-gate-design.md`) is a finish prerequisite of this plugin: six synced `gate-*-reviewer` agents, the synced `skills/review-gate/SKILL.md`, `references/record-format.md` and `scripts/review_gate_check.py`, and one plugin-owned `references/plugin-lenses.md` whose `## Checker command` is `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/skills/review-gate/scripts/review_gate_check.py"`; the checker is inside the hash-verified set (AM-68); all six gate reviewers and the orchestrator run on opus and fixes on sonnet (AM-69); the record (`plugin` `devops-sdlc`, `target`, `round`, a `mode` per reviewer, a counts-only security summary) is written by `do-sdlc-finish-pr` and `do-sdlc-review-gate` and read by `do-sdlc` and `sdlc-orchestrator`; rounds are five per target, equal to the record `round` and to the `attempts.json` key `review-gate`, never reset by a new head and never a sixth; Reason: one pass bar for every plugin, and a checker that the trusted interpreter runs must be verified like every other script it runs (ADR-36); Alternatives rejected: a bare `python3` for the checker (candidate-controlled, breaks ADR-36); leaving the checker outside the hashed set (the verified reader would not cover code that runs next to the kubeconfig contexts); a `Write` tool for the orchestrator (the lead edits no file); a second round counter beside `attempts.json`

## Risks

| Id  | Risk                                                                                    | Mitigation                                                                                                                                                                                                                             |
| --- | --------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| R1  | `miniyaml.py` cannot read some rendered manifest                                        | rejected constructs are `not run (unsupported input)` and escalate; the corpus test uses output of the pinned chart tools; the fixtures job renders real charts                                                                        |
| R2  | 100% coverage on 36 modules is expensive                                                | pure cores and injected runners; every story ships its tests; the gate is per story                                                                                                                                                    |
| R3  | The redaction relocation changes import paths                                           | Story 1.4 keeps module names and updates tests in the same commit                                                                                                                                                                      |
| R4  | The GO Feature Flag providers differ in maturity per language (PHP, Rust, JavaScript)   | the `feature-flags` skill and the offline `flag_files.py` limit the surface; the providers are proven by the org spike E28                                                                                                             |
| R5  | Rollouts Gateway API plugin is alpha                                                    | pinned versions; fallback to basic canary                                                                                                                                                                                              |
| R6  | Admission policies (policy-controller, ValidatingAdmissionPolicy) on the critical path  | warn in P1, enforce from P2, exclusions for system namespaces, policy fixture tests in CI                                                                                                                                              |
| R7  | Library chart blast radius                                                              | `contract_check.py lint-manifests` over every consumer; canary chart upgrades; S6 forces Enterprise scale                                                                                                                              |
| R8  | Stale version pins                                                                      | `pin_versions.py`; unverified entries stay marked                                                                                                                                                                                      |
| R9  | k3d on CI runners (RAM, build time)                                                     | slim profile, budgets in NFR-19, fixture chart is tiny                                                                                                                                                                                 |
| R10 | #307 body unreadable                                                                    | D4: no guessed checklist                                                                                                                                                                                                               |
| R11 | Mid-epic states of the cutover mix old and new prompts and skills                       | Epic 5 (Stories 5.1 to 5.18) is one release unit scheduled after every story of Epics 1 to 4; only its end is released; `test_release_points.py` checks the release points                                                             |
| R12 | Bootstrap mode becomes permanent                                                        | protected entry with expiry, named repositories, forbidden once `stack.status` is `available` or `make.stack_test` is mapped (D13); the waiver is visible in every record                                                              |
| R13 | The whole product plus the platform does not fit the 4 vCPU, 16 GB QA runner            | R3 owns its cluster and only one cluster exists at a time; the budget is an Assumption verified in the local whole-product epic (org E10); the runner size is a profile value                                                          |
| R14 | The moved redaction modules fail ty, bandit, xenon or the 100% branch bar               | Story 1.4 runs V3 to V5 on them and allows behaviour-preserving refactors covered by the existing tests (FR-35)                                                                                                                        |
| R15 | A plan drifts beyond the $125 a month cap or beyond the approved providers              | `hosting_scope.py` allows only the Contabo, Cloudflare and GitHub types and the helper providers; `cost-optimization` carries the cap into every plan; another provider needs the protected `hosting_scope.extra_allow` entry (ADR-43) |
| R16 | A second run of the Pulumi pipeline reports a change (a program that is not idempotent) | the second-run `--expect-no-changes` step is checked by conftest (G7) and by a review row (NFR-21)                                                                                                                                     |

## Architecture Validation

### Amendments to the PRD

- **AM-1**: Amends: FR-9, FR-10, FR-18, FR-37; Change: `validate-profile`, `inject-governance`, `pin-versions` and `fr-nfr-gate.sh` are the python3 modules `validate_profile.py`, `inject_governance.py`, `pin_versions.py` and `fr_nfr_gate.py` (ADR-2, ADR-22); behavior, status context and last output line are unchanged
- **AM-2**: Amends: the harness statement and every Verification line that named pytest, FR-18 "bats or pytest"; Change: the tests are `unittest` modules run by `unittest discover` (ADR-4)
- **AM-3**: Amends: PRD Inventory; Change: scripts are 26 modules in the original plan and 36 with the ten modules of Epic 8 (AM-50 of the delta) (the listed CLIs plus `devops_k8s.py` (ADR-39), `allowlist.py`, `miniyaml.py`, `validate_profile.py`, `migrate_profile.py`, `discovery.py`, `gh_comments.py`, `state_comment.py`, `hosting_scope.py`, `migration_lint.py`, `qa_gates.py`,
  `analysis_dryrun.py`, `observe.py`, `flag_files.py` and the redaction trio)
- **AM-4**: Amends: FR-9, NFR-13; Change: YAML is read and written by `miniyaml.py` (ADR-3)
- **AM-5**: Amends: FR-4; Change: the state comment gains a `SCALE:` line (the PRD requires the scale to be recorded there) and a `GATE1:` line (`pending|approved by <login>`, FR-6)
- **AM-6**: Amends: FR-35; Change: the redaction trio is relocated from `tests/` to `scripts/` and gains `redact()`, which masks named block-YAML values and flow-style Secret data entries
  (`secret_shapes.mask_named_values`, `secret_shapes.mask_flow_data`), applies the unchanged 0.1.0 `redact_text` and then the new `secret_shapes.mask` (cloud keys, authorization values, private-key blocks, URL passwords, kubeconfig credentials, block-YAML values under secret-named keys, Secret and
  SealedSecret data); relocation, the new function and the new module are allowed change classes (ADR-28)
- **AM-7**: Amends: FR-11; Change: `argocd` read verbs and the `observe.py` client are the sanctioned read routes, and flag changes are pull requests (ADR-27)
- **AM-8**: Amends: FR-20; Change: the plugin ships the reference engine `analysis_dryrun.py`; `make rollout-dryrun` in a repository may call it; `qa_gates.py` validates the last-line JSON of the make target
- **AM-9**: Amends: FR-31; Change: `hosting_scope.py` is authoritative in CI; the rego policy is generated (ADR-26)
- **AM-10**: Amends: FR-5; Change: the result record is a worker-neutral core plus `extensions.devops-sdlc` (ADR-29)
- **AM-11**: Amends: FR-19, FR-30, NFR-11, NFR-15; Change: image and Secret rules per environment, chart parity on chart reference and chart digest (ADR-30)
- **AM-12**: Amends: FR-18, FR-21; Change: every governed repository, the platform repository included, requires both plugin statuses on agent PRs; ordering and post-merge verification (ADR-32)
- **AM-13**: Amends: FR-20, NFR-19; Change: R3 owns its cluster; R1 and R2 share one deleted before R3
- **AM-14**: Amends: FR-18, FR-21; Change: one owner per release-path artifact, the W budget and the hand-off result (ADR-34)
- **AM-15**: Amends: FR-11, FR-26; Change: explicit read set for non-local contexts, `gh` and `git` rules, isolated kubeconfig for make, `devops_k8s.py preflight` (ADR-8)
- **AM-16**: Amends: FR-15, FR-16, NFR-9; Change: profile keys `models.plan` and `models.implement` for launched planning and Ralph sessions (ADR-23)
- **AM-17**: Amends: FR-27, FR-31; Change: flag ladder rules and guardrail rules checked offline by `flag_files.py`, the `50-ab` step as an experiment block, the hosting scope allowlist (ADR-33, ADR-26)
- **AM-18**: Amends: FR-35, NFR-5; Change: the 0.1.0 trust contract is kept (`"$TRUSTED_PYTHON" -I`, no `PATH` fallback) and its hash-verified reader is extended to every plugin Python module and contract file; `test_source_reader.py` is rebased (ADR-36)
- **AM-19**: Amends: FR-35, FR-33; Change: the retained suites measure the 0.1.0 set at the base ref and a declared component manifest until Stories 6.2 and 6.5 rebase them (ADR-37)
- **AM-20**: Amends: FR-2, FR-20; Change: `qa_gates.py report --append <epics.md>` writes the `### Story <E>.<k>: Fix QA findings <n>` block; the QA and team lead commands have no `Write` or `Edit` and only commit the result
- **AM-21**: Amends: FR-27; Change: profile `rollout.business_guardrails` (PromQL, comparator, threshold) must each have a vmalert guardrail rule that `flag_files.py ladder` checks beside the built-in thresholds (ADR-33)
- **AM-22**: Amends: FR-35, NFR-18; Change: `MAX_CONTEXT` of the retained agent CLI is raised to 600,000 and `component_state.py check` enforces a corpus ceiling per release point (ADR-38)
- **AM-23**: Amends: FR-8, FR-11, FR-35; Change: profile generation and the guarded `tool`, `exec` and `preflight` routes live in `devops_k8s.py`; `devops.py` is edited only by Story 6.3; the v2 schema document is `docs/profile-schema-v2.md` until Story 5.9 (ADR-39)
- **AM-24**: Amends: FR-35, NFR-18; Change: the retained prompt judge's two snapshot bounds are raised to 4,500,000 bytes and 600 files, a per-release-point bytes, files and no-symlink check joins `component_state.py check`, and boundary fixtures are generated at test time (ADR-40)
- **AM-25**: Amends: FR-35, FR-18, NFR-18; Change: the CI runtime job checks out with `fetch-depth: 0` so the base ref resolves, with a shallow-clone fixture test that uses a `file://` clone and asserts the clone is shallow (ADR-41)
- **AM-26**: Amends: FR-33, FR-35, NFR-18; Change: Epics 1 to 4 are one cumulative 0.1.x line: `check --epic n` (n <= 4) tolerates additive components on disk and uses the ceiling of the highest additive epic present; 0.1.x release points are checkpoints without tag or version bump (ADR-42)
- **AM-27**: Amends: FR-12, FR-31, FR-33; Change: Pulumi (Python) is the only IaC tool; `terraform-terraspace` and `state-migration` are removed in Epic 7; `hosting_scope.py` replaces the cloud scope guard (ADR-18, ADR-26, ADR-44)
- **AM-28**: Amends: FR-22, NFR-9; Change: the QA tester agent runs on Opus: Sonnet does all implementation and worker work and Opus does only orchestration, QA, FR/NFR review and review (ADR-23)
- **AM-29**: Amends: FR-40, NFR-21; Change: the owner principles and the idempotent hosting pipeline are checked by lens rows, gates and the second-run step (ADR-45, ADR-18)
- **AM-68**: Amends: ADR-36, FR-35, NFR-5; Change: the hash-verified set and the `TRUST_HASHES_FILE` contract gain one file, `skills/review-gate/scripts/review_gate_check.py`, because the commands run it with `"$TRUSTED_PYTHON" -I` after the reader returned `VERIFIED`; the reader's `tree()` adds that fixed path, the contract text of `skills/AI-AGENT-GUIDE.md` lists it, `tests/test_source_reader.py` is rebased (fixture file, tamper and missing-file cases) and a contract test requires every `$DEVOPS_PLUGIN_ROOT/...py` that a prompt runs with `$TRUSTED_PYTHON` to be in the hashed set (ADR-61)
- **AM-69**: Amends: Agent Roster and Model Routing, ADR-23, FR-22, NFR-9; Change: the roster records the six synced gate agents (16 agents in the plugin) all on opus, with no fable exception (shared design `docs/superpowers/specs/2026-12-20-review-gate-design.md`); the ten stage agents stay sonnet and opus, `models.review` keeps `^claude-opus-`, `do-sdlc-review-gate` gains `Write` scoped in its text to the gate record in the git directory, and `sdlc-orchestrator` stays without `Write` or `Edit` and delegates the record to the finish-pr and review-gate stage files (ADR-61)
- **AM-70**: Amends: Plugin Layout, Tech Stack, Skill Library, Architecture Validation counts, ADR-61; Change: version 0.3.0 counts 9 commands (`do-sdlc-review-gate` joins the eight of 0.2.0), 16 agents (AM-69) and 32 skills (the synced `review-gate` joins the 31); the gate also reuses a record that passes: `review_gate_check.py check` on the record for the current head runs first, exit 0 reuses it (render, no round spent, no new `attempts.json` reservation) and the five-round cap applies only when no passing record exists for the head; the gate record `target` is `PR #<n>` once a pull request exists and `branch <name>` before it (never `issue #<N>`), but the `attempts.json` ledger target of stage `review-gate` is always `branch <name>` (the head branch), an identity that does not change when the pull request opens, so the budget never restarts and counts are never merged (`AI-AGENT-GUIDE` one budget per `[task_id, stage_key, target, environment]`); the record `round` equals the count reserved under that branch key

### Requirement coverage (component view)

Every FR and NFR has at least one owning component in the table of Project Context Analysis and at least one story in `epics.md`; the story-level matrix is in `implementation-readiness.md`.

### Cohesion check

- Counts pinned: 9 commands (including `do-sdlc-review-gate`), 16 agents, 32 skills (including `review-gate`), 2 guides, 36 script modules, 77 test modules (exact pin, re-pinned at release), 5 contract files (the platform contract, the vendored result-record core schema, `component-catalog.yml`, `best-practices.yml` and `mcp-servers.yml`) and `THIRD_PARTY_NOTICES.md`, 51 prompt-judge artifacts; a structural test (Story 6.2) pins them and Story 7.5 re-checks them (AM-43, AM-50,
  AM-51 of the delta).
- The three exit-string locations, the profile keys used by commands (every `make.*` key a command names exists in the Profile Schema), and the agent roster agree (checked by Story 6.2).
- No story depends forward: the dependency graph of `epics.md` is acyclic and ordered by epic.

## Open Questions

No product-owner decision is open for the plugin itself. One follow-up is open and tracked in `implementation-readiness.md` as O6: the acknowledgment of the notification-service tracker owner. Every other choice that the PRD left open is an ADR above or an `> Assumption:` line.

## Infrastructure component delta (2026-12-12)

The delta bundle `specs/autonomous/2026-12-12-devops-sdlc-infra-components/` (its `architecture.md`, `prd.md` and `epics.md`, with its own readiness verdict) extends this architecture with Epic 8: the infrastructure component catalog of 37 components, 11 new skills and six extended skills, ten new scripts, the best-practice catalog and reviewer, the companion-plugin policy and
three guarded MCP servers. It continues the numbering of this document (ADR-46 to ADR-60 and AM-42 to AM-58, AM-66 and AM-67 of the architecture; AM-30 to AM-41 and AM-59 to AM-65 of the PRD) and renames no id of this document. Where a statement below differs from the text of this document, the delta wins and the statement is superseded as follows.

| 0.2.0 statement                                                                                        | Superseded by the delta                                                                                                                                           |
| ------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The Kubernetes Target Architecture sentence "it does not install it"                                   | The plugin authors, verifies and reviews the pull request; CI, Argo CD, the org GitHub App or a human applies it; the agent never applies live (AM-42, PRD AM-30) |
| Plugin Layout, Skill Library and Story 5.4 ("21 target skills", "20 skills")                           | 31 target skills, 4 retiring, 35 folders at Story 5.4 (AM-43, AM-44)                                                                                              |
| Counts: 26 script modules, 30 test modules, 2 contract files, 40 prompt-judge artifacts                | 36, 77 (exact pin, re-pinned at release) and 5 contract files plus `THIRD_PARTY_NOTICES.md`, 51 artifacts (AM-46, AM-50, AM-51)                                                                     |
| ADR-38 and AM-22 (`MAX_CONTEXT` 600,000; ceilings 460,000, 592,000, 530,000)                           | `MAX_CONTEXT` 890,000; ceilings 746,000, 878,000, 816,000; session ceiling 540,000 bytes (ADR-46, AM-45, AM-67)                                                   |
| ADR-40 and AM-24 (4,500,000 bytes and 600 files)                                                       | 6,500,000 bytes and 810 files (AM-46)                                                                                                                             |
| ADR-42 (`check --epic n` ranks 1 to 7)                                                                 | the rank order is 1, 2, 3, 4, 8, 5, 6, 7; Epic 8 is on the 0.1.x additive line (A17 and A18 of the delta epics)                                                   |
| ADR-8 and the write-path guard                                                                         | MCP tool classes, allowlist and guard entry written by setup (AM-57, AM-66, ADR-60)                                                                               |
| ADR-36 (hash-verified reader)                                                                          | the verified set also holds the three new contract files, `THIRD_PARTY_NOTICES.md` (AM-58) and the review gate checker (AM-68)                                    |
| QA Gate Catalog, Profile Schema, Script Contracts, Test Architecture, Degrade Matrix, agent load lines | AM-47 to AM-49, AM-50 to AM-53 and AM-56 of the delta                                                                                                             |

The Epic 8 stories land after the Epic 4 stories that they extend and before Story 5.4 and the Epic 5 cutover; `epics.md` of this bundle carries the edges, the merged Wave Plan of 41 waves and the changed counts. Gate 1 approval covers both bundles.

## Revision Log

- **1**: Date: 2026-11-29; Change: first complete architecture
- **2**: Date: 2026-11-29; Change: review round 1: per-environment image and Secret rules (ADR-30), bootstrap mode for R3 (ADR-31, FR-39), cutover release unit (ADR-25), governed repositories (ADR-32), model flag on the gate, offline guardrail checks (ADR-33), result-record split (ADR-29), hosting scope on changed resources, R3 cluster ownership, D4, agent description rule, post-merge verification
- **3**: Date: 2026-11-29; Change: review round 2: one owner per release-path artifact (ADR-34), explicit read set and preflight (ADR-8), guardrail and `50-ab` checks (ADR-33), `models.plan` and `models.implement` (ADR-23), Epic 4 purely additive and the skill cutover in Epic 5 (ADR-25), `lint-deploy-diff`, restarts recording rule, infrastructure staging rule, `redact()` alias,
  release tag base ref
- **4**: Date: 2026-11-29; Change: round-fix 1: trust contract kept (ADR-36, AM-18), transition-tolerant retained suites (ADR-37, AM-19, Story 1.14), QA fix story written by `qa_gates.py report --append` (AM-20), business guardrails in the profile (AM-21), recording rule renamed `service:http_server_request_duration_seconds:p95_5m`, test line count corrected to 9,484, finish-pr
  split into Stories 5.15 to 5.17 (team lead is 5.18)
- **5**: Date: 2026-11-29; Change: round-fix 2: prompt-corpus budget of the retained agent CLI and a ceiling per release point (ADR-38, AM-22, Story 1.15), path-specific prompt-contract assertions follow the component state (ADR-37, Story 1.17), the new routes move to `devops_k8s.py` and the v2 schema to `docs/profile-schema-v2.md` so the additive release points never import
  unverified modules (ADR-36, ADR-39, AM-23), redaction loader tests follow the relocation (Story 1.4), Story 1.5 split (1.16), Story 2.8 split (2.11), Story 5.5 split (5.6, Epic 5 renumbered to 5.18), 26 script modules in the original plan
- **6**: Date: 2026-11-29; Change: round-fix 3: plugin-snapshot bounds of the retained prompt judge raised to a derived budget with a per-release-point check (ADR-40, AM-24, Story 1.14 and Story 1.15), CI base ref resolved with `fetch-depth: 0` (ADR-41, AM-25, Story 1.14 and Story 7.3), setup runs the reader (Stories 5.9 and 5.10 depend on Story 5.4), ADR-39 states the
  `agent_cli.py` hash exception, ADR-38 arithmetic corrected
- **7**: Date: 2026-11-29; Change: second-review fix: Epics 1 to 4 form one cumulative 0.1.x line, `check --epic n` tolerates additive components on disk with a ceiling of the highest additive epic present, and 0.1.x release points are checkpoints without tag or version bump (ADR-42, AM-26, Stories 1.14 and 1.15)
- **8**: Date: 2026-12-12; Change: aligned with the org platform plan: Contabo hosting, Pulumi only, GO Feature Flag, release-file promotion through the org GitHub App, the QA tester on Opus, owner principles (ADR-43 to ADR-45, AM-27 to AM-29, FR-40, NFR-21); see `run-summary.md`
- **9**: Date: 2026-12-13; Change: integration of the delta bundle `2026-12-12-devops-sdlc-infra-components` (readiness finding IR-82): counts, Skill Library, Plugin Layout and the scope sentence of the Kubernetes Target Architecture updated, and the section 'Infrastructure component delta (2026-12-12)' added; no ADR or amendment of this document is renumbered
- **10**: Date: 2026-12-20; Change: shared review gate: the checker joins the hash-verified set (ADR-36, AM-68), the roster records the six gate agents, all on opus, the record writer is `do-sdlc-finish-pr` and `do-sdlc-review-gate` (ADR-61, AM-69); no existing ADR or amendment is renumbered
