---
description: "Create or update the PR, drive the CI-fix and comment-resolution loops until checks are green and zero review comments remain unresolved, then require the six-reviewer review gate to pass on the head commit"
argument-hint: "[pr-number]"
---

# /sdlc-finish-pr — PR finishing loops (FR-8)

Stage 6 of the SDLC loop. Two independent bounded loops finish the PR:
`ci-fixer` until all checks are green, and `pr-comment-resolver` until
zero review comments remain unresolved. Each loop keeps its OWN
iteration counter. A third, final step — the review gate — must then
pass on the pushed head before the PR is reported finished. Every missing external capability degrades with a
report instead of failing (NFR-4).

## Inputs

- First action (stage contract): run

  ```bash
  "${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"
  ```

  On exit 1, ABORT and instruct the user to run `/sdlc-setup`.
- The PR: the `pr-number` argument, or the current branch's PR
  (`gh pr view`); if none exists yet, step 1 creates it.
- `specs/<slug>/` — the planning chain the PR description links to.
- Profile keys: `ci.provider` and `ci.required_checks` (CI loop and its
  degrade), `review.coderabbit` (comment-source selection).

## Procedure

1. **PR create/update** — first resolve the PR and its state with
   `gh pr view --json state,url,number` (or `gh pr view <pr-number>`
   when the argument is given):

   - **No PR for the branch** — create it: `gh pr create` with a
     spec-linked description: the issue URL, links to the `specs/<slug>/`
     artifacts, the implemented-stories summary, and the
     acceptance-criteria checklist. If `gh pr create` FAILS (gh
     unauthenticated/unavailable, no remote, branch not pushed, etc.),
     that is a blocking finding — escalate with the verbatim error and
     the named remediation (do NOT proceed to push to a branch with no
     PR).
   - **Open PR** — refresh the description with `gh pr edit` instead,
     then continue to step 2.
   - **MERGED or CLOSED PR** — a finished PR is a blocking finding:
     escalate immediately and do NOT edit the PR or push to its branch
     (the branch may be deleted, and editing/pushing a merged or closed
     PR has no defined bounded outcome). Tell the user the PR is already
     `<state>` and that finishing is complete or the PR must be reopened
     before re-running.

   Any blocking finding in this step emits the canonical escalation
   block below with `blocking_finding: PR <state>/create-failure` and
   stops — it never enters the counter-A or counter-B loops.

2. **CI fix loop — counter A** — degrade check first: if the profile's
   `ci.provider` is `null`, or the PR reports no checks at all, SKIP
   this loop with the note "CI stage skipped: no checks configured"
   and treat the CI half of the exit condition as satisfied-with-report
   (NFR-4 — a degrade path never loops and never hard-fails).

   Otherwise dispatch the `ci-fixer` agent (Task tool): it polls
   `gh pr checks`; for each failing check, fetches the failure logs
   (`gh run view --log-failed`), diagnoses the root cause, and fixes the
   CAUSE in the working tree — never suppressing findings, never editing
   quality thresholds (governance-protected). The agent runs NO git and
   returns exactly one of its four contract statuses
   (`ALL-GREEN | FIXES-READY | SKIPPED-NO-CI | BLOCKED`); handle each
   with a bounded outcome:

   - `ALL-GREEN` — nothing to fix; the CI half of the exit condition is
     satisfied. Leave counter A as-is and continue to step 3.
   - `FIXES-READY` — working-tree edits await commit/push. THE COMMAND
     commits the working-tree fixes and pushes, then re-polls
     `gh pr checks`. That command-owned commit-push-repoll is one
     iteration of counter A (`ci_fix iteration <a>/5`). Re-dispatch and
     loop until every check (at minimum the profile's
     `ci.required_checks`) is green, or counter A is exhausted →
     escalate.
   - `SKIPPED-NO-CI` — the agent hit the degrade path at dispatch time
     (the PR turned out to have zero checks even though `ci.provider`
     was non-null). Treat the CI half as satisfied-with-report exactly
     like the up-front degrade above, record the degrade note, and
     continue to step 3. Consumes no counter-A iteration.
   - `BLOCKED` — no progress is possible (e.g. `gh` unauthenticated, or
     no PR exists; see ci-fixer Degrade paths). This is NOT a counter-A
     breach and never loops: escalate immediately with the agent's
     verbatim blocking finding and its recommended action
     (`blocking_finding: ci-fixer BLOCKED — <reason>`). Do NOT commit or
     push on a `BLOCKED` return.

