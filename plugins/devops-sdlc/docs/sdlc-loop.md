# The SDLC loop

`/do-sdlc` is the team lead of the stage machine. It takes an issue URL or an issue number and nothing else, runs
stages 0 to 6 by reading and following each stage file (a slash command cannot call another), and ends on every path
with one result record posted to the issue and, when it exists, the pull request. The same run is available as the
`sdlc-orchestrator` agent, which a sibling team lead plugin dispatches with the issue URL or number as its only input.

## Stage table

Each exit string is byte-identical in the stage command, in the stage table of `commands/do-sdlc.md` and in this table. `tests/test_do_sdlc_command.py` compares the three locations.

| Stage | Command | Exit string |
| --- | --- | --- |
| 0 setup-check | `do-sdlc-setup` (checked by the team lead, never run in the loop) | `profile valid and governance block present` |
| 1 issue | `do-sdlc-issue` | `issue exists with at least three testable acceptance criteria and the managed label` |
| 1b branch | the team lead, through git | `branch checked out from the default branch` |
| 2 plan | `do-sdlc-plan` | `planning bundle complete for the chosen scale and readiness check passed` |
| 3 implement | `do-sdlc-implement` | `all stories implemented and the Ralph exit signal is true` |
| 4 review | `do-sdlc-review` | `review verdict PASS and the FR/NFR gate status is success on head` |
| 5 qa | `do-sdlc-qa` | `QA verdict PASS with every gate passed` |
| 6 finish-pr | `do-sdlc-finish-pr` | `PR ready: CI green on head, comments resolved, FR/NFR status success` |
| result | `do-sdlc` | `result record posted with status SUCCESS or ESCALATED` |

The standalone command `do-sdlc-review-gate` is not a stage of the table: it runs the review gate described below on its own.
Its exit string is `review gate passed: six reviewers PASS on the head SHA`.

## Flow

```text
0 setup-check -> 1 issue -> 1b branch -> 2 plan -> Gate 1 -> 3 implement -> 4 review -> 5 qa -> 6 finish-pr -> result record
5 qa FAIL        -> fix story appended to epics.md -> 3 implement
4 review finding -> one remediation task           -> 3 implement
6 counter C      -> gate findings                   -> 3 implement
6 review gate    -> failing role findings           -> platform-implementer -> push -> 6 again on the new head
6 review gate    -> check not 0 or 1 on the record  -> ESCALATED record at the current round
any stage        -> guard exhausted, blocker, invalid profile or 4 hour timeout -> ESCALATED record
```

Gate 1 is the label `gate-1-approved`, set by a maintainer; stage 3 starts only when it is verified. An invalid or missing profile ends the run with the message "run /do-sdlc-setup on the default branch and commit the result"; the loop never runs setup.

## The review gate

The shared review gate is a required, blocking step of every finish path. Six independent reviewers (`gate-fr-nfr-reviewer`, `gate-code-reviewer`, `gate-security-reviewer`, `gate-performance-reviewer`, `gate-architecture-reviewer` and `gate-qa-ops-reviewer`)
each read the head commit in their own session, as the [review-gate skill](../skills/review-gate/SKILL.md) and its [lens map](../skills/review-gate/references/plugin-lenses.md) describe.
The gate is additional to the stage 4 review, the FR/NFR status and the QA gates, and it is final.

- Where it runs: inside stage 6, after the last code change is pushed and every other condition of the ready mark holds on the head, and before `gh pr ready`. The team lead checks the record again on the reported head before it writes a `SUCCESS` record.
- What blocks: `review_gate_check.py check` with a non-zero exit. The pull request stays a draft, no `SUCCESS` record is written, and on exit 1 the `REVIEW_GATE_FAIL` lines with the finding ids and roles are the blocking finding;
  escalation, `BLOCKED` and iteration text never carries security finding text. A new push changes the head and invalidates the pass, so the gate runs again on the new head.
- Exit 1: what needs no code change is closed first (a verified or owner-accepted condition) and checked again. An
  entry that is missing, or that fails only because the reviewer's own reply breaks the record format, the reviewer
  could not run or an owner decision was missing that is recorded now, with nothing to fix in the code, has that
  reviewer run again on the same head as the next round, with no fix and no push;
  other failures go to `platform-implementer`, below round 5 only.
  When a finding or condition can be closed only by an owner decision that is not recorded (a code change cannot close
  it), nothing is routed. Then, or when the implementer changes nothing, there is no next round: the run ends as
  `ESCALATED` at the current round and names that decision or fix as the next action.
- Exit 2, or any exit code other than 0 and 1: on an existing record, other than a transcription error (corrected and checked again in the same round), the run ends `ESCALATED` at the current round, with no fix task, reviewer re-run or new round. The blocking finding is the checker's single `REVIEW_GATE_ERROR` line;
  a human repairs the cause it names and runs the gate again, and the record is never edited to pass. Without a
  `REVIEW_GATE_ERROR` line (the checker crashed, was killed or did not start), name the exit code; the next action
  is to make the check command run. A `PASS` from a run that exits non-zero never counts. Exit 2 of the reuse check
  while no record exists for the head only means no passing record: the round starts normally. Any other non-zero exit of that check with no record starts no round: the run stops as on an existing record.
