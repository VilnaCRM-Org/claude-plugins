---
description: "Create or update the PR and drive CI, the FR/NFR gate, review comments and the six-reviewer gate until all pass"
argument-hint: "[slug | PR-URL]"
---

# /fe-sdlc-finish-pr — PR finishing loops (FR-8)

Stage 6 of the SDLC loop. Three independent bounded loops finish the PR,
and the six-reviewer review gate closes it:
`ci-fixer` until all checks are green, the BMAD FR/NFR gate until its
`BMAD FR/NFR Review Gate` commit status is green on the current head, and
`pr-comment-resolver` until zero review comments remain unresolved. Each
loop keeps its OWN iteration counter. Counter A owns every check EXCEPT
the `BMAD FR/NFR Review Gate` status: a red gate is never handed to
`ci-fixer`, it is routed through counter C. The FR/NFR gate is **mandatory for
every PR** — spec-planned or not — and has no degrade path: a PR whose
head lacks a green gate status is never finished. The
[review gate](../skills/review-gate/SKILL.md) is the final blocking step
(step 6): no SUCCESS report, ready-for-review mark or PR close-out is produced
until it passes on the current head, and it has no degrade path either. Every
other missing external capability degrades with a report instead of failing
(NFR-4).

## Inputs

- First action (stage contract): run

  ```bash
  "${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"
  ```

  On exit 1, ABORT and instruct the user to run `/fe-sdlc-setup`.
- The PR: the `slug | PR-URL` argument, or the current branch's PR
  (`gh pr view`); if none exists yet, step 1 creates it. A `PR-URL`
  resolves the PR directly; a `slug` names the `specs/<slug>/` planning
  chain and the PR is resolved from the current branch.
- `specs/<slug>/` — the planning chain the PR description links to.
- Profile keys: `ci.provider` and `ci.required_checks` (CI loop and its
  degrade), `review.coderabbit` (comment-source selection),
  `make.pr_comments` (unresolved-thread source; script substitutes when
  `null`), `make.ai_review_loop` (degraded comment source; script
  substitutes when `null`).

## Procedure

