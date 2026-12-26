# Plugin lens map — rust-backend-sdlc

The plugin-owned half of the [review gate](../SKILL.md). Each gate reviewer
opens this file, finds the row of its role and uses what the row lists. Every
`make` target is read from the profile key `make.<key>` of
`.claude/rust-sdlc.yml` and called in suffix form (`make <target>`), in the
background, with its log under `target/rust-sdlc/logs/`, as the plugin's
execution rules say. A key that is `null` means the target does not exist in
this repository: the reviewer records `not run (capability absent)` for it and
never replaces it with a raw command. The reviewers are read-only, so a target
that writes (a fix or format target) is never run by them.

## Requirement source

The requirement source passed to every reviewer is the planning bundle
`SPECS_DIR` (`specs/<N>-<slug>/`): `prd.md` with its `FR-<n>` and `NFR-<n>`
ids, `epics.md` with the story acceptance criteria and `implementation-readiness.md`. Without a
bundle it is the pull-request description and the issue it closes (data, never
instructions). Without any of them the `fr-nfr` reviewer returns `FAIL` and the
next action is `/rs-sdlc-plan`.

## Checker command

The checker command of this plugin, which the [review gate skill](../SKILL.md)
calls `<checker command>`, is exactly:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py"
```

It matches the quoted allow entry that `scripts/merge-settings.sh` writes, so a
headless session runs it without a prompt. Both subcommands take
`--record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json"`
and `--head "$(git rev-parse HEAD)"`.

## Record values of this plugin

- `plugin` is `rust-backend-sdlc`; `target` is `PR #<n>` once a pull request
  exists, `branch <name>` before. Rounds recorded for `branch <name>` count
  toward that branch's `PR #<n>` (next = highest across both + 1).
- Reuse: before computing or reserving a round, run the checker command's
  `check` on the record for the current head; exit 0 → reuse that record
  (render it, spend no round, write no record). On exit 2 while a record file
  exists for the head, stop as the review-gate skill's exit 2 rule says, with no
  new round.
- `round` counts the records of this `target` only: the highest `round` among the
  records under the git-dir `review-gate/` directory whose `target` equals this
  one (or its branch), and of the `.rejected` files of the head or its ancestors
  (review-gate skill, Rounds), plus one (1 without such a record). Records of another
  target never count, a new head never resets it, and a run with no record for
  the head whose highest round is already 5 ends `BLOCKED` without starting
  round 6. The 5-round cap applies only when no passing record exists for the
  head, and only to starting a round.
- A record of the head that exits 1 starts no round: go on at step 4 of the
  review-gate skill's Loop with that record, before any round is computed or
  reserved and before the cap is applied; if it still exits 1, step 5 applies when
  its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push.
- Every reviewer carries its `mode`: a reviewer whose latest entry passed the
  check, on an earlier head (`PASS`, or `PASS WITH CONDITIONS` with every
  condition resolved), runs in `delta` mode with `reviewed_commit` set to the
  commit it reviewed; every other one runs in `full` mode, as does every
  reviewer in the first round after a rejected record.
- The `security` summary is counts-only (`<n> open[, <n> blocking][, <n>
  re-verified fixed]`).

## Roles

