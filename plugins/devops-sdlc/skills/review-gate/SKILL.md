---
name: review-gate
description: Use when a task or pull request is about to finish and must first pass the shared six-reviewer gate - required before any finish step, close-out record, ready-for-review mark or DONE report. Runs the FR/NFR, code, security, performance, architecture and QA/ops reviewers in isolated sessions on the head commit, loops fixes through the implementer until all six pass or five rounds end as BLOCKED, and proves the result with review_gate_check.py. Not for writing requirements or for fixing findings (use the implementer agent).
---

# Review gate

## Profile keys consumed

None. The gate reads no profile key; the plugin-specific mapping lives in
[the plugin lens map](references/plugin-lenses.md).

## Purpose

Every plugin ends a run with a finish or close-out step. That step is blocked
until six independent reviewers have each passed the current head commit. The
gate is defined once and shipped identically in every plugin; only the lens map
differs per plugin.

## Reviewers

| Role id | Agent | Routed model | Scope |
| --- | --- | --- | --- |
| `fr-nfr` | `gate-fr-nfr-reviewer` | opus | Every FR/NFR READY with evidence, 0 GAP, every PARTIAL carries an owner decision |
| `code` | `gate-code-reviewer` | opus | Correctness, architecture boundaries, tests, readability, docs drift |
| `security` | `gate-security-reviewer` | opus | Vulnerability search plus re-verification of earlier findings |
| `performance` | `gate-performance-reviewer` | opus | Hot paths, DB round trips, load-test thresholds, regressions against a baseline |
| `architecture` | `gate-architecture-reviewer` | opus | C4 or workspace model, ADRs, layer boundaries |
| `qa-ops` | `gate-qa-ops-reviewer` | opus | e2e, contract and parity checks, deploy config, docs |

Orchestration and verification run on opus. Every fix goes to the plugin's
implementer agent, which runs on sonnet.

## Isolation

- Run each reviewer in its own dedicated Claude session when the host can start
  one, for example a fresh `claude -p --model <model>` process or a remote
  session. Otherwise run it as an isolated subagent through the Task or Agent
  tool with the matching gate agent.
- The reviewer prompt carries only: the repository, the base sha, the head sha,
  the requirement source path, and the lens map
  [references/plugin-lenses.md](references/plugin-lenses.md). Two inputs may be
  added: that reviewer's own `mode` (`full` or `delta`) with its
  `reviewed_commit` for a delta re-run, and, for the security reviewer, its
  earlier finding ids as bare ids for re-verification.
- Never pass the implementer's summary, conclusions, earlier prose or any other
  reviewer's verdict.
- The reviewer reads the code fresh and answers in the reply format of
  [the record format](references/record-format.md).

## Loop

