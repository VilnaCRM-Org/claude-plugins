---
description: "Run the shared six-reviewer review gate on a PR or branch: FR/NFR, code, security, performance, architecture and QA/ops, looped through php-implementer until all six pass or BLOCKED"
argument-hint: "[pr-number | branch]"
allowed-tools: ["Bash", "Read", "Write", "Glob", "Grep", "Task"]
---

# /sdlc-review-gate — standalone review gate

Runs the [review-gate skill](../skills/review-gate/SKILL.md) on its own. The
same gate is a blocking prerequisite of `/sdlc-finish-pr` and `/sdlc`; use
this command to run it early, or to re-run it after a manual push. It is
additional to `/sdlc-review` and the per-stage reviewers, and final: a PR is
not ready until it passes on the current head commit.

## Inputs

- First action (stage contract): run

  ```bash
  "${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"
  ```

  On exit 1, ABORT and instruct the user to run `/sdlc-setup`.
- The target: the `pr-number` or `branch` argument, else the current
  branch's PR (`gh pr view`), else the current branch against the default
  branch. Target identity: `PR #<n>` once a PR exists, else
  `branch <name>`; rounds recorded for `branch <name>` count toward that
  branch's `PR #<n>`.
- `specs/<slug>/` — the requirement source for the `fr-nfr` reviewer.
- The lens map: `${CLAUDE_PLUGIN_ROOT}/skills/review-gate/references/plugin-lenses.md`.

## Procedure

1. Resolve the base and head commits (`git rev-parse HEAD` is the head).
   Check out the target branch if the argument names another one. The
   working tree must be clean and pushed; otherwise report BLOCKED with
   the dirty or unpushed state.
2. Reuse first: run the `check` command from step 3 on the record for the
   current head; on exit 0 reuse it (go to step 4, spend no round). The
   5-round cap in the iteration guard applies only when no passing record
   exists for the head, and only to starting a round.
   A check that fails only because the record was transcribed wrongly is corrected (Corrections in the record format) and run again: no round is spent.
   A record of the head that exits 1 starts no round: go on at step 4 of the review-gate skill's Loop with that record, before any round is computed or reserved and before the cap is applied; if it still exits 1, step 5 applies when its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push.
   On exit 2, or any exit code other than 0 and 1, while a record file exists for the head, stop as the exit 2 rule
   below says, with no new round. A run that the reuse check stops names the highest round it can read from the records (at least 1), or the count in the attempts ledger where the lens map makes that the counter.
   With no record for the head, follow the review-gate skill: run the six
   gate reviewers that need a verdict in isolated sessions, collect the verdicts into the record under
   `$(git rev-parse --git-dir)/review-gate/` (the only path this command
   writes with `Write`), and check it (step 3)
   before anything is routed. Only on exit 1, in the order step 3 gives, route every `FAIL`
   finding and open condition to a `php-implementer` subagent (Task
   tool). This command commits and pushes that remediation (the implementer
   runs no git), which changes the head, so each push starts the next
   round on the new head.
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
   Exit 2, or any exit code other than 0 and 1,
   on an existing record stops the run as
   BLOCKED at the current round: no fix task, reviewer re-run or new round.
   `blocking_finding` is the checker's single `REVIEW_GATE_ERROR` line, or, when there is none, the exit code; a
   human repairs the cause named and runs the gate again, and the record is
   never edited to pass. Exit 2 of the step 2 reuse check while no record
   exists for the head only means no passing record: the round starts normally;
   any other code apart from 0 and 1 stops at once: make the check command run.
   An exit code other than 0, 1 and 2 is handled like exit 2. A `PASS` printed by a run with a non-zero exit never counts. Without a `REVIEW_GATE_ERROR` line (a crash), name the exit code and make the check command run before running the gate again.
   A transcription error is corrected instead, as the Corrections section of the record format says, and checked again in the same round.
4. Print the result table (a failing check has none; after a stop on any exit other than 0 and 1,
   print the `REVIEW_GATE_ERROR` line instead, or, when there is none, the exit code):

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" render --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
   ```

## Loop & exit condition

Exit condition: `review_gate_check.py check` exits 0 on the current head
(`## Review Gate: PASS`). Any push after the check invalidates it; the
record is keyed by head sha, so a new head needs a new run.

## Iteration guard

`MAX_ITERATIONS=5` per target (`PR #<n>`, or `branch <name>` before the PR exists; branch rounds count toward the PR): one iteration is
one gate round (reviewers, then the implementer fix and push). The counter
`<n>` is the record's `round` for this target: before starting, read the
highest `round` among the records under `$(git rev-parse --git-dir)/review-gate/`
whose `target` matches and the `.rejected` files of the head or its ancestors (review-gate skill, Rounds) and use that plus one (1 when none), taking the highest across `branch <name>`
and `PR #<n>` for the same branch. A new head or a
new invocation never resets it. Restate `review_gate iteration <n>/5` every
turn. A failing round 5 ends the run as BLOCKED; never start round 6, edit
`round`, or open a fresh target to restart the count.

## Failure escalation

On a failing round 5, any exit code other than 0 and 1 of the check on an existing record (step 3),
or a missing requirement source, emit the
canonical report and stop:

```text
=== SDLC ESCALATION ===
stage: review-gate       iteration: <n>/5
exit_condition: review_gate_check.py exits 0 on the current head
status: NOT MET
blocking_finding: <first failing role and its REVIEW_GATE_FAIL reason; on any exit other than 0 and 1 the single REVIEW_GATE_ERROR line, or the exit code when there is none>
iteration_log: <one line per round: failing roles + finding ids>
recommended_action: <human next step, e.g. owner decision for a PARTIAL requirement>
=== END ===
```

The report, `iteration_log` and any progress comment carry only
`REVIEW_GATE_FAIL` lines, the checker's single `REVIEW_GATE_ERROR` line on
any exit other than 0 and 1 (or, when there is none, the exit code) and finding ids and roles, never security finding text.