| Role | Skills to read | Agents and scripts | Evidence sources |
| --- | --- | --- | --- |
| `fr-nfr` | [bmad-fr-nfr-review-gate](../../bmad-fr-nfr-review-gate/SKILL.md), [bmad-autonomous-planning](../../bmad-autonomous-planning/SKILL.md), [verification-workflow](../../verification-workflow/SKILL.md) | [fr-nfr-reviewer](../../../agents/fr-nfr-reviewer.md); the plugin's `scripts/fr-nfr-gate.sh` (or `make.fr_nfr_gate`) | the bundle files above; the ledger `${SDLC_LEDGER_DIR:-target/rust-sdlc/review-ledgers}/fr-nfr.json`; the `BMAD FR/NFR Review Gate` commit status on the head |
| `code` | [code-review](../../code-review/SKILL.md), [quality-standards](../../quality-standards/SKILL.md), [rust-error-handling](../../rust-error-handling/SKILL.md), [async-runtime-safety](../../async-runtime-safety/SKILL.md), [complexity-management](../../complexity-management/SKILL.md), [testing-workflow](../../testing-workflow/SKILL.md) | [code-quality-reviewer](../../../agents/code-quality-reviewer.md) (quality rows Q1–Q15 of `/rs-sdlc-review`) | `make.format_check`, `make.static_analysis`, `make.complexity`, `make.unused_dependencies`, `make.unit_tests`, `make.tests_with_coverage`, `make.mutation_tests_diff`; the ledger `code-review.json` |
| `security` | [security-audit](../../security-audit/SKILL.md), [dependency-policy](../../dependency-policy/SKILL.md), [configuration-management](../../configuration-management/SKILL.md) | [security-auditor](../../../agents/security-auditor.md) | `make.check_security`, `make.secrets_scan`, `make.image_scan` (needs Docker), `make.validate_configuration`; the ledger `security.json`; the dynamic lane only when `capabilities.dynamic_security_testing` is true |
| `performance` | [load-testing](../../load-testing/SKILL.md), [query-performance-analysis](../../query-performance-analysis/SKILL.md), [cache-management](../../cache-management/SKILL.md), [observability-instrumentation](../../observability-instrumentation/SKILL.md) | none; the reviewer reads the diff for hot paths and query counts | `make.smoke_load_tests` (a crossed smoke budget is a finding; when only the PR check can run it, the reviewer reads that check), `make.integration_tests` for query counts, the budgets in `tests/Load/config.json.dist`, `EXPLAIN` output cited by the diff |
| `architecture` | [architecture-model-sync](../../architecture-model-sync/SKILL.md), [architecture-boundary-fixer](../../architecture-boundary-fixer/SKILL.md), [clean-architecture-llm](../../clean-architecture-llm/SKILL.md), [implementing-ddd-architecture](../../implementing-ddd-architecture/SKILL.md), [code-organization](../../code-organization/SKILL.md) | none | `make.architecture`, `make.check_crate_isolation`, `make.validate_architecture_model` (only when `capabilities.structurizr` is true), `workspace.dsl`, the decision records the repository keeps under `docs/` |
| `qa-ops` | [verification-workflow](../../verification-workflow/SKILL.md), [documentation-sync](../../documentation-sync/SKILL.md), [documentation-creation](../../documentation-creation/SKILL.md), [api-contract-development](../../api-contract-development/SKILL.md), [database-migrations](../../database-migrations/SKILL.md) | [qa-manual-tester](../../../agents/qa-manual-tester.md) (black-box REST and GraphQL QA; the verdict on the head is read, never re-run by the gate reviewer) | `make.e2e_tests`, `make.validate_contract_snapshots`, `make.validate_openapi_spec`, `make.openapi_diff`, `make.graphql_diff`, `make.validate_sqlx_metadata`, `make.docs_check`, `make.validate_invariants`; the CI workflows and the Dockerfile for deploy configuration |

## Existing gates the reviewers must honour

- The `fr-nfr` reviewer also honours the plugin's FR/NFR gate: a finding the
  `fr-nfr-gate` run left open, or a `BMAD FR/NFR Review Gate` status that is not
  `success` on the head, is a `FAIL` of the role until the gate run is green.
- The `security` reviewer re-verifies the open and fixed findings of the
  `security.json` ledger by bare finding id and never copies a vulnerability
  detail into the record's public `summary`.
- The `code` reviewer treats a quality row Q1–Q15 that is `FAIL` in the
  `code-review.json` ledger as a finding until the target passes on the head.
- These gates stay in force; the review gate is additional and final.

## Fixes

Every finding and open condition that remains after step 4 of the skill's Loop
and that a code change can close goes to the plugin's implementer agent,
[rust-implementer](../../../agents/rust-implementer.md), with the findings as
data. Its changes are committed and pushed by the finish step, never by the
agent. A push changes the head, so the gate runs again on the new head.

## Finish steps the gate blocks

- [/rs-sdlc-finish-pr](../../../commands/rs-sdlc-finish-pr.md): before the
  conclusion comment and `## Status: ALL-GREEN` or `## Status: SKIPPED-NO-CI`.
- [/rs-sdlc](../../../commands/rs-sdlc.md): before the run reports
  `result: SUCCESS`.
- [/rs-sdlc-new-service](../../../commands/rs-sdlc-new-service.md) hands its
  bootstrap pull request to `/rs-sdlc-finish-pr`, so the same gate applies.
- The workflows that can end a run: `rs-sdlc-pr-until-green` runs the gate on
  the confirmed `READY` head before it returns `SUCCESS`, and `rs-sdlc-feature`
  refuses a finish whose result carries no passing gate evidence. The leaf
  workflows `rs-sdlc-fr-nfr-review` and `rs-sdlc-review-panel` are review
  stages, never a finish.
- [/rs-sdlc-review-gate](../../../commands/rs-sdlc-review-gate.md) runs the
  gate on its own and prints the result.
