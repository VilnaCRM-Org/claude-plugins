# react-frontend-sdlc

Full-SDLC automation for React + TypeScript frontend engineering as a
Claude Code plugin: GitHub issue creation, BMAD-method planning,
bmalph/Ralph autonomous implementation, multi-skill code review with an
FR/NFR gate and a mandatory accessibility gate, black-box visual / E2E /
Lighthouse QA, CI auto-fix, and AI review-comment resolution — looping
until the PR is finished. A shared six-reviewer review gate (FR/NFR, code,
security, performance, architecture, QA/ops) is the final blocking step before
any finish: the PR is not finished until it passes on the head commit.

The frontend twin of `php-backend-sdlc`: same staged loop, gates, and
guards, retargeted to a React 18 + TypeScript + Material UI v7 + Emotion
SPA (Zustand, React Router v6, tsyringe DI, react-i18next, RSBuild, Bun).

## Requirements

Checked by `/fe-sdlc-setup` preflight (each failure prints a named
remediation):

- a git repository (your React/TypeScript frontend project)
- Claude Code CLI ≥ 2.1 (≥ 2.1.248 for the FR/NFR gate, whose read-only review sandbox uses `claude --restricted`; the gate checks this and fails fast with an upgrade hint)
- GitHub CLI ≥ 2, authenticated (`gh auth login`)
- bmalph ≥ 2.11.0, and a healthy `_bmad/` workspace when one already
  exists (`bmalph doctor`; fresh repos are bootstrapped by
  `/fe-sdlc-setup`)
- Bun ≥ 1.3.5 (dependency manager) and Node.js ≥ 24.8.0 (runtime)
- Docker — the dev, test, lint, and Lighthouse stack runs in containers
  through the project's Make targets
- `yq`, or `python3` with PyYAML
- `python3` ≥ 3.10 (stdlib only) for the review gate checker, even when `yq` and
  `jq` cover YAML and JSON; `scripts/setup-preflight.sh` fails without it

## Install

```bash
claude plugin marketplace add VilnaCRM-Org/claude-plugins
claude plugin install react-frontend-sdlc@vilnacrm-plugins
```

## Quickstart

```bash
cd your-react-frontend-repo

# one-time: preflight, project profile, governance blocks, permissions
/fe-sdlc-setup

# then run the whole loop for a task
/fe-sdlc "Add a UICurrencyField component with validation, wire it into the sign-up form, and cover it with unit, E2E, and visual tests"
```

`/fe-sdlc-setup` detects your repository's facts into
`.claude/react-sdlc.yml` — the [project profile](docs/profile-schema.md)
that generalizes every command, agent, and skill to your codebase
(framework, source root, modules, path aliases, Make-target map, and
quality floors). All quality thresholds it carries are raise-only; see
the [schema reference](docs/profile-schema.md) for every key.

## Commands

| Command | Stage | Purpose |
| --- | --- | --- |
| `/fe-sdlc` | all | End-to-end orchestrator with gated stage transitions and resumability |
| `/fe-sdlc-setup` | 0 | Preflight, profile generation/validation, governance blocks, permissions |
| `/fe-sdlc-issue` | 1 | Task text → labeled GitHub issue with testable acceptance criteria |
| `/fe-sdlc-plan` | 2 | Non-interactive BMAD planning chain → artifacts under `specs/<slug>/` |
| `/fe-sdlc-implement` | 3 | bmalph/Ralph implementation, parallel story dispatch, breaker safety |
| `/fe-sdlc-review` | 4 | Skill triage, multi-lens review, FR/NFR + accessibility gate loop |
| `/fe-sdlc-qa` | 5 | Black-box visual + E2E + Lighthouse + a11y verification against the acceptance criteria |
| `/fe-sdlc-finish-pr` | 6 | PR creation, CI-fix loop, comment-resolution loop, then the blocking review gate |
| `/fe-sdlc-review-gate` | 6 | Run the six-reviewer review gate (FR/NFR, code, security, performance, architecture, QA/ops) on a PR or branch head and print the verdict table |
| `/fe-sdlc-request-reviews` | 6 | Ask CodeRabbit / cubic for a (re-)review with the exact mentions and the one-per-hour cadence; report reviewers no mention can reach |
| `/fe-sdlc-skill-compile` | — | Compile a repository-learned skill (e.g. autoharness) into a shape-generalized, lint-clean plugin skill |

## Workflows

Four Workflow-tool scripts under `workflows/` run the parts of the loop that
benefit from fan-out and unattended repetition (see
[docs/workflows.md](docs/workflows.md)):

