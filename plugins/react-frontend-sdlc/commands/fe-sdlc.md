---
description: "Run the full frontend SDLC loop end-to-end: setup-check, issue, plan, implement, review, qa, finish-pr — gated transitions, resumable, loop-safe"
argument-hint: "[task-description | issue-URL]"
---

# /fe-sdlc — end-to-end orchestrator (FR-1)

Drives the full stage sequence with gated transitions: a stage starts
only when the prior stage's exit condition is verifiably met. The run
is resumable (stage detected from artifacts, never restarted from
scratch), every stage is bounded by its own 5-iteration guard, and the
run always ends in one of exactly two states — SUCCESS or ESCALATED —
each with the structured run report below.

## Inputs

- The argument: a task description (a few sentences) or an existing
  issue URL — handed to stage 1 unchanged.
- Stage 0 IS the profile/preflight validation, so it is this command's
  first action (the "validate-profile first" rule, fulfilled by the
  stage itself).

## Procedure

### Stage table (FR-1)

| #   | Stage       | Delegates to                   | Exit condition                                                                                            | Guard                                                                  |
| --- | ----------- | ------------------------------ | --------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------- |
| 0   | setup-check | profile + preflight validation | valid `.claude/react-sdlc.yml`, preflight fresh                                                           | halt → instruct `/fe-sdlc-setup` (never auto-generate profile in-loop) |
| 1   | issue       | `/fe-sdlc-issue`               | GitHub issue URL exists with testable AC                                                                  | 5 iterations                                                           |
| 2   | plan        | `/fe-sdlc-plan`                | `specs/` chain complete, readiness PASS                                                                   | 5 iterations                                                           |
| 3   | implement   | `/fe-sdlc-implement`           | Ralph `EXIT_SIGNAL` success, all stories done                                                             | 5 iterations + circuit breaker                                         |
| 4   | review      | `/fe-sdlc-review`              | zero new findings in last gate iteration; a11y gate clean                                                 | 5 iterations                                                           |
| 5   | qa          | `/fe-sdlc-qa`                  | QA verdict PASS — visual + E2E + Lighthouse + a11y (FAIL routes back to stage 3)                          | 5 iterations                                                           |
| 6   | finish-pr   | `/fe-sdlc-finish-pr`           | CI green + FR/NFR gate green on the head + 0 unresolved AI review comments + review gate PASS on the head | 5 iterations (FR/NFR gate: 3, review gate: 5)                          |

### Resumability — artifact → stage detection

On every invocation, FIRST detect the current stage instead of
restarting: resume at the first stage (in order 0→6) whose exit
condition is not yet met.

**Durable issue detection (FR-1 resumability):** stage-1 resume MUST
NOT key on the transient `ISSUE_URL:` stdout line — that line does not
survive across sessions, so relying on it would re-enter create mode
and open a duplicate. Instead, query the durable GitHub-side signal:

```bash
gh issue list --state open --label react-frontend-sdlc \
  --json number,url,title,body --limit 100
```

If a managed issue already covers the task argument (title/problem
overlap), the issue stage is satisfied — adopt that URL and skip to
stage 2. Only when no managed issue matches does the run enter stage 1,
and stage 1 itself (`/fe-sdlc-issue`) repeats this dedup search before
creating, so a duplicate cannot be opened even on a racing re-run.

| Observed state                                                                                         | Resume at                              |
| ------------------------------------------------------------------------------------------------------ | -------------------------------------- |
| profile invalid/missing or preflight stale                                                             | stage 0 → HALT: "run `/fe-sdlc-setup`" |
| no managed open issue (`gh issue list --label react-frontend-sdlc` matching the task)                  | stage 1                                |
| issue exists; `specs/<slug>/` incomplete or readiness not PASS                                         | stage 2                                |
| readiness PASS; stories not all done (no Ralph `EXIT_SIGNAL` success)                                  | stage 3                                |
| stories done; no zero-findings review-stage record (or a11y gate not clean)                            | stage 4                                |
| review clean; QA verdict absent                                                                        | stage 5                                |
| review clean; QA verdict FAIL (loop-back, stage 3 budget remaining)                                    | stage 3                                |
| QA PASS; PR missing, checks not green, or comments unresolved                                          | stage 6                                |
| QA PASS; `BMAD FR/NFR Review Gate` status missing or red on the current PR head                        | stage 6                                |
| QA PASS; no passing review-gate record for the current PR head (`review_gate_check.py check` non-zero) | stage 6                                |
| finish-pr exit condition met (review gate PASS on the head included)                                   | nothing to do → SUCCESS report         |

### Stage 0 — setup-check

Run `"${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"` and
`"${CLAUDE_PLUGIN_ROOT}/scripts/setup-preflight.sh"`. Either failing
HALTS the run with the instruction to run `/fe-sdlc-setup`. This command
NEVER generates or regenerates the profile itself — setup is a human
decision point (FR-1).

### Stages 1–6 — gated delegation

For each stage in order, starting at the detected resume point:

1. Announce the stage and its guard counter (`stage <name>,
iteration <n>/5`).
2. Execute the stage by following the named command's full procedure
   (its own Inputs/Procedure/Loop/Guard/Escalation contract applies
   inside the stage).
3. **Gate check**: after the stage reports done, VERIFY its exit
   condition independently (e.g. re-read the issue, re-check
   `readiness.md`, re-run the review/a11y gate, re-run `gh pr checks`) —
   a stage's own success claim is not the gate; the verified condition
   is.
