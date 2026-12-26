# Plugin lens map — php-backend-sdlc

Maps the six review-gate roles to this plugin's own skills, agents, make
targets and evidence sources. Make targets are logical names from the
profile `make.*` map in `.claude/php-sdlc.yml`; resolve each to the real
target before running it, run it inside the project containers, and record
a `null` mapping as capability-absent in `evidence` instead of skipping the
role. A thresholds failure is a finding: never lower a `quality.*` value.

## Checker command

```text
python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py"
```

This is the `<checker command>` of the review-gate skill; it matches the quoted
allow entry that `/sdlc-setup` writes. The record this plugin writes carries
`plugin` `php-backend-sdlc`, a `target` (`PR #<n>` once a pull request exists,
else `branch <name>`), the `round` for that target, a `mode` per reviewer, and
a counts-only `security` summary.

### Round rule

- Reuse first: before computing or reserving a new round, run this checker's
  `check` on the record for the current head. On exit 0, reuse it: render it
  and spend no round. On exit 2, or any exit code other than 0 and 1, while a
  record file exists for the head, stop as the review-gate skill's exit 2 rule
  says, with no new round. With no record for the head, only exit 2 starts a
  round; any other code apart from 0 and 1 stops at once: make the check command run. A `PASS` from a run with a non-zero exit never
  counts. After a crash without a `REVIEW_GATE_ERROR` line, name the exit code
  and make the check command run before running the gate again. The 5-round cap
  applies only when no passing record exists for the head, and only to starting a
  round.
- A record of the head that exits 1 starts no round: go on at step 4 of the
  review-gate skill's Loop with that record, before any round is computed or
  reserved and before the cap is applied; if it still exits 1, step 5 applies when
  its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push.
- Target identity: rounds recorded for `branch <name>` count toward that
  branch's `PR #<n>` once the PR exists; the next round is the highest
  `round` across both targets (and of the `.rejected` files: review-gate skill,
  Rounds) plus one.

## Requirement source

- The spec bundle `specs/<slug>/` written by `/sdlc-plan` (PRD, epics,
  stories, readiness report). Its FRs, NFRs and acceptance criteria are the
  requirement source passed to every reviewer.
- The linked GitHub issue's acceptance criteria when the spec bundle is
  absent. With neither, the `fr-nfr` reviewer returns `FAIL` naming the
  missing input.

## Implementer agent

Every `FAIL` finding and open condition that remains after step 4 of the
review-gate skill's Loop, and that a code change can close, goes to
[php-implementer](../../../agents/php-implementer.md). It edits the working
tree only and runs no git; the dispatching command commits and pushes the
fix, which changes the head and requires a rerun of the gate.

## Finish steps the gate blocks

- [/sdlc-finish-pr](../../../commands/sdlc-finish-pr.md): the gate runs after
  the last fix is pushed and before the final status; its table goes into
  the PR description.
- [/sdlc](../../../commands/sdlc.md): the orchestrator may not report
  `result: SUCCESS` without a passing gate record on the current head.
- [/sdlc-review](../../../commands/sdlc-review.md) is a loop stage, not a
  finish step; the gate does not replace its triage but runs after it.

## Roles

### fr-nfr

- Skills: [bmad-fr-nfr-review-gate](../../bmad-fr-nfr-review-gate/SKILL.md),
  [bmad-autonomous-planning](../../bmad-autonomous-planning/SKILL.md) for the
  spec bundle layout.
- Agents: [fr-nfr-reviewer](../../../agents/fr-nfr-reviewer.md) (existing
  per-stage lens; its result is input evidence, not a substitute verdict).
- Scripts and targets: [fr-nfr-gate.sh](../../../scripts/fr-nfr-gate.sh)
  (`make.fr_nfr_gate`). The reviewer must also honour it: a non-zero exit, a
  new finding or a score below 5/5 on any applicable row is a `FAIL`.
- Evidence: requirement-to-test matrix, `make.tests`, `make.e2e`,
  `make.ci` output, the spec bundle path.

### code

- Skills: [code-review](../../code-review/SKILL.md),
  [quality-standards](../../quality-standards/SKILL.md),
  [complexity-management](../../complexity-management/SKILL.md),
  [code-organization](../../code-organization/SKILL.md),
  [testing-workflow](../../testing-workflow/SKILL.md),
  [documentation-sync](../../documentation-sync/SKILL.md).
- Agents: [code-quality-reviewer](../../../agents/code-quality-reviewer.md)
  (existing lens; its threshold table is evidence).
- Targets: `make.psalm`, `make.phpinsights`, `make.infection`,
  `make.tests`, `make.ci` against the profile `quality.*` thresholds.
- Evidence: observed score for each threshold, test output.

### security

- Skills: [security-audit](../../security-audit/SKILL.md) (static lanes
  always; dynamic probing only when `capabilities.dynamic_security_testing`
  is true).
- Agents: [security-auditor](../../../agents/security-auditor.md) (existing
  vulnerability search; its findings are re-verified, not trusted).
- Targets: `make.security` (null uses the bundled static lane), and
  `composer audit` through the make map.
- Evidence: counts only in the public summary; finding details stay in the
  local record. Never post vulnerability details to a PR.

### performance

- Skills: [query-performance-analysis](../../query-performance-analysis/SKILL.md),
  [cache-management](../../cache-management/SKILL.md),
  [load-testing](../../load-testing/SKILL.md) (when
  `capabilities.load_testing` is true),
  [database-migrations](../../database-migrations/SKILL.md) for migration
  cost.
- Targets: `make.load_tests` (thresholds and baseline), `make.tests`.
- Evidence: query counts per request, load-test thresholds against the
  baseline, cache hit behaviour.

### architecture

- Skills: [implementing-ddd-architecture](../../implementing-ddd-architecture/SKILL.md),
  [clean-architecture-llm](../../clean-architecture-llm/SKILL.md),
  [deptrac-fixer](../../deptrac-fixer/SKILL.md),
  [structurizr-architecture-sync](../../structurizr-architecture-sync/SKILL.md)
  (when `capabilities.structurizr` is true),
  [api-platform-crud](../../api-platform-crud/SKILL.md).
- Targets: `make.deptrac` (violations ceiling 0), the Structurizr workspace
  validation the profile maps, when enabled.
- Evidence: layer-boundary results, ADRs and workspace changes that match
  the code.

### qa-ops

- Skills: [openapi-development](../../openapi-development/SKILL.md),
  [ci-workflow](../../ci-workflow/SKILL.md),
  [observability-instrumentation](../../observability-instrumentation/SKILL.md),
  [documentation-creation](../../documentation-creation/SKILL.md),
  [documentation-sync](../../documentation-sync/SKILL.md).
- Agents: [qa-manual-tester](../../../agents/qa-manual-tester.md) (existing
  black-box verification; its report is evidence), and
  [ci-fixer](../../../agents/ci-fixer.md) for failing checks via the
  implementer route.
- Targets: `make.e2e`, `make.start`, `gh pr checks` for `ci.required_checks`,
  the OpenAPI validation workflow.
- Evidence: e2e and contract output, required checks green, docs and
  OpenAPI in step with the code.