1. **PR create/update** — first resolve the PR and its state with
   `gh pr view --json state,url,number` (or `gh pr view <PR-URL>` when a
   PR-URL argument is given; a `slug` argument selects the
   `specs/<slug>/` chain and the PR is still the current branch's):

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

   The `BMAD FR/NFR Review Gate` status is excluded from this loop — the
   sensor reports it as `fr_nfr`, never in its CI `failing` list — and is
   handled by counter C (the `GATE` route in step 5).

   Otherwise dispatch the `ci-fixer` agent (Task tool): it polls
   `gh pr checks`; for each failing check, fetches the failure logs
   (`gh run view --log-failed`), diagnoses the root cause, and fixes the
   CAUSE in the working tree — never suppressing findings (no
   `eslint-disable` / `@ts-ignore`), never editing quality thresholds
   (governance-protected), never softening a workflow. The agent runs NO
   git and returns exactly one of its four contract statuses
   (`ALL-GREEN | FIXES-READY | SKIPPED-NO-CI | BLOCKED`); handle each
   with a bounded outcome. A required check that passes only once review
   threads are resolved is not a red check for this loop: do not dispatch
   `ci-fixer` for it alone; it is confirmed green after step 4 resolves.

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
   threads are the comment source. When a reviewer app is installed but
   has posted nothing for the current head (automatic review paused,
   draft detected, rate limited), request it once through the bundled
   cadence-aware script before falling back — a reviewer that has not
   run is a missing review, not a clean one:

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/request-ai-reviews.sh" --pr <n>
   ```

   Read its `REQUESTED:` / `WAIT:` / `SKIPPED:` lines: wait for a
   requested bot's review (two to five minutes), respect a `WAIT:`
   interval instead of re-mentioning, and treat a `SKIPPED:` reviewer
   (paused subscription, diff above CodeRabbit's changed-file limit,
   status-check bot) as absent — record the reason as a degrade note.
   `/fe-sdlc-request-reviews` documents the full flow. Otherwise (no
   reviewer app, or every reviewer skipped or silent), select
   the degraded source: `pr-comment-resolver` itself runs the AI review
   loop resolved from `make.ai_review_loop`
   (`ai-review-loop.sh --diff-base <default-branch> --max-iterations 1`
   when the key is `null`) each pass and treats its findings as the
   comment set to resolve (NFR-4). Never run the AI review loop directly
   from this command: the agent is the single owner of the degrade
   source, so the loop runs exactly once per iteration and every fix it
   applies stays inside counter B's accounting. Record the substitution
   as a degrade note in the final report and name the selected source in
   the step-4 dispatch prompt.

4. **Comment resolution loop — counter B** — dispatch the
   `pr-comment-resolver` agent (Task tool). Its Task prompt must carry
   the PR number, the default branch name, the current counter-B
   iteration number (`comment_resolution iteration <b>/5` — this
   command owns counter B; the agent cannot derive `<b>` itself, and
   without it the agent's exhaustion escalation can never fire
   truthfully), and the comment source selected in step 3. Increment
   `<b>` in the prompt on every re-dispatch so the agent's counter
   resumes rather than resets. The single source of truth for what is
   unresolved is the comment-listing command resolved from
   `make.pr_comments` (the bundled script substitutes when the mapping
   is `null`):

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/get-pr-comments.sh" --pr <n> --unresolved-only --json
   ```

   For every unresolved thread the agent applies a working-tree code fix
   OR posts a reasoned reply (via `gh`) — never a silent dismissal. A thread with a fix is resolved only on the pushed green head; a declined or answered thread, where nothing was changed, is resolved right after the reply.
   The next pass of this same loop resolves a fixed thread. The agent runs NO git: code fixes land in
   the working tree and its report flags `push required: yes`. When it
   returns with `push required: yes`, THE COMMAND commits the code fixes
   and pushes (replies are already posted by the agent via `gh` and need
   no push), then polls `gh pr checks <n>` until none is
   pending, for at most 540 s (red checks go to the step-2 loop), and
   re-dispatches, which re-fetches and resolves. Checks still pending
   after that are another such pass. Count these passes, which only
   resolve or wait for checks, apart from the polls that wait for a
   reviewer (step 5): at most 6 of each per head, and a push resets both.
   Out of passes, escalate; a reviewer still silent after its polls is
   dropped with a degrade note. One
   exception: a required check that passes only once review threads are
   resolved is not waited for or sent to `ci-fixer` — with every other
   check green, the agent resolves and that check is then confirmed green.
   A dispatch that
   only resolves threads whose fix is already pushed, or finds their checks
   still pending, spends no iteration.
   One command-owned
   resolve-commit-push-refetch cycle is one iteration of counter B
   (`comment_resolution iteration <b>/5`). Loop until the script reports
   zero unresolved threads (degraded source: the agent reports
   `AI_REVIEW_VERDICT: PASS`), or counter B is exhausted → escalate.

   Pushes made while resolving comments can re-trigger CI: after
   counter B completes with new pushes, re-check `gh pr checks` once —
   on regression, re-enter the CI loop if counter A still has budget,
   otherwise escalate.

5. **Final status** — ready for the review gate when checks are green (or CI was
   skipped-with-report) AND the `BMAD FR/NFR Review Gate` status is
   `success` on the current head AND zero comments remain unresolved (SUCCESS
   additionally needs step 6). Confirm the
   claim with the bundled sensor rather than from memory — its `READY`
   verdict is the exit condition, and its `REVIEWER:` lines show whether
   each AI reviewer approved the current head:

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/pr-state.sh" --pr <n>
   ```

   A non-`READY` verdict is routed by its CAUSE, not by its name — the
   sensor returns `WAIT` for three different states, and conflating them
   burns counter-B budget on checks that are merely still running. Read
   the snapshot's `CI:` line and its `REVIEWER:` rows before deciding:

   - **`WAIT` with `ci: pending` (checks still running, non-empty
     `pending`/`missing`)** — a step-4 comment-resolution push
     re-triggers CI, so this is the common case here. Wait on the checks
     (`pr-state.sh --pr <n> --wait-seconds 540`) or re-enter the step-2
     loop when they come back red. Counter B is NOT touched, and no
     re-dispatch of the comment resolver happens on this path.
   - **`WAIT` with an in-flight review (a `REVIEWER:` row of status
     `REQUESTED`) and checks not pending** — a mention is already posted
     and its review is still coming; go back to step 3, which respects
     the script's `WAIT:` interval instead of re-mentioning.
   - **`WAIT` with `FR_NFR_GATE: pending`** — a repository CI job is
     running the gate on this head. Wait and re-check
     (`pr-state.sh --pr <n> --wait-seconds 540`); counter C is NOT touched,
     and the gate is not re-run locally while that job is in flight.
   - **`GATE`** — the `FR_NFR_GATE:` line reads `missing` or `failure`:
     the mandatory BMAD FR/NFR gate has not passed on this head. Run the
     gate loop pinned to the head — check out the PR branch at that
     commit with a clean tree, then
     `/react-frontend-sdlc:fe-sdlc-fr-nfr-review --pr <n> --head <sha>`
     (requirement source: `specs/<slug>/` when it exists, else the PR
     description and its linked issues). Commit and push its fixes, then
     re-check; a pushed fix is a new head, so the gate re-runs on it.
     One gate run-fix-push cycle is one iteration of counter C
     (`fr_nfr_gate iteration <c>/3`). A gate escalation (no requirement
     source, a runner that could not run, an exhausted gate counter)
     escalates this command — the gate is never skipped.
   - **`REQUEST`** — a reviewer has never reviewed this head (`NONE`,
     `STALE`, or `NOT_APPROVED` with no unresolved threads); go back to step 3 to
     post the mention.

   Either route may instead hand the PR to the
   `fe-sdlc-pr-until-green` workflow, which drives this loop unattended. If ANY
   degrade path was taken, the final status is SUCCESS-WITH-REPORT and the
   summary lists every degrade note (neither the FR/NFR gate nor the review
   gate is ever one). A `READY` verdict is not yet SUCCESS: continue to
   step 6.

6. **Review gate — counter D** — the last blocking step, run after the last
   code change is pushed and before the PR is marked ready or reported
   finished. Reuse first: before computing or reserving a new round, run the
   checker `check` on the record for the current
   head (`--record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json"
   --head "$(git rev-parse HEAD)"`); on exit 0 reuse it: render the table, write
   it to the PR body as below and spend no round.
   A check that fails only because the record was transcribed wrongly is corrected (Corrections in the record format) and run again: no round is spent.
   A record of the head that exits 1 starts no round: go on at step 4 of the review-gate skill's Loop with that record, before any round is computed or reserved and before the cap is applied; if it still exits 1, step 5 applies when its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push.
   On any checker exit code other than 0 and 1 while a record file exists for the head, stop as the exit 2 rule
   below says, with no new round. A run that the reuse check stops names the highest round it can read from the records (at least 1), or the count in the attempts ledger where the lens map makes that the counter.
   The 5-round cap applies only when no passing record exists for the head, and only to starting a round.
   With no record for the head, run the [review-gate skill](../skills/review-gate/SKILL.md)
   (lens map `skills/review-gate/references/plugin-lenses.md`; requirement
   source `specs/<slug>/`, else the PR description and its linked issues) on
   the current head. It is additional to the FR/NFR gate, the accessibility
   gate and `/fe-sdlc-review`, which stay in force. Verify the record on the
   current head before anything is routed; only on exit 1, in the order below,
   route gate findings and open conditions to `react-implementer`, and THE
   COMMAND commits and pushes the fixes:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
   ```

   A transcription error is corrected first, as the Corrections section of the
   record format says, and checked again in the same round; then:

   - Exit 0 — the gate passed on this head. Render the table with the same
     script (`render --record ... --head "$(git rev-parse HEAD)"`) and write it
     as a `## Review gate` section of the PR description (`gh pr edit`). Only now
     is the PR finished.
   - Any checker exit code other than 0 and 1 on an existing record, other than a transcription error — BLOCKED
     at the current round: no fix task, reviewer re-run or new round.
     `blocking_finding` is the checker's single `REVIEW_GATE_ERROR` line; a
     human repairs the cause it names and runs the gate again, and the record
     is never edited to pass. Only exit 2 of the reuse check while no record exists for the head means no passing record: the round starts. Any other code apart from 0 and 1 stops at once; the next action is to make the check command run.
     Without a `REVIEW_GATE_ERROR` line (the checker crashed or did not start), name the exit code; the next action is to make the check command run.
   - Exit 1 — BLOCKED for this head. On exit 1, first close what needs no code change (a verified or owner-accepted condition gets `resolved` and `evidence`) and check again: exit 0 then passes with no push.
     Still exit 1: an entry that is missing, or that fails only because the reviewer's own reply breaks the record format, the reviewer could not run or an owner decision was missing that is recorded now, with nothing to fix in the code, has that reviewer run again on the same head in full mode as the next round, with no fix and no push (with findings or open conditions too, the push comes first and that reviewer runs again on the new head in full mode).
     Otherwise, below round 5, route the findings, push,
     and run the gate again; at round 5, escalate with no fix and no push.
     When a finding or condition can be closed only by an owner decision that
     is not recorded (a code change cannot close it), nothing is routed. Then,
     or when the implementer changes nothing, there is no next round: the run
     ends as `BLOCKED` at the current round and names that decision or fix as
     the next action.
     A push after the gate
     (including the gate's own fixes)
     changes the head and invalidates the record, so re-run step 5 on the new
     head first (CI, the FR/NFR gate and comments can move), then step 6
     again.
     Counter D is the review-gate round budget of this PR: 5
     rounds in total, counted by the record's `round` for target `PR #<n>`
     (`review_gate <d>/5`, `d` = the highest round written, `.rejected` files of
     the head or its ancestors included: review-gate skill, Rounds). The target is
     `PR #<n>` once the PR exists and `branch <name>` before; rounds recorded
     for `branch <name>` count toward that branch's `PR #<n>` (next = highest
     across both + 1). It is carried across every re-run of steps 5 and 6 and a
     new head never resets it; round 6 is never started. Each record carries
     `plugin` `react-frontend-sdlc`, the `target`, the `round`, a `mode` per
     reviewer and a counts-only security summary. A reviewer whose latest entry passed the check, on an earlier head,
     re-runs in `delta` mode with its `reviewed_commit`; every other one runs in
     `full` mode, except in the first round after a rejected record (every reviewer `full`). An
     exhausted counter, or a gate that ends `## Review Gate: BLOCKED`,
     escalates with only the `REVIEW_GATE_FAIL` lines, the checker's single
     `REVIEW_GATE_ERROR` line on any checker exit code other than 0 and 1 and finding ids — the gate is never
     skipped, its record is never edited to pass and security finding text
     never leaves the local record.

   Always print: PR URL, checks state, FR/NFR gate state, review gate state
   with the rendered table (a failing check has none; after an error-exit stop, the
   `REVIEW_GATE_ERROR` line instead), unresolved count, counters used (`A <a>/5`,
   `B <b>/5`, `C <c>/3`, `D <d>/5`), degrade notes.

## Loop & exit condition

Three independent loops, re-checked per their own iterations: counter A
re-polls checks, counter B re-fetches unresolved threads, counter C
re-runs the FR/NFR gate on the current head; counter D re-runs the review
gate after them. Exit condition (FR-1 stage
table): **CI green + BMAD FR/NFR Review Gate green on the head + 0
unresolved AI review comments + review gate PASS on the head** — where "CI green" is
satisfied-with-report when no checks exist (the FR/NFR gate never is), and the agent-run AI review loop substitutes as the comment
source when no reviewer app exists (NFR-4).

## Iteration guard

FOUR separate counters: `ci_fix <a>/5` and `comment_resolution <b>/5`
(`MAX_ITERATIONS=5` each), `fr_nfr_gate <c>/3`, and `review_gate <d>/5` (rounds of this PR in total, see step 6). Restate the
active counter every turn. Budgets are independent — spending one never consumes the other, and
exhausting any one escalates.

## Failure escalation

Escalate — emit the canonical report and stop — on ANY of: any counter
breaching (A, B, C, or D); a review gate that ends BLOCKED; a step-1 PR-state/create blocking finding
(merged, closed, or `gh pr create` failure); a `ci-fixer` `BLOCKED`
return in step 2; or an escalated FR/NFR gate run (no requirement
source, a runner that could not run and post its status, a checkout not
at the PR head, or the gate's own iteration budget). The escalation is
identical in form for every case; the `blocking_finding` line names the
cause, and the `iteration` line carries whatever counter values had been
reached (`A 0/5, B 0/5, C 0/3, D 0/5` for a pre-loop step-1/step-2 block):

```text
=== SDLC ESCALATION ===
stage: finish-pr         iteration: A <a>/5, B <b>/5, C <c>/3, D <d>/5
exit_condition: CI green + BMAD FR/NFR Review Gate green on the head + 0 unresolved AI review comments + review gate PASS on the head
status: NOT MET
blocking_finding: <cause — which loop breached + first unresolved item, OR "PR <state>/create-failure", OR "ci-fixer BLOCKED — <reason>", OR "FR/NFR gate escalated — <reason>", OR "review gate BLOCKED — <failing roles>", OR on a review gate check exit other than 0 and 1 the single REVIEW_GATE_ERROR line>
iteration_log: <one line per iteration, all four counters>
recommended_action: <human next step>
=== END ===
```