| Workflow | Purpose |
| --- | --- |
| `/react-frontend-sdlc:fe-sdlc-pr-until-green` | Run the mandatory BMAD FR/NFR gate on the PR head, request CodeRabbit / cubic with the right mentions, wait, fix CI and review threads, push, repeat until every reachable reviewer approves the head and CI and the FR/NFR gate are green, then run the six-reviewer review gate on the final head before reporting SUCCESS |
| `/react-frontend-sdlc:fe-sdlc-review-panel` | Stage-4 review as parallel lenses (quality, FR/NFR, a11y per family, technique skills) with three-refuter verification and fix rounds until zero new findings |
| `/react-frontend-sdlc:fe-sdlc-fr-nfr-review` | The BMAD FR/NFR review gate as a bounded loop, mandatory for every PR: verify against the `specs/<slug>/` bundle, or the PR description and linked issues when there is none (plus the baseline NFR catalog), run fr-nfr-reviewer once per iteration, fix every new finding at its root cause, repeat until zero new findings with verdict PASS; an untraceable change or a gate that could not run escalates, never skips |
| `/react-frontend-sdlc:fe-sdlc-feature` | The whole loop for one planned feature: setup check, plan resolution, parallel story implementation, review panel, FR/NFR gate, QA, PR, then pr-until-green |

The finishing workflow reads the PR through `scripts/pr-state.sh`, a
deterministic sensor that classifies every AI reviewer against the current
head (`APPROVED`, `NOT_APPROVED`, `REQUESTED`, `STALE`, `NONE`, `SKIPPED`) and
renders one verdict — `BLOCKED`, `FIX`, `REQUEST`, `WAIT`, or `READY`.

Commands delegate to thirteen subagents (react-implementer,
code-quality-reviewer, fr-nfr-reviewer, qa-visual-tester, ci-fixer,
pr-comment-resolver, accessibility-auditor, and the six `gate-*-reviewer`
agents of the review gate) and an 87-skill library with
applicability triage — `skills/AI-AGENT-GUIDE.md` and
`skills/SKILL-DECISION-GUIDE.md` decide which skills load per task and
require every skill verdict to be recorded (no silent skips). The library
spans architecture, code organization, complexity, frontend component
development, quality, testing, performance/accessibility, CI, review,
documentation, observability, load testing, Figma design check, plus the
BMAD planning and FR/NFR-gate skills — those 20 are the **process skills**.
The other 67 are the **technique library**: gotchas learned by agents while
working in the reference repositories (Stryker, Storybook, Playwright, qlty,
dependency-cruiser, Bats, GitHub PR flow, CI diagnosis, MUI/a11y details),
compiled into shape-generalized form by `/fe-sdlc-skill-compile`'s contract
([docs/skill-compile-contract.md](docs/skill-compile-contract.md)) and loaded
by description match when a change set shows their symptoms.

Companion skills (optional): when the profile's `companion.skills` /
`companion.agents` are set, the review and QA agents additionally lean on
your globally installed [ui-skills.com](https://www.ui-skills.com/skills/)
design, motion, and accessibility skill suite (translated from Tailwind /
shadcn guidance to MUI's `sx`, `styled()`, and theme) and a11y review
agents; `companion.install_command` records how to install them. They are
an enhancement, never a hard dependency — every gate runs without them.

## Safety rules

A `SessionStart` hook adds short rules to every session where the plugin is
enabled, also in repositories without the plugin's profile: what stays a
person's decision, production changes, secrets, git hooks and checks, plus
suppressions and pushed branches. The rules are
[the shared core](hooks/safety-core.md) and
[this plugin's part](hooks/safety-plugin.md). They reach the main session and are
added again after compaction; they are not documented to reach subagents. Rule 8
has the agent decide other reversible steps itself, BMAD menus included, unless a
skill refuses, and state its assumptions. The rules guide the agent and are not
an enforcement boundary.

## Documentation

- [`/fe-sdlc-setup` walkthrough](docs/setup-walkthrough.md) — the setup
  steps, what each produces, `--refresh` semantics, and what a failing
  preflight looks like with its remediation
- [Project profile schema](docs/profile-schema.md) — every
  `.claude/react-sdlc.yml` key, defaults, enums, raise-only rules
- [The SDLC loop](docs/sdlc-loop.md) — stage diagram, exit conditions,
  iteration guards, and the QA → implement loop-back
- [Permissions](docs/permissions.md) — acceptEdits default, the
  settings.json allowlist, bypassPermissions policy
- [Degrade matrix](docs/degrade-matrix.md) — behavior when a capability
  is missing (no CI, no reviewer app, no Lighthouse/visual/mutation, missing
  Make targets, …)
- [Workflows](docs/workflows.md) — the four Workflow-tool scripts
  (pr-until-green, review-panel, feature), their arguments, counters, and
  the `pr-state.sh` verdict table
- [Release process](docs/release-process.md) — versioning, tags,
  changelog, marketplace pinning
- [Skill compile contract](docs/skill-compile-contract.md) — how a
  repository-learned skill becomes a plugin skill (shapes, profile keys,
  fidelity, lint)