3. **Comment source selection** — if `review.coderabbit` is true (or
   any AI reviewer app posts review comments on the PR), the PR's own
   threads are the comment source. Otherwise (no reviewer app), select
   the degraded source: `pr-comment-resolver` itself runs
   `ai-review-loop.sh --diff-base <default-branch> --max-iterations 1`
   each pass and treats its findings as the comment set to resolve
   (NFR-4). Never run `ai-review-loop.sh` directly from this command:
   the agent is the single owner of the degrade source, so the loop
   runs exactly once per iteration and every fix it applies stays
   inside counter B's accounting. Record the substitution as a degrade
   note in the final report and name the selected source in the step-4
   dispatch prompt.

4. **Comment resolution loop — counter B** — dispatch the
   `pr-comment-resolver` agent (Task tool). Its Task prompt must carry
   the PR number, the default branch name, the current counter-B
   iteration number (`comment_resolution iteration <b>/5` — this
   command owns counter B; the agent cannot derive `<b>` itself, and
   without it the agent's exhaustion escalation can never fire
   truthfully), and the comment source selected in step 3. Increment
   `<b>` in the prompt on every re-dispatch so the agent's counter
   resumes rather than resets. The single source of truth for what is
   unresolved:

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/get-pr-comments.sh" --pr <n> --unresolved-only --json
   ```

   For every unresolved thread the agent applies a working-tree code fix
   OR posts a reasoned reply (via `gh`) — never a silent dismissal — then
   marks the thread resolved. The agent runs NO git: code fixes land in
   the working tree and its report flags `push required: yes`. When it
   returns with `push required: yes`, THE COMMAND commits the code fixes
   and pushes (replies are already posted by the agent via `gh` and need
   no push), then re-fetches. One command-owned
   resolve-commit-push-refetch cycle is one iteration of counter B
   (`comment_resolution iteration <b>/5`). Loop until the script reports
   zero unresolved threads (degraded source: the agent reports
   `AI_REVIEW_VERDICT: PASS`), or counter B is exhausted → escalate.

   Pushes made while resolving comments can re-trigger CI: after
   counter B completes with new pushes, re-check `gh pr checks` once —
   on regression, re-enter the CI loop if counter A still has budget,
   otherwise escalate.

5. **Review gate (blocking, counter C)** — after the last code change is
   pushed and both loops have exited, run the
   [review-gate skill](../skills/review-gate/SKILL.md) on the PR head
   (six isolated reviewers: FR/NFR, code, security, performance,
   architecture, QA/ops). Run the check below before anything is routed
   and, only on exit 1 in the order given there, route every `FAIL` finding and open condition
   to `php-implementer`; this command commits and pushes the fix, then
   re-polls `gh pr checks` once (re-enter counter A if it regressed and
   has budget) and re-runs the gate on the new head. Each gate round is
   one iteration of counter C (`review_gate iteration <c>/5`). C is the
   `round` of the records for this PR (`target` `PR #<n>`) under
   `$(git rev-parse --git-dir)/review-gate/`: the next round is the highest
   existing `round`, `.rejected` files of the head or its ancestors included
   (review-gate skill, Rounds), plus one (1 when none), counting rounds recorded for
   `branch <name>` before the PR existed toward `PR #<n>` (highest across
   both targets, plus one). Reuse first: before computing or reserving a
   round, run the checker `check` command below on the record for the
   current head; on exit 0 reuse that record (render it, spend no round,
   and do not touch C).
   A check that fails only because the record was transcribed wrongly is corrected (Corrections in the record format) and run again: no round is spent.
   A record of the head that exits 1 starts no round: go on at step 4 of the review-gate skill's Loop with that record, before any round is computed or reserved and before the cap is applied; if it still exits 1, step 5 applies when its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push.
   On exit 2, or any exit code other than 0 and 1, while a record file exists for the head, stop as the exit 2 rule
   below says, with no new round. A run that the reuse check stops names the highest round it can read from the records (at least 1), or the count in the attempts ledger where the lens map makes that the counter.
   The 5-round cap applies only when no passing
   record exists for the head, and only to starting a round. C is never reset by a new head
   or a new invocation, and after a failing round 5 the run is BLOCKED —
   never start round 6. Write each record with `plugin`
   `php-backend-sdlc`, that `target` and `round`, a `mode` per reviewer and
   a counts-only `security` summary (see the
   [lens map](../skills/review-gate/references/plugin-lenses.md#checker-command)).
   Then run:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
   ```

   Run it at once after the replies are collected, before anything is routed.
   Non-zero exit is BLOCKED. On exit 1, first close what needs no code change (a verified or owner-accepted condition gets `resolved` and `evidence`) and check again: exit 0 then passes with no push.
   Still exit 1: an entry that is missing, or that fails only because the reviewer's own reply breaks the record format, the reviewer could not run or an owner decision was missing that is recorded now, with nothing to fix in the code, has that reviewer run again on the same head in full mode as the next round, with no fix and no push (with findings or open conditions too, the push comes first and that reviewer runs again on the new head in full mode).
   Otherwise, with rounds of C left, route the
   findings and re-run the gate as above; when the failing round is round 5,
   escalate with `blocking_finding: review-gate BLOCKED — <failing roles>`, with no
   fix and no push.
   When a finding or condition can be closed only by an owner decision that is
   not recorded (a code change cannot close it), nothing is routed. Then, or
   when the implementer changes nothing, there is no next round: the run ends
   as `BLOCKED` at the current round and names that decision or fix as the
   next action.
   Exit 2, or any exit code other than 0 and 1, on an existing
   record escalates at the current round of C, with no fix task,
   reviewer re-run or new round: `blocking_finding` is the checker's single
   `REVIEW_GATE_ERROR` line, or, when there is none, the exit code; a human repairs the cause named and runs the
   gate again, and the record is never edited to pass. Exit 2 of the reuse
   check while no record exists for the head only means no passing record: the
   round starts normally; any other code apart from 0 and 1 stops at once: make the check command run. Escalation text carries only `REVIEW_GATE_FAIL`
   lines, that `REVIEW_GATE_ERROR` line and finding ids and roles, never
   security finding text.
   A transcription error is corrected instead, as the Corrections section of the record format says, and checked again in the same round.
   An exit code other than 0, 1 and 2 is handled like exit 2. A `PASS` printed by a run with a non-zero exit never counts. Without a `REVIEW_GATE_ERROR` line (a crash), name the exit code and make the check command run before running the gate again.
   A push after
   the gate invalidates it (the head changed), so any later push reruns
   the gate. On exit 0, refresh the PR description with `gh pr edit`,
   appending the output of `review_gate_check.py render --record
   "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json"
   --head "$(git rev-parse HEAD)"`
   as the "Review gate" table (security row is counts-only). The
   existing `fr-nfr-reviewer`, `code-quality-reviewer` and
   `security-auditor` results stay required; the gate is additional and
   final. The PR is never marked ready, and SUCCESS is never reported,
   without a passing gate on the current head.

6. **Final status** — SUCCESS when checks are green (or CI was
   skipped-with-report), zero comments remain unresolved AND the review
   gate passed on the current head. If ANY
   degrade path was taken, the status is SUCCESS-WITH-REPORT and the
   summary lists every degrade note. Always print: PR URL, checks
   state, unresolved count, counters used (`A <a>/5`, `B <b>/5`, `C <c>/5`),
   the review-gate table (a failing check has none; after a stop on any exit other than 0 and 1, the
   `REVIEW_GATE_ERROR` line instead, or, when there is none, the exit code), degrade notes.

## Loop & exit condition

Two independent loops, re-checked per their own iterations: counter A
re-polls checks, counter B re-fetches unresolved threads. The review
gate (step 5, counter C) runs once both have exited and repeats on
every new head. Exit
condition (FR-1 stage table): **CI green + 0 unresolved AI review
comments + review gate PASS on the current head** — where "CI green" is satisfied-with-report when no checks
exist, and the agent-run `ai-review-loop.sh` substitutes as the
comment source when no reviewer app exists (NFR-4).

## Iteration guard

THREE separate counters, `MAX_ITERATIONS=5` EACH: `ci_fix <a>/5`,
`comment_resolution <b>/5` and `review_gate <c>/5`. Restate the active
counter every turn. Budgets are independent — spending one never
consumes another, and exhausting any one escalates. Counter C is the
exception to "restart per invocation": it is read from the record's `round`
for this PR, so a rerun resumes it.

## Failure escalation

Escalate — emit the canonical report and stop — on ANY of: any
counter breaching (A, B or C); an exit 1 of `review_gate_check.py check`
at the end of counter C, or any exit code other than 0 and 1 of it on an existing record at any
round (both after any transcription correction); a step-1 PR-state/create blocking finding (merged,
closed, or `gh pr create` failure); or a `ci-fixer` `BLOCKED` return in
step 2. The escalation is identical in form for every case; the
`blocking_finding` line names the cause, and the `iteration` line
carries whatever counter values had been reached (all `0/5` for a
pre-loop step-1/step-2 block):

```text
=== SDLC ESCALATION ===
stage: finish-pr         iteration: A <a>/5, B <b>/5, C <c>/5
exit_condition: CI green + 0 unresolved AI review comments + review gate PASS
status: NOT MET
blocking_finding: <cause — which loop breached + first unresolved item, OR "PR <state>/create-failure", OR "ci-fixer BLOCKED — <reason>", OR "review-gate BLOCKED — <failing roles>", OR on any review-gate exit other than 0 and 1 the single REVIEW_GATE_ERROR line, or the exit code when there is none>
iteration_log: <one line per iteration, all counters>
recommended_action: <human next step>
=== END ===
```