4. Only then start the next stage. On verification failure, the stage
   is not done: consume one more of its iterations or escalate at the
   guard.

### Review gate (final, blocking)

Stage 6 ends with the [review gate](../skills/review-gate/SKILL.md): six
isolated reviewers on the final head, required before this command may
report `result: SUCCESS` or post any close-out. `/fe-sdlc-finish-pr` runs it
as its step 6; the run then re-verifies the record independently (the stage's
own claim is not the gate):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
```

On exit 1 the run is not SUCCESS: re-enter stage 6 at its step 6, which goes on
with that record as said below. Only when that record still exits 1 at round 5,
or stage 6 itself escalates, does the run end ESCALATED, never SUCCESS. On any checker exit code other than 0 and 1 of
an existing record (not a transcription error, which is corrected and
checked again in the same round) it stops at the current round, with no fix
task, reviewer re-run or new round: `blocking_finding` is the checker's single
`REVIEW_GATE_ERROR` line, a human repairs the cause it names and runs the gate
again, and the record is never edited to pass. Only exit 2 of the reuse check while no record exists
for the head means no passing record: re-enter stage 6 at its step 6, where the
round starts normally. Any other code apart from 0 and 1 stops at once, and the
next action is to make the check command run. Any push
after the check changes the head and invalidates it, so the gate is re-run on
the new head before the report. The gate has 5 rounds per PR in total, counted
by the record's `round` and never reset by a new head; round 6 is never
started, and a failing round 5 escalates. Before computing a new round, `check`
the record for the current head: on exit 0 reuse it (render the table, spend no
round); on any checker exit code other than 0 and 1 while a record file exists for the head, stop as the exit 2
rule above says, with no new round. A run that the reuse check stops names the highest round it can read from the records (at least 1), or the count in the attempts ledger where the lens map makes that the counter. The cap applies only when no passing record
exists for the head, and only to starting a round. A record of the head that exits 1 starts no round: go on at step 4 of the review-gate skill's Loop with that record, before any round is computed or reserved and before the cap is applied; if it still exits 1, step 5 applies when its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push. The
target is `PR #<n>` once a PR exists, else `branch <name>`; `branch <name>`
rounds count toward that branch's `PR #<n>` (next = highest across both + 1,
`.rejected` files counted too: review-gate skill, Rounds). The mandatory accessibility gate and the
FR/NFR gate stay in force; the review gate is additional. The final run
report carries the `render` table (rendered with `--head "$(git rev-parse HEAD)"`).

### QA loop-back rule

A stage-5 FAIL verdict routes back to stage 3 with the QA report
attached. The re-entry CONSUMES stage 3's remaining iteration budget —
counters are never reset by loop-backs. If stage 3's budget is already
exhausted, the run ends ESCALATED.

### Ralph circuit breaker

A breaker trip inside stage 3 is terminal for the run: emit the
ESCALATED report immediately. NEVER reset, restart around, or tamper
with the breaker (NFR-6) — surface it.

## Loop & exit condition

The run loops over stages with gated transitions as above. Run-level
exit condition: **finish-pr exit condition met** — stage 6's
"CI green + FR/NFR gate green on the head + 0 unresolved AI review comments +
review gate PASS on the head" — then SUCCESS. The only
other terminal state is ESCALATED (guard breach, breaker trip, or
unmet setup-check). Both produce the final run report.

## Iteration guard

Each stage keeps its OWN `MAX_ITERATIONS=5` counter, tracked for the
whole run and restated on every stage turn. Counters survive
loop-backs (the QA→implement route does not refresh stage 3's budget).
There is no run-level iteration cap beyond the per-stage guards — the
stage budgets bound the run.

## Failure escalation

On any guard breach, breaker trip, setup-check halt, or BLOCKED review gate, emit the
canonical stage escalation block (from the failing stage) followed by
the final run report with `result: ESCALATED`.

### Final run report (both exit paths)

```text
=== SDLC RUN REPORT ===
task: <task text or issue URL>
result: SUCCESS | ESCALATED
stages:
| stage | iterations used | exit condition | met |
|---|---|---|---|
| setup-check | - | valid profile, preflight fresh | yes/no |
| issue | <n>/5 | GitHub issue URL exists with testable AC | yes/no |
| plan | <n>/5 | specs/ chain complete, readiness PASS | yes/no |
| implement | <n>/5 (+breaker state) | Ralph EXIT_SIGNAL success, all stories done | yes/no |
| review | <n>/5 | zero new findings in last gate iteration; a11y gate clean | yes/no |
| qa | <n>/5 (loop-backs: <k>) | QA verdict PASS — visual + E2E + Lighthouse + a11y | yes/no |
| finish-pr | A <a>/5, B <b>/5, C <c>/3, D <d>/5 | CI green + FR/NFR gate green on the head + 0 unresolved AI review comments + review gate PASS on the head | yes/no |
artifacts: <issue URL> | <SPECS_DIR> | <PR URL>
review_gate: <the review_gate_check.py render table, or BLOCKED with the failing roles or, on any checker exit code other than 0 and 1, the REVIEW_GATE_ERROR line>
degrade_notes: <every NFR-4 note collected across stages, or none>
escalation: <the failing stage's === SDLC ESCALATION === block, when ESCALATED>
=== END ===
```
