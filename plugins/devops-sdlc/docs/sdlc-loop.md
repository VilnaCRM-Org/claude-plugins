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

## Flow

```text
0 setup-check -> 1 issue -> 1b branch -> 2 plan -> Gate 1 -> 3 implement -> 4 review -> 5 qa -> 6 finish-pr -> result record
5 qa FAIL        -> fix story appended to epics.md -> 3 implement
4 review finding -> one remediation task           -> 3 implement
6 counter C      -> gate findings                   -> 3 implement
any stage        -> guard exhausted, blocker, invalid profile or 4 hour timeout -> ESCALATED record
```

Gate 1 is the label `gate-1-approved`, set by a maintainer; stage 3 starts only when it is verified. An invalid or missing profile ends the run with the message "run /do-sdlc-setup on the default branch and commit the result"; the loop never runs setup.

## Counters and the ledger

Every stage has `MAX_ITERATIONS=5`. Stage 6 keeps the counters A (5), B (5), C (3), W (6), R (3) and P (3). A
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
