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
   A check that fails only because the record was transcribed wrongly is corrected (Corrections in the record format) and run again: no round is spent.
   A record of the head that exits 1 starts no round: go on at step 4 of the review-gate skill's Loop with that record, before any round is computed or reserved and before the cap is applied; if it still exits 1, step 5 applies when its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push.
   On any checker exit code other than 0 and 1 while a record file exists for the head, stop as the exit 2 rule
   below says, with no new round. A run that the reuse check stops names the highest round it can read from the records (at least 1), or the count in the attempts ledger where the lens map makes that the counter.
   With no record for the head, follow the review-gate skill: run the six gate reviewers in isolated
   sessions and collect the verdicts into the record under
   `$(git rev-parse --git-dir)/review-gate/`, and check it (step 3) before
   anything is routed. Only on exit 1, in the order step 3 gives, route every `FAIL` finding and
   open condition to a `react-implementer` subagent (Task tool). The
   implementer runs no git: this command commits the remediation (hooks
   enabled) and pushes it, which changes the head, so each push starts the next
   round on the new head. Every record carries `plugin` `react-frontend-sdlc`,
   `target` (`PR #<n>` when a PR exists, else `branch <name>`), the `round`, a
   `mode` per reviewer and a counts-only security summary. Rounds are counted per
   target: read the highest `round` of the earlier records for the same `target`
   under that directory and the `.rejected`
   files of the head or its ancestors (review-gate skill, Rounds) and continue from it; a new head never resets it. The
   target is `PR #<n>` once a PR exists and `branch <name>` before; rounds
   recorded for `branch <name>` count toward that branch's `PR #<n>` (next =
   highest across both + 1). A reviewer whose latest entry passed the check, on an earlier head,
   re-runs in `delta` mode with its `reviewed_commit`; every other one runs in
   `full` mode, except in the first round after a rejected record (every reviewer `full`).
3. Verify the record on the current head:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
   ```

   Run it at once after the replies are collected, before anything is routed.
   On exit 1, first close what needs no code change (a verified or owner-accepted condition gets `resolved` and `evidence`) and check again: exit 0 then passes with no push.
   Still exit 1: an entry that is missing, or that fails only because the reviewer's own reply breaks the record format, the reviewer could not run or an owner decision was missing that is recorded now, with nothing to fix in the code, has that reviewer run again on the same head in full mode as the next round, with no fix and no push (with findings or open conditions too, the push comes first and that reviewer runs again on the new head in full mode).
   Otherwise, below round 5, fix and push (step 2) and start the next round on
   the new head: the roles on the `REVIEW_GATE_RERUN:` line in full mode, the
   others in delta mode. At round 5, stop in every case (see Failure
   escalation): exit 1 is BLOCKED for this head.
   When a finding or condition can be closed only by an owner decision that is
   not recorded (a code change cannot close it), nothing is routed. Then, or
   when the implementer changes nothing, there is no next round: the run ends
   as `BLOCKED` at the current round and names that decision or fix as the
   next action.
   Any checker exit code other than 0 and 1
   on an existing record stops the run as
   BLOCKED at the current round: no fix task, reviewer re-run or new round.
   `blocking_finding` is the checker's single `REVIEW_GATE_ERROR` line; a
   human repairs the cause it names and runs the gate again, and the record is
   never edited to pass. Only exit 2 of the step 2 reuse check while no record exists for the head means no passing record: the round starts. Any other code apart from 0 and 1 stops at once; the next action is to make the check command run.
   Without a `REVIEW_GATE_ERROR` line (the checker crashed or did not start), name the exit code; the next action is to make the check command run.
   A transcription error is corrected instead, as the Corrections section of the record format says, and checked again in the same round.
4. Print the verdict table (a failing check has none; after an error-exit stop,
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
never started. The cap applies only when no passing record exists for the head,
and only to starting a round; a passing record on the head is reused without a new
round, and a failing one goes on as step 2 says.

## Failure escalation

BLOCKED emits the canonical block and stops:

```text
=== SDLC ESCALATION ===
stage: review-gate       iteration: <n>/5
exit_condition: review_gate_check.py check exits 0 on the head
status: NOT MET
blocking_finding: <the REVIEW_GATE_FAIL lines, or on any checker exit code other than 0 and 1 the single REVIEW_GATE_ERROR line, and finding ids with roles; never security finding text>
iteration_log: <one line per round>
recommended_action: <the owner decision or fix that is missing>
=== END ===
```

End with `## Review Gate: PASS` or `## Review Gate: BLOCKED`, the rendered
table (a failing check has none; after an error-exit stop: the `REVIEW_GATE_ERROR`
line, no table), and `rounds: <n>/5`. A security vulnerability's details never go into
the table, a PR comment or a commit message.
