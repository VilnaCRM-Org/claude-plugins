---
description: "Run the six-reviewer review gate on a pull request or the checked-out branch head and print the verdict table: FR/NFR, code, security, performance, architecture and QA/ops must all pass before any finish step"
argument-hint: "[--pr <n>] [--base <ref>]"
---

# /fe-sdlc-review-gate — six-reviewer gate on the head commit

The standalone form of the review gate that `/fe-sdlc-finish-pr` and `/fe-sdlc`
require before they finish. It runs the
[review-gate skill](../skills/review-gate/SKILL.md) on the checked-out head: six
reviewers (`fr-nfr`, `code`, `security`, `performance`, `architecture`,
`qa-ops`), each in its own isolated session or subagent, each reading the code
fresh and receiving only the repository, the base and head commits, the
requirement source and the plugin's lens map. The gate is additional to
`/fe-sdlc-review` and the mandatory accessibility gate, and final: a PR is not
ready until it passes on the current head commit.

## Inputs

- First action (stage contract): run

  ```bash
  "${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"
  ```

  On exit 1, ABORT and instruct the user to run `/fe-sdlc-setup`.
- The target: `--pr <n>`, else the current branch's PR (`gh pr view`), else the
  current branch against the default branch (`--base <ref>` overrides the base).
- `specs/<slug>/` — the requirement source for the `fr-nfr` reviewer.
- The lens map:
  `${CLAUDE_PLUGIN_ROOT}/skills/review-gate/references/plugin-lenses.md`.

## Procedure

1. Resolve the base and head commits (`git rev-parse HEAD` is the head). The
   working tree must be clean and pushed; otherwise report BLOCKED with the
   dirty or unpushed state.
2. Reuse first: before computing or reserving a new round, run `check` on the
   record for the current head
   (`$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json`,
   `--head "$(git rev-parse HEAD)"`); on exit 0 reuse it (go to step 4, spend no
   round).
   On exit 2 while a record file exists for the head, stop as the exit 2 rule
   below says, with no new round.
   Otherwise follow the review-gate skill: run the six gate reviewers in isolated
   sessions and collect the verdicts into the record under
   `$(git rev-parse --git-dir)/review-gate/`. Route every `FAIL` finding and
   open condition to a `react-implementer` subagent (Task tool). The
   implementer runs no git: this command commits the remediation (hooks
   enabled) and pushes it, which changes the head, so each push starts the next
   round on the new head. Every record carries `plugin` `react-frontend-sdlc`,
   `target` (`PR #<n>` when a PR exists, else `branch <name>`), the `round`, a
   `mode` per reviewer and a counts-only security summary. Rounds are counted per
   target: read the highest `round` of the earlier records for the same `target`
   under that directory and continue from it; a new head never resets it. The
   target is `PR #<n>` once a PR exists and `branch <name>` before; rounds
   recorded for `branch <name>` count toward that branch's `PR #<n>` (next =
   highest across both + 1). A
   reviewer that passed the previous head re-runs in `delta` mode with its
   `reviewed_commit`; a reviewer that failed or had an open condition runs in
   `full` mode.
3. Verify the record on the current head:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
   ```

   Exit 1 is BLOCKED for this head: below round 5, re-run the roles named on the
   `REVIEW_GATE_RERUN:` line; at round 5, stop (see Failure escalation). Exit 2
   on an existing record stops the run as
   BLOCKED at the current round: no fix task, reviewer re-run or new round.
   `blocking_finding` is the checker's single `REVIEW_GATE_ERROR` line; a
   human repairs the cause it names and runs the gate again, and the record is
   never edited to pass. The exit 2 of the step 2 reuse check while no record
   exists for the head only means no passing record: the round starts normally.
   An exit code other than 0, 1 and 2 is handled like exit 2; without a `REVIEW_GATE_ERROR` line, name the exit code.
   A transcription error is corrected instead, as the Corrections section of the record format says, and checked again in the same round.
4. Print the verdict table (a failing check has none; after an exit 2 stop,
   print the `REVIEW_GATE_ERROR` line instead):

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" render --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
   ```

## Loop & exit condition

Exit condition: `review_gate_check.py check` exits 0 on the current head
(`## Review Gate: PASS`). Any push after the check invalidates it; the head
changes, so the gate runs again.

## Iteration guard

`MAX_ITERATIONS=5` — `review_gate <n>/5`, where `n` is the record's `round` for
this target. The 5 rounds are per target in total, never reset by a new head or a
re-run of this command. A failing round 5 ends the run as BLOCKED and round 6 is
never started. The cap applies only when no passing record exists for the head;
a passing record on the head is reused without a new round.

## Failure escalation

BLOCKED emits the canonical block and stops:

```text
=== SDLC ESCALATION ===
stage: review-gate       iteration: <n>/5
exit_condition: review_gate_check.py check exits 0 on the head
status: NOT MET
blocking_finding: <the REVIEW_GATE_FAIL lines, or on exit 2 the single REVIEW_GATE_ERROR line, and finding ids with roles; never security finding text>
iteration_log: <one line per round>
recommended_action: <the owner decision or fix that is missing>
=== END ===
```

End with `## Review Gate: PASS` or `## Review Gate: BLOCKED`, the rendered
table (a failing check has none; after an exit 2 stop: the `REVIEW_GATE_ERROR`
line, no table), and `rounds: <n>/5`. A security vulnerability's details never go into
the table, a PR comment or a commit message.