0. Before computing or reserving a new round, run `<checker command> check` on
   the record for the current head (see [Checker command](#checker-command)):
   - exit 0: reuse the record, render the table and spend no round;
   - the check fails, with exit 1 or 2, only because the record was transcribed
     wrongly: correct it (see
     [Corrections](references/record-format.md#corrections)) and check again; no
     round is spent;
   - exit 2, or any exit code other than 0 and 1, while a record file exists for
     the head: stop (the exit 2 rule below);
   - no record: start the next round;
   - exit 1: go on at step 4 with that record, before any round is computed or
     reserved and before the cap is applied.
1. Run every reviewer that needs a verdict on the head commit, in parallel: each
   one without an entry on this head that passes the check. A reviewer
   whose latest entry passed the check, on an earlier head, runs in delta mode
   (`reviewed_commit..head` only), every other one in full mode (after a rejected
   record every one, see [Rounds](#rounds)).
2. Collect each reply into the record.
3. Run the checker at once, before anything is routed. Exit 0: the gate passes. A
   transcription error: correct it and check again, in the same round. Otherwise
   exit 2, or any exit code other than 0 and 1: stop; route nothing and push
   nothing.
4. Exit 1: first close what needs no code change, on the same head and in the same
   round. A condition that was verified or that the owner accepted gets `resolved`
   and `evidence` (see [Conditions](references/record-format.md#conditions)); then
   check again. If that exits 0, the gate passes with no push.
5. Still exit 1:
   - route every `FAIL` finding and every open condition to the plugin's
     implementer agent (sonnet), push the fix and start the next round on the new
     head;
   - an entry that is missing, or that fails only because the reviewer's own reply
     breaks the record format, the reviewer could not run or an owner decision was
     missing that is recorded now, with nothing to fix in the code: that reviewer
     runs again on the same head in full mode, as the next round, with no fix and
     no push;
   - with both kinds, the push comes first and that reviewer runs again on the new
     head in full mode.
   Step 5 applies only when the round of the record is below 5, whether step 0
   found the record or this run wrote it; at round 5 the run ends as `BLOCKED`
   with no fix and no push.
   When a finding or condition can be closed only by an owner decision that is
   not recorded (a code change cannot close it), nothing is routed. Then, or
   when the implementer changes nothing, there is no next round: the run ends as
   `BLOCKED` at the current round and names that decision or fix as the next
   action.
6. Rounds are capped at 5 (see [Rounds](#rounds)). A failing round 5 ends the
   run as `BLOCKED` with the last failing verdicts.

Exit 2 is not a failing round. Unless it is a transcription error or the step 0
check while no record exists for the head (there is then only no passing record),
the run stops as `BLOCKED` at the current round: no fix task, no reviewer re-run,
no push and no new round (exit 2 prints no `FAIL` or `RERUN` line). This also
holds for an unreadable record that an earlier run left behind. The blocking
finding is the checker's single `REVIEW_GATE_ERROR` line. A human repairs the
cause it names and runs the gate again; the record is never edited to pass, and a
rejected record is set aside as [Rounds](#rounds) says. A run that the reuse
check stops names the highest round it can read from the records (at least 1), or
the count in the attempts ledger where the lens map makes that the counter.

An exit code other than 0, 1 and 2 (the checker crashed, was killed or did not
start) is handled like exit 2. Without a `REVIEW_GATE_ERROR` line, the blocking
finding names the exit code.

## Rounds

One rule for every plugin:

- A target is one pull request or, before it exists, one branch. Once a pull request exists the
  `target` is `PR #<n>`; before it exists it is `branch <name>`. Each target gets
  at most 5 gate rounds, counted by the record's `round` field (1 to 5). The
  checker rejects any other value.
- Rounds already recorded for `branch <name>` count towards `PR #<n>` for that
  branch's pull request: the next round is the highest `round` across both
  targets plus 1, so opening the pull request never restarts the count.
- A new head commit never resets the count: round 2 on a new head is still round 2
  of the same target. Records for any other `target` never count towards it.
- Reuse comes before counting ([Loop](#loop) step 0). The 5-round cap applies only
  when no passing record exists for the head, and only to starting a round: a
  failing record of the head goes through step 4 first.
- A rejected record, after an exit 2 stop, is set aside by a human only. It is
  kept, never edited or deleted: rename `<head-sha>.json` to
  `<head-sha>.round-<n>.rejected` in the same directory, `<n>` being the highest
  of the `round` in the file and the rounds that the reports of the stopped runs on
  this head name (with neither, one more than the highest readable round, at most
  5), and run the gate again. There is no record for the head now, so the
  next round starts, with every reviewer in full mode. That round is the highest
  of the readable records and of the `.rejected` files whose commit is the head or
  one of its ancestors, plus one. A rejected round stays spent; with round 5 spent
  no round is left and the maintainer decides. A new commit alone does not give
  the round back either: the same counting applies. Where the lens map makes an
  attempts ledger the counter, only that ledger counts, and it already holds the
  rejected round.
- A failing round 5 ends the run as `BLOCKED`. The plugin stops and a human
  decides what happens next. The plugin must not start round 6, must not edit
  `round` to get under the cap and must not open a fresh target to restart the
  count.

## Record

The record is JSON at `$(git rev-parse --git-dir)/review-gate/<head-sha>.json`.
It sits inside the git directory, so it is never committed or pushed and the
private evidence stays local. Its fields, the allowed verdict strings, the
routing defaults and the reviewer reply format are in
[the record format](references/record-format.md).

## Checker command

Run the checker with the exact command that the plugin lens map
[references/plugin-lenses.md](references/plugin-lenses.md) gives under its
"Checker command" heading. That command fixes the interpreter and the script
path for the plugin; never substitute an interpreter or path of your own. Below,
`<checker command>` stands for that command. Both subcommands take the record and
the full 40-hex head sha:

```bash
<checker command> check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
<checker command> render --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
```

`check` exit 0 prints `REVIEW_GATE: PASS (6/6 on <sha12>)`. Exit 1 prints one
`REVIEW_GATE_FAIL: <role>: <reason>` line per failure, at most 20 per role and
then `REVIEW_GATE_FAIL: <role>: and <n> more`, and, when a reviewer fails, a
`REVIEW_GATE_RERUN: <roles>` line naming the reviewers to run again. Exit 2 prints
`REVIEW_GATE_ERROR: <reason>` on stderr: an unreadable or invalid record, bad
arguments or a `--head` that is not 40 lowercase hex characters (see
[Checker](references/record-format.md#checker)).

`render` prints the public Markdown table for the pull request body or the
close-out record, and only when the record passes `check` for that head; otherwise
it exits 1 with no table. The table shows validated values only (role, agent,
verdict, model name), the escaped and capped session and summary, and never the
evidence, conditions or findings of any role.

## Rules

- The record format is closed: only documented keys, every required field filled
  in, `branch <name>` or `PR #<n>` as the target. Finding `severity` is exactly
  `blocking` or `non-blocking`, and a passing entry holds `non-blocking` findings
  only. A security `PASS` has `0 open`, no findings and no conditions; open
  items need `PASS WITH CONDITIONS` (one condition each) or `FAIL`. All rules
  are in [the record format](references/record-format.md).
- A security vulnerability's details never go into a PR body, a comment or a
  commit message. Only the counts-only summary is public.
- Private detail stays local. Escalation and `BLOCKED` text, and any iteration
  log or progress comment, carry only `REVIEW_GATE_FAIL` lines, the checker's
  single `REVIEW_GATE_ERROR` line on exit 2 and finding ids and roles, never
  security finding text. The implementer reads the detail from the local record.
- Every PARTIAL FR or NFR needs a recorded owner decision.
- The finish step is blocked on a non-zero check. Never edit the record to make
  it pass; on exit 1 and on exit 2 go on as the [Loop](#loop) says. Correcting a transcription error, so that the record
  matches the reviewer's reply exactly, is not such an edit and not a new round;
  verdicts, counts, findings and conditions are never changed beyond the reply
  (see [Corrections](references/record-format.md#corrections)).
- `resolved` and its `evidence` record a verification or an owner acceptance and
  are not a change of the reply (see
  [Conditions](references/record-format.md#conditions)).
- A reviewer that cannot run is `FAIL` with the reason, never a skipped role.

## Output contract

End with `## Review Gate: PASS` or `## Review Gate: BLOCKED`, followed by:

- the rendered table;
- the rounds used, as `rounds: <n>/5` (the record's `round`);
- for `BLOCKED`, the failing roles with their reasons and the next action
  (usually the owner decision or fix that is missing); after an exit 2 stop, the
  `REVIEW_GATE_ERROR` line instead of roles and table.
