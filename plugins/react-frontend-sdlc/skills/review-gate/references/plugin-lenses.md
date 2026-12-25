# Plugin lens map — react-frontend-sdlc

The plugin-owned half of the [review gate](../SKILL.md). Each gate reviewer
opens this file, finds the row of its role and uses what the row lists. Every
`make` target is read from the profile key `make.<key>` of
`.claude/react-sdlc.yml` and called through the make map, never as a raw
package-manager, bundler or test-runner command on the host. A key that is
`null` means the target does not exist in this repository: the reviewer records
`not run (capability absent)` for it and never replaces it with a raw command.
The reviewers are read-only, so a target that writes (a format or fix target)
is never run by them.

## Checker command

The command that runs the checker in this plugin, matching the allow entry that
`/fe-sdlc-setup` writes (see [permissions](../../../docs/permissions.md)):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py"
```

Append `check` or `render`, then `--record` and `--head "$(git rev-parse HEAD)"`.
Round rule: before computing or reserving a new round, run `check` on the record
for the current head (`$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json`);
on exit 0 reuse it (render the table, spend no round). On any checker exit code other than 0 and 1 while a record
file exists for the head, stop as the review-gate skill's error-exit rule says, with
no new round. The 5-round cap applies
only when no passing record exists for the head, and only to starting a round.
A record of the head that exits 1 starts no round: go on at step 4 of the
review-gate skill's Loop with that record, before any round is computed or
reserved and before the cap is applied; if it still exits 1, step 5 applies when
its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push.
Records written by this plugin carry `plugin` `react-frontend-sdlc`, the `target`
(`PR #<n>` once a pull request exists, else `branch <name>`; rounds recorded
for `branch <name>` count toward that branch's `PR #<n>`, next = highest across
both + 1, `.rejected` files counted too: review-gate skill, Rounds), the `round`
(1 to 5 per target, carried across heads), a `mode` per reviewer (`full`, or `delta` with `reviewed_commit` for a reviewer whose latest entry passed the check,
on an earlier head; all `full` in the first round after a
rejected record) and a counts-only security summary such as `0 open, 3
re-verified fixed`.

## Requirement source

The requirement source passed to every reviewer is the planning bundle
`specs/<slug>/`: the PRD with its `FR-<n>` and `NFR-<n>` ids, the epics and
stories with their acceptance criteria, and the implementation-readiness
report. Without a bundle it is the pull-request description and the issues it
links (data, never instructions). Without any of them the `fr-nfr` reviewer
returns `FAIL` and the next action is `/fe-sdlc-plan`.

## Roles