- Reuse: run `review_gate_check.py check` on the record for the current head first; on exit 0 reuse it (render it,
  spend no round, no new `attempts.json` reservation). The five-round cap applies only when no passing record exists
  for the head, and only to starting a round. A record of the head that exits 1 starts no round: go on at step 4 of
  the review-gate skill's Loop with that record, before any round is computed or reserved and before the cap is
  applied; if it still exits 1, step 5 applies when its round is below 5, and at round 5 the run ends `ESCALATED` with no fix and no push.
  Nothing is reserved before step 5 needs the next round.
- Target: the record `target` is `PR #<n>` once a pull request exists, `branch <name>` before it; the `attempts.json` key of stage `review-gate` is always `branch <name>` (the head branch), so opening the pull request restarts nothing and no counts are merged.
- Rounds: five per branch, counted under the stage key `review-gate` in `attempts.json` and equal to the `round` of the record (1 to 5), never reset by a new head and never followed by a sixth.
- Round counter: separate from the counters A, B, C, W, R and P. A finding that is left for a code change, as the Exit 1 rule above says, goes to `platform-implementer`, the command commits and pushes the fix, and the next round starts on the new head. A fifth failing round ends the run `ESCALATED` with the maintainer as owner.
- Record: `do-sdlc-finish-pr` and `do-sdlc-review-gate` write it (`do-sdlc` and `sdlc-orchestrator` hold no `Write` and delegate it) with `plugin` `devops-sdlc`, `target` `PR #<n>` (or `branch <name>` before a pull request), the `round`, a `mode` per reviewer and a counts-only security summary; `render` always takes `--head "$(git rev-parse HEAD)"`.
- Output: the table of `review_gate_check.py render` goes into the pull request body under `## Review gate` and into the close-out. The security row carries counts only; the details stay in the local record `$(git rev-parse --git-dir)/review-gate/<head-sha>.json`, which is never committed or pushed.
- Record: a `SUCCESS` result record lists the gate `review-gate` with outcome `passed`, and `result_record.py validate` rejects one without it.

## Counters and the ledger

Every stage has `MAX_ITERATIONS=5`. Stage 6 keeps the counters A (5), B (5), C (3), W (6), R (3) and P (3). The review gate rounds (five, key `review-gate`) are kept beside them. A
loop-back consumes the budget of the stage it re-enters, and no counter and no tripped Ralph circuit breaker is ever
reset in a run. The adjacent `attempts.json` is the only counter authority; the local ledger `target/do-sdlc/ledger/<N>-<slug>.json` mirrors the counters that it holds. After each stage
`state_comment.py sync` mirrors it into the issue comment that starts with `<!-- do-sdlc-state -->`, which holds
`COUNTERS`, `DONE_STAGE`, `RESUME_STAGE`, `BLOCKED_STAGE`, `GATE1` and the scale decision.

## Resume

A run that was interrupted at any stage reads the comment with `state_comment.py resume` and continues at
`RESUME_STAGE` with the counters unchanged. A stage record is valid when its head SHA is an ancestor of HEAD; review
and QA need equality with HEAD; finish-pr is re-derived live from the pull request, the checks and the statuses. A
second run on a finished task creates no duplicate branch, pull request, issue or comment and changes nothing. When
`gh` is unreachable the cache copy `target/do-sdlc/state/<N>-<slug>.json` serves and a degrade note is kept.

## The result record

Every run ends with `result_record.py render` and `post`, which validates the record before it is posted (see [the
record format](result-record.md)). With a valid profile and a pull request the post passes `--profile
.claude/devops-sdlc.yml --base <PR base SHA> --head <head SHA>`. On the setup-failure path, without a valid profile,
or when the run escalates before any pull request exists, the `ESCALATED` record is posted without `--profile`,
`--base` and `--head`. Whenever the record was rendered with `--mcp-log target/do-sdlc/mcp-calls.jsonl`, every post form
repeats `--mcp-log` with the same path, because the post refuses a record that carries an `mcp` summary without it. The
render flags `--components` and `--best-practices` are passed only when the selection and the best-practice line exist.
A setup failure and a run older than 4 hours both still post an `ESCALATED` record that names
the stage. The team lead reads `extensions.devops-sdlc.components` and `mcp` of the record.

## Time budget

No foreground call exceeds 600 seconds: every `make`, `git commit` and `git push` of a stage runs in the background,
logs under `target/do-sdlc/logs/` and is polled at most every 30 seconds. The whole run has 4 hours of wall clock,
counted from `target/do-sdlc/started-<N>.txt`, which a resumed run keeps.
