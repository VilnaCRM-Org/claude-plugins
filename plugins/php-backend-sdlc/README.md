# php-backend-sdlc

Full-SDLC automation for PHP backend engineering as a Claude Code
plugin: GitHub issue creation, BMAD-method planning, bmalph/Ralph
autonomous implementation, multi-skill code review with an FR/NFR gate,
black-box QA, CI auto-fix, and AI review-comment resolution — looping
until the PR is finished.

## Requirements

Checked by `/sdlc-setup` preflight (each failure prints a named
remediation):

- a git repository (your PHP backend project)
- Claude Code CLI ≥ 2.1
- GitHub CLI ≥ 2, authenticated (`gh auth login`)
- bmalph ≥ 2.11.0, and a healthy `_bmad/` workspace when one already
  exists (`bmalph doctor`; fresh repos are bootstrapped by `/sdlc-setup`)
- `yq`, or `python3` with PyYAML
- `python3` ≥ 3.10 (the review gate checker requires it, even when `yq` and
  `jq` are installed)

## Install

```bash
claude plugin marketplace add VilnaCRM-Org/claude-plugins
claude plugin install php-backend-sdlc@vilnacrm-plugins
```

## Quickstart

```bash
cd your-php-backend-repo

# one-time: preflight, project profile, governance blocks, permissions
/sdlc-setup

# then run the whole loop for a task
/sdlc "Add a Currency resource with code and name fields and REST CRUD endpoints"
```

`/sdlc-setup` detects your repository's facts into
`.claude/php-sdlc.yml` — the [project profile](docs/profile-schema.md)
that generalizes every command, agent, and skill to your codebase. All
quality thresholds it carries are raise-only; see the
[schema reference](docs/profile-schema.md) for every key.

## Commands

| Command | Stage | Purpose |
| --- | --- | --- |
| `/sdlc` | all | End-to-end orchestrator with gated stage transitions and resumability |
| `/sdlc-setup` | 0 | Preflight, profile generation/validation, governance blocks, permissions |
| `/sdlc-issue` | 1 | Task text → labeled GitHub issue with testable acceptance criteria |
| `/sdlc-plan` | 2 | Non-interactive BMAD planning chain → six artifacts under `specs/<slug>/` |
| `/sdlc-implement` | 3 | bmalph/Ralph implementation, parallel story dispatch, breaker safety |
| `/sdlc-review` | 4 | 22-skill triage, multi-lens review, FR/NFR gate loop |
| `/sdlc-qa` | 5 | Black-box HTTP verification against the acceptance criteria |
| `/sdlc-finish-pr` | 6 | PR creation, CI-fix loop, comment-resolution loop, then the blocking review gate |
| `/sdlc-review-gate` | 6 | Standalone six-reviewer review gate on a PR or branch |

Commands delegate to thirteen subagents (php-implementer,
code-quality-reviewer, fr-nfr-reviewer, qa-manual-tester, ci-fixer,
pr-comment-resolver, security-auditor, plus the six `gate-*-reviewer`
agents of the review gate) and a 23-skill library: 22 with applicability
triage plus the shared `review-gate` skill.

## Review gate

Before a PR is marked ready, `/sdlc-finish-pr` and `/sdlc` require the
shared review gate to pass on the head commit: six independent reviewers
(FR/NFR, code, security, performance, architecture, QA/ops) each return
`PASS`, with fixes routed to `php-implementer` for up to five rounds per PR
(counted by the record's `round`, never reset by a new head), else BLOCKED; a
checker exit 2 (or any exit code other than 0 and 1) on an existing record (not a transcription error) is BLOCKED at
the current round, with no further fix or re-run. The record lives in the git directory and is verified by
`skills/review-gate/scripts/review_gate_check.py`; the verdict table goes
into the PR description (`render --head "$(git rev-parse HEAD)"`). The gate is additional to the per-stage
reviewers. Run it alone with `/sdlc-review-gate`; the per-role lens map is
`skills/review-gate/references/plugin-lenses.md`.

## Safety rules

A `SessionStart` hook adds short rules to every session where the plugin is
enabled, also in repositories without the plugin's profile: what stays a
person's decision, secrets, git hooks, quality checks and test traffic. The rules are
[the shared core](hooks/safety-core.md) and
[this plugin's part](hooks/safety-plugin.md). They reach the main session and are
added again after compaction; they are not documented to reach subagents. Rule 8
has the agent decide other reversible steps itself, BMAD menus included, unless a
skill refuses, and state its assumptions. The rules guide the agent and are not
an enforcement boundary.

## Documentation

- [`/sdlc-setup` walkthrough](docs/setup-walkthrough.md) — the six setup
  steps, what each produces, `--refresh` semantics, and what a failing
  preflight looks like with its remediation
- [Project profile schema](docs/profile-schema.md) — every
  `.claude/php-sdlc.yml` key, defaults, enums, raise-only rules
- [The SDLC loop](docs/sdlc-loop.md) — stage diagram, exit conditions,
  iteration guards, loop-backs
- [Permissions](docs/permissions.md) — acceptEdits default, the
  settings.json allowlist, bypassPermissions policy
- [Degrade matrix](docs/degrade-matrix.md) — behavior when a capability
  is missing (no CI, no reviewer app, missing make targets, …)
- [Release process](docs/release-process.md) — versioning, tags,
  changelog, marketplace pinning