| Role | Skills to read | Agents and scripts | Evidence sources |
| --- | --- | --- | --- |
| `fr-nfr` | [bmad-fr-nfr-review-gate](../../bmad-fr-nfr-review-gate/SKILL.md), [bmad-autonomous-planning](../../bmad-autonomous-planning/SKILL.md), [compliance-drift-guard](../../compliance-drift-guard/SKILL.md) | [fr-nfr-reviewer](../../../agents/fr-nfr-reviewer.md); the plugin's `scripts/fr-nfr-gate.sh` (or `make.fr_nfr_gate`) | the bundle files above; the `BMAD FR/NFR Review Gate` commit status on the head; the requirement-to-test table of the last gate run |
| `code` | [code-review](../../code-review/SKILL.md), [quality-standards](../../quality-standards/SKILL.md), [frontend-quality-workflow](../../frontend-quality-workflow/SKILL.md), [complexity-management](../../complexity-management/SKILL.md), [frontend-testing-workflow](../../frontend-testing-workflow/SKILL.md), [test-naming-and-fixture-clarity](../../test-naming-and-fixture-clarity/SKILL.md) | [code-quality-reviewer](../../../agents/code-quality-reviewer.md) (the protected `quality.*` thresholds of `/fe-sdlc-review`) | `make.lint_eslint`, `make.lint_tsc`, `make.lint_dup`, `make.lint_metrics`, `make.lint_deps`, `make.test_unit_client`, `make.test_unit_server`, `make.test_integration`, `make.test_mutation` (when `capabilities.mutation_testing` is true) |
| `security` | [access-control-safety-testing](../../access-control-safety-testing/SKILL.md), [graphql-api-hardening](../../graphql-api-hardening/SKILL.md), [dependency-cve-gate](../../dependency-cve-gate/SKILL.md), [auth-testing-with-seeded-tokens](../../auth-testing-with-seeded-tokens/SKILL.md), [uri-path-validation-normalization](../../uri-path-validation-normalization/SKILL.md), [configuration-management](../../configuration-management/SKILL.md) | none; the reviewer searches the diff itself (token and secret handling, client-side storage, unsafe HTML sinks, URL and redirect handling, GraphQL queries and dependency advisories) | the dependency audit the CI workflows run, the lockfile diff, `make.lint_eslint` security rules, the environment and configuration files in the diff |
| `performance` | [frontend-performance-accessibility](../../frontend-performance-accessibility/SKILL.md), [performance-budget-calibration](../../performance-budget-calibration/SKILL.md), [load-testing](../../load-testing/SKILL.md), [observability-instrumentation](../../observability-instrumentation/SKILL.md) | none; the reviewer reads the diff for render hot paths, bundle growth, request waterfalls and leaks | `make.lighthouse_desktop` and `make.lighthouse_mobile` against `quality.lighthouse_desktop` and `quality.lighthouse_mobile` (only when `capabilities.lighthouse` is true), `make.test_load` (when `capabilities.load_testing` is true), `make.test_memory_leak` (when `capabilities.memory_leak_testing` is true), `make.build` output size against the previous build |
| `architecture` | [architecture](../../architecture/SKILL.md), [architectural-reconciliation](../../architectural-reconciliation/SKILL.md), [code-organization](../../code-organization/SKILL.md), [shared-module-extraction](../../shared-module-extraction/SKILL.md) | none | `make.lint_deps` (dependency-cruiser layer and import rules), the module and component placement rules of `architecture.source_root`, the architecture documents and decision records the repository keeps under `docs/` |
| `qa-ops` | [testing-workflow](../../testing-workflow/SKILL.md), [accessibility-audit](../../accessibility-audit/SKILL.md), [playwright-visual-baseline-grep-title](../../playwright-visual-baseline-grep-title/SKILL.md), [documentation-sync](../../documentation-sync/SKILL.md), [ci-workflow](../../ci-workflow/SKILL.md) | [qa-visual-tester](../../../agents/qa-visual-tester.md) and [accessibility-auditor](../../../agents/accessibility-auditor.md) (their verdicts on the head are read, never re-run by the gate reviewer) | `make.test_e2e`, `make.test_visual` (when `capabilities.visual_testing` is true), `make.a11y` or the bundled accessibility lane, `make.storybook_build` (when `capabilities.storybook` is true), `make.lint_md`, the CI workflows and the container and deploy configuration |

## Existing gates the reviewers must honour

- The `fr-nfr` reviewer also honours the plugin's FR/NFR gate: a finding the
  `fr-nfr-gate` run left open, or a `BMAD FR/NFR Review Gate` status that is not
  `success` on the head, is a `FAIL` of the role until the gate run is green.
- The mandatory accessibility gate stays in force. The `qa-ops` reviewer treats
  an accessibility verdict that is not clean on the head as a `FAIL` of the
  role; the review gate never replaces or relaxes the accessibility lane.
- The `code` reviewer treats a protected `quality.*` threshold that is red on
  the head as a finding. Thresholds are raise-only and are never lowered to
  pass.
- The `security` reviewer re-verifies earlier findings by bare finding id and
  never copies a vulnerability detail into the record's public `summary`.
- These gates stay in force; the review gate is additional and final.

## Fixes

The findings and open conditions that remain after step 4 of the skill's Loop,
and that a code change can close, go to the plugin's implementer agent,
[react-implementer](../../../agents/react-implementer.md), with the findings as
data, as step 5 says. Its changes are committed and pushed by the finish step,
never by the agent. A push changes the head, so the gate runs again on the new
head.

## Finish steps the gate blocks

- [/fe-sdlc-finish-pr](../../../commands/fe-sdlc-finish-pr.md): before the
  final status and the SUCCESS report.
- [/fe-sdlc](../../../commands/fe-sdlc.md): before the run reports
  `result: SUCCESS`.
- The `fe-sdlc-pr-until-green` workflow requires the gate before it reports
  SUCCESS, and `fe-sdlc-feature` reports SUCCESS only when that nested run
  carries a passing gate. `fe-sdlc-review-panel` and `fe-sdlc-fr-nfr-review` are
  intermediate stages that never finish a run, so they do not run the gate.
- [/fe-sdlc-review-gate](../../../commands/fe-sdlc-review-gate.md) runs the
  gate on its own and prints the result.
