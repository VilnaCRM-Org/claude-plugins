# DevOps SDLC

VilnaCRM's Claude Code plugin for the Kubernetes platform:
Helm charts, Kustomize overlays, Argo CD and Argo Rollouts delivery, GO Feature Flag, k3d with Tilt for the local stack, and the Pulumi hosting layer on Contabo and Cloudflare.
It takes one issue through planning, implementation, review, QA and a ready pull request, and ends every run with one result record.
Version 0.3.0 adds the shared review gate, a required step before any finish step (see [the review gate](#the-review-gate)).
Version 0.2.0 replaced the Terraform and Terraspace plugin of 0.1.0; see [the migration page](docs/migration-from-0.1.md).

## Install

```text
/plugin marketplace add VilnaCRM-Org/claude-plugins
/plugin install devops-sdlc@vilnacrm-plugins
```

For development, load the checked-out plugin directly:

```bash
claude --plugin-dir /absolute/path/to/claude-plugins/plugins/devops-sdlc
```

Use an authenticated Claude Code or Codex CLI, Python 3.10+, Git and GitHub CLI.
BMALPH is installed separately; generated BMAD and Ralph files belong in the target repository and are not bundled with this plugin.
Codex receives bounded plugin Markdown as explicit context and does not load the plugin natively.
Select the adapter with `--backend auto|claude|codex`; the [backend contract](skills/AI-AGENT-GUIDE.md#claude-and-codex-backend-contract) fixes the trusted interpreter and the plugin root for every helper call.

## Start

```text
/devops-sdlc:do-sdlc-setup
/devops-sdlc:do-sdlc https://github.com/OWNER/REPO/issues/31
```

`do-sdlc` takes an issue URL or number and nothing else; task text is refused, so run `do-sdlc-issue` first to create the issue. Setup discovers the repository without running its code and writes `.claude/devops-sdlc.yml` and the governance block. Codex reads the same command files explicitly:

```bash
export DEVOPS_PLUGIN_ROOT=/absolute/path/to/claude-plugins/plugins/devops-sdlc
codex "Read $DEVOPS_PLUGIN_ROOT/commands/do-sdlc-setup.md and follow it for this repository."
```

## The flow

| Command | Result |
| --- | --- |
| `do-sdlc` | Resumable run of stages 0 to 6 with a state comment, ending in one result record |
| `do-sdlc-setup` | Discovery, the version 2 profile, the governance block, permissions and the preflight |
| `do-sdlc-issue` | Existing issue or an explicitly requested, deduplicated issue |
| `do-sdlc-plan` | BMAD research, brief, PRD, architecture, stories and readiness, at the chosen scale |
| `do-sdlc-implement` | BMALPH and Ralph implementation with the static gates |
| `do-sdlc-review` | Requirements, security and rollout-safety review and the FR/NFR gate |
| `do-sdlc-qa` | Static gates, then a runtime run on a throwaway k3d cluster |
| `do-sdlc-review-gate` | The shared six-reviewer review gate on a pull request or branch head, standalone |
| `do-sdlc-finish-pr` | CI repair, review threads, the FR/NFR gate and the review gate reconciled on the current head, then the pull request marked ready |

The stages, the exit strings, the counters and the resume rules are in [the SDLC loop](docs/sdlc-loop.md).
Each stage has five attempts, persisted across retries and sessions; a QA failure returns to implementation, and a tripped Ralph breaker stays terminal for the run.
The plugin never merges and never publishes a release.
The ten stage agents are `sdlc-orchestrator`, `platform-planner`, `platform-implementer`, `k8s-quality-reviewer`, `rollout-safety-reviewer`, `security-reviewer`, `fr-nfr-reviewer`, `k8s-qa-tester`, `ci-fixer` and `pr-comment-resolver`;
the six review gate agents are `gate-fr-nfr-reviewer`, `gate-code-reviewer`, `gate-security-reviewer`, `gate-performance-reviewer`, `gate-architecture-reviewer` and `gate-qa-ops-reviewer`;
the 34 skills and the two guides are listed in [the skill inventory](skills/SKILL-DECISION-GUIDE.md) and [the agent guide](skills/AI-AGENT-GUIDE.md).

## The review gate

Before any finish step, the shared six-reviewer gate must pass on the head commit: FR/NFR, code, security, performance, architecture and QA with ops, each in its own session (the [review-gate skill](skills/review-gate/SKILL.md), mapped to this plugin by [the lens map](skills/review-gate/references/plugin-lenses.md)).
`do-sdlc-finish-pr` runs it after the last push and before it marks the pull request ready; `do-sdlc` and the `sdlc-orchestrator` agent report no `SUCCESS` and post no `SUCCESS` record without it. `do-sdlc-review-gate` runs it alone.
A non-zero `review_gate_check.py check` is BLOCKED. On exit 1 what needs no code change is closed first, the remaining findings go to `platform-implementer`, a new push invalidates the pass and the fifth failing round (the record `round`, never reset by a new head) ends the run `ESCALATED` with only the `REVIEW_GATE_FAIL` lines and finding ids and roles, never security finding text.
Exit 2, or any exit code other than 0 and 1, on an existing record (not a transcription error) ends the run `ESCALATED` at the current round on the checker's single `REVIEW_GATE_ERROR` line, with no fix task, reviewer re-run or new round, until a human repairs the cause it names, or makes the check command run when it printed none; the record is never edited to pass.
The rendered table goes into the pull request body, and a `SUCCESS` result record lists the gate `review-gate` as `passed`.
The gate is additional to the stage 4 review and the `BMAD FR/NFR Review Gate` status, and it is final. The model of each reviewer is set in its agent file.

## Records and contracts

- The result record: every run ends on every path with one JSON record that `scripts/result_record.py` renders, validates and posts. See [the result record](docs/result-record.md).
- The platform contract: the versioned list of stack commands, statuses and names that services and the team lead depend on, in `contract/platform-contract.yml`. See [the platform contract](docs/platform-contract.md).
- The GitOps write path: test and prod change through git only; the org GitHub App writes release files and an agent opens pull requests. See [the GitOps write path](docs/gitops-write-path.md).
- The scale rule: seven measurable signals pick `quick-flow`, `bmad-method` or `enterprise`. See [the scale rule](docs/scale-selection.md).
- The profile: `.claude/devops-sdlc.yml`, schema version 2, with tighten-only quality gates. See [the profile schema](docs/profile-schema.md).
- The helpers run offline by default. Network access needs `--allow-network`, and no helper holds a cloud or Pulumi credential. See [the execution policy](docs/execution-policy.md).

## Required check: BMAD FR/NFR Review Gate

The commit status `BMAD FR/NFR Review Gate` is a required check on this plugin repository and on every governed repository, together with `devops-sdlc/static-gates`.
`scripts/fr_nfr_gate.py` posts it on the head SHA: `success` only at zero new findings, otherwise `failure`, and any error fails closed. A pull request of the org GitHub App is outside the gate.
A run ends `SUCCESS` only when the status is `success` on the head; the release gate of the plugin needs it too. Setup verifies that each governed repository has a ruleset that requires the status.
The workflow template that posts both statuses is in [the gitops-promotion skill](skills/gitops-promotion/SKILL.md).

## Infrastructure components

The [component catalog guide](docs/component-catalog.md) describes the catalog of infrastructure components, the selection of components from a diff, the owning-skill rule, the proofs and how to add a component.
The [companions guide](docs/companions.md) covers the pinned outside content.
The [findings against the org plan](docs/org-plan-findings.md) list what a maintainer carries to the org plan owners; the plugin never edits the org plan.
The rescope comments for the two tracking issues are [notification-service 26](docs/rescope-notification-service-26.md) and [bootstrap-infrastructure 307](docs/rescope-bootstrap-infrastructure-307.md).

## Repository helper

Before helpers, read the backend contract and configure its host-approved `TRUSTED_PYTHON` and verified `DEVOPS_PLUGIN_ROOT`; missing proof is BLOCKED, with no PATH fallback. Set `PLUGIN="$DEVOPS_PLUGIN_ROOT"`. The standard-library helpers print JSON or one verdict line:

```bash
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/validate_profile.py" --repo .
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/discovery.py" --repo .
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/scale_select.py" --changes changes.json --repo .
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/contract_check.py" validate "$PLUGIN/contract/platform-contract.yml"
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/result_record.py" validate record.json
```

A repository command runs only through a mapped `make` target. Repository command execution is a trust boundary even when a target is named `test`; the helpers reject write verbs, state and credential mutation, and `devops_k8s.py tool` is the one sanctioned route for a cluster or hosting verb.

## Evidence and automation target

The automation inventory is re-baselined on Kubernetes task families. Each row is `observed`, `simulated` or `blocked`, and only observed rows count toward the rate.
Release 0.2.0 ships the reporter and the honest inventory with zero observed rows, so the observed rate is 0.0% and the target of at least 90% is recorded as open, not met.
The target is measured once real operations run on the rehearsal node and the HA cluster.
See [the automation inventory](docs/automation-inventory.md) and [the ledger reference](docs/atomic-ledger-reference.md).

PASSED, FAILED, SKIPPED and BLOCKED remain distinct. Missing required credentials, placeholder previews, stale plans, empty CI checks or incomplete review pages cannot satisfy completion.
Reports retain the source SHA, the target, provenance, observations and unresolved prerequisites. No raw state, decrypted secrets or sensitive plan payloads belong in reports.

## Safety rules

A `SessionStart` hook adds short rules to every session where the plugin is
enabled, also in repositories without the plugin's profile: what stays a
person's decision, production changes, secrets, git hooks and checks. The rules are
[the shared core](hooks/safety-core.md) and
[this plugin's part](hooks/safety-plugin.md). They reach the main session and are
added again after compaction; they are not documented to reach subagents. Rule 8
has the agent decide other reversible steps itself, BMAD menus included, unless a
skill refuses, and state its assumptions. The rules guide the agent and are not
an enforcement boundary.

## Documentation index

| Document | Subject |
| --- | --- |
| [docs/sdlc-loop.md](docs/sdlc-loop.md) | Stage table, counters, resume, time budget |
| [docs/operations-field-notes.md](docs/operations-field-notes.md) | CI, merge order, owner steps, canary, edge, hosting, publishing and Radar MCP rules from the first launch |
| [docs/result-record.md](docs/result-record.md) | Result record format and validation rules |
| [docs/platform-contract.md](docs/platform-contract.md) | Stack commands, statuses and the contract file |
| [docs/gitops-write-path.md](docs/gitops-write-path.md) | Who writes what, the path to test and prod, required checks |
| [docs/scale-selection.md](docs/scale-selection.md) | The seven signals and the three scales |
| [docs/profile-schema.md](docs/profile-schema.md) | Profile schema version 2 |
| [docs/migration-from-0.1.md](docs/migration-from-0.1.md) | Migration steps and dropped values |
| [docs/execution-policy.md](docs/execution-policy.md) | Delegated execution, host evidence, redaction |
| [docs/component-catalog.md](docs/component-catalog.md) | The component catalog |
| [docs/companions.md](docs/companions.md) | Pinned companion content |
| [docs/org-plan-findings.md](docs/org-plan-findings.md) | Findings against the org plan |
| [docs/rescope-notification-service-26.md](docs/rescope-notification-service-26.md) | Rescope comment for notification-service 26 |
| [docs/rescope-bootstrap-infrastructure-307.md](docs/rescope-bootstrap-infrastructure-307.md) | Rescope comment for bootstrap-infrastructure 307 |
| [docs/automation-inventory.md](docs/automation-inventory.md) | Automation reporter and the baseline inventory |
| [docs/atomic-ledger-reference.md](docs/atomic-ledger-reference.md) | Atomic ledger reference for the attempt counters |
| [docs/testing/test-strategy.md](docs/testing/test-strategy.md) | Testing strategy and honesty rules |
| [docs/testing/test-plan.md](docs/testing/test-plan.md) | How to run each gate |
| [docs/testing/test-cases.md](docs/testing/test-cases.md) | Scenario catalog and requirement mapping |
| [docs/testing/epic-8-measurements.md](docs/testing/epic-8-measurements.md) | Component landing counts and budgets |

## Validation

From the marketplace repository root:

```bash
uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py
claude plugin validate plugins/devops-sdlc --strict
uv run --with pyyaml==6.0.3 --no-project python -m unittest discover \
  -s plugins/devops-sdlc/tests
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/scenario_replay.py
```

The roster, the fixtures workflow, the scenario catalog and the live judges are described in [the test strategy](docs/testing/test-strategy.md) and [the test plan](docs/testing/test-plan.md).
