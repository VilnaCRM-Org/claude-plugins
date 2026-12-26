# The SDLC Loop

How `/fe-sdlc` drives a task from text to finished PR: seven stages with
gated transitions, per-stage iteration guards, and exactly two terminal
states — SUCCESS or ESCALATED. Stage behavior is parameterized by the
[project profile](profile-schema.md), so the one loop runs unchanged
against a React SPA, a Next.js app, or a component library — every
concrete target, threshold, and capability is resolved through the
profile's `make.*` map, `quality.*` thresholds, and `capabilities.*`
flags rather than hardcoded.

## Stage diagram

```text
user: /fe-sdlc "task text | issue URL"
  └─ stage 0 setup-check ── validate-profile.sh + setup-preflight.sh ──[invalid]──► HALT: "run /fe-sdlc-setup"
  └─ stage 1 /fe-sdlc-issue ─────────────► artifact: issue URL (+ label react-frontend-sdlc)
  └─ stage 2 /fe-sdlc-plan (bmad-autonomous-planning) ─► artifact: specs/<slug>/{research,brief,prd,
        architecture,epics-stories,readiness}; loop <=5 until readiness PASS
  └─ stage 3 /fe-sdlc-implement ── bmalph implement → bmalph run --driver claude-code
        ├─ parallel react-implementer subagents (independent stories)
        ├─ artifact: fix-plan checkboxes + ---RALPH_STATUS--- (EXIT_SIGNAL)
        └─[circuit breaker open]──► ESCALATED report (never reset)                    ◄─┐
  └─ stage 4 /fe-sdlc-review ── triage 19 verdicts → code-quality-reviewer +            │
        fr-nfr-reviewer + accessibility-auditor (MANDATORY a11y gate) → fr-nfr-gate.sh; │
        loop <=5 until 0 new FR/NFR findings AND a11y gate clean AND quality PASS       │
        artifact: review report (19/19 verdicts, findings/iteration)                    │
  └─ stage 5 /fe-sdlc-qa ── qa-visual-tester (make.start_prod + Mockoon stack:          │
        Playwright E2E + visual regression + Lighthouse + axe-core a11y)                │
        artifact: QA report ──[FAIL + repro steps]── loop-back ──────────────────────────┘
  └─ stage 6 /fe-sdlc-finish-pr ── gh pr create/edit ─► artifact: PR URL
        ├─ ci-fixer loop <=5 (counter A) ──► checks green (or skip-with-note)
        ├─ FR/NFR gate loop <=3 (counter C, fe-sdlc-fr-nfr-review on the head) ──► gate green
        ├─ pr-comment-resolver loop <=5 (counter B, get-pr-comments.sh) ──► 0 unresolved
        │     └─[no reviewer app]── ai-review-loop.sh findings as the comment source
        ├─ review gate loop <=5 (counter D, review-gate skill: six isolated reviewers on the final head,
        │     fixes via react-implementer, review_gate_check.py exit 0) ──► gate PASS
        │     (any checker exit code other than 0 and 1 on an existing record ──► ESCALATED at the current round)
        └─ exit: SUCCESS run report (issue, specs, PR, review-gate table linked)
```

## Exit conditions and guards

A stage starts only when the previous stage's exit condition is
verifiably met — `/fe-sdlc` re-checks each condition itself (re-reads the
issue, re-checks `readiness.md`, re-runs the review/a11y gate, re-runs
`gh pr checks`) rather than trusting the stage's own success report.

| #   | Stage       | Exit condition                                                                                           | Guard                                                                                |
| --- | ----------- | -------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| 0   | setup-check | valid `.claude/react-sdlc.yml`, preflight fresh                                                          | halt → instruct `/fe-sdlc-setup` (never auto-generate the profile in-loop)           |
| 1   | issue       | GitHub issue URL exists with testable AC + `react-frontend-sdlc` label                                   | 5 iterations                                                                         |
| 2   | plan        | `specs/<slug>/` chain complete, readiness PASS                                                           | 5 iterations                                                                         |
| 3   | implement   | Ralph `EXIT_SIGNAL` success, all stories done                                                            | 5 iterations + circuit breaker                                                       |
| 4   | review      | zero new findings in last gate iteration AND a11y gate clean AND quality PASS                            | 5 iterations                                                                         |
| 5   | qa          | QA verdict PASS — visual + E2E + Lighthouse + a11y (FAIL routes back to stage 3)                         | 5 iterations                                                                         |
| 6   | finish-pr   | CI green (or skip-with-note) + FR/NFR gate green on head + 0 open AI comments + review gate PASS on head | 5 iterations (four counters: CI fix, comments, FR/NFR gate max 3, review gate max 5) |

## Loop-backs

- QA FAIL → stage 3, with the QA report attached.
- Review-gate findings (an FR/NFR finding, a `code-quality-reviewer`
  threshold FAIL row, or an `accessibility-auditor` WCAG 2.2 AA
  violation) → fixed in-stage by a dispatched react-implementer,
  committed by the loop, then all three lenses re-run on the post-fix
  tree.
- finish-pr check/comment fixes → commit, push, re-poll.

Every loop-back CONSUMES the owning stage's 5-iteration budget —
counters are never reset. A guard breach emits the canonical
`=== SDLC ESCALATION ===` block and ends the run as ESCALATED.

## Per-stage iteration guard

Each stage owns a `MAX_ITERATIONS=5` counter, tracked for the whole run
and restated on every stage turn (`stage <name>, iteration <n>/5`).
There is no run-level cap beyond the per-stage guards; the stage budgets
bound the run. Two stages carry more than one counter:

- **implement** — the stage guard (at most five `bmalph run`
  attempts/resumes) plus Ralph's own circuit breaker; EITHER tripping
  ends the stage. A breaker trip is terminal even on iteration 1 and does
  NOT consume the remaining stage iterations.
- **finish-pr** — four independent counters: CI-fix (A) and
  comment-resolution (B) at `MAX_ITERATIONS=5` each, the FR/NFR gate
  (C) at 3, and the review gate (D) at 5; spending one never consumes another, and exhausting any of them
  escalates.

The QA→implement loop-back does not refresh stage 3's budget: the
re-entry consumes whatever iterations remain, and if stage 3 is already
exhausted the run ends ESCALATED.

## The escalation contract

Every stage emits the same canonical block on a guard breach, a blocking
finding, or the Ralph breaker trip; `/fe-sdlc` embeds it verbatim in the
final run report and ends the run ESCALATED:

```text
=== SDLC ESCALATION ===
stage: <stage name>       iteration: <n>/5
exit_condition: <the stage's exit condition>
status: NOT MET
blocking_finding: <one line — the first unresolved cause>
iteration_log: <one line per iteration>
recommended_action: <human next step>
=== END ===
```

Three invariants make the block non-negotiable. The accessibility gate is
mandatory: an `accessibility-auditor` WCAG 2.2 AA finding blocks the
stage-4 verdict exactly like an FR/NFR finding and never silently defers
to stage 5 QA. The Ralph circuit breaker is surfaced, never reset,
restarted around, or tampered with — a trip is a human-attention signal,
and resetting it discards the evidence. The review gate is the third: no
finish step, ready-for-review mark or SUCCESS report exists until
`review_gate_check.py check` exits 0 on the current head; a push after the
check changes the head and invalidates it. The gate has 5 rounds per PR in
total (the record's `round`, never reset by a new head). Any checker exit code other than 0 and 1 of the check on
an existing record (not a transcription error) stops the run at the current round,
with no fix task, reviewer re-run or new round, on the checker's single
`REVIEW_GATE_ERROR` line until a human repairs the cause it names; the record is
never edited to pass. Only exit 2 while no record exists for the head means the round starts; any other code
apart from 0 and 1 stops at once, with "make the check command run" as the next action. It is additional to the FR/NFR and
accessibility gates and never replaces them.

## Resumability

On every invocation `/fe-sdlc` detects the current stage from durable
artifacts and resumes at the first stage (in order 0→6) whose exit
condition is not met; it never restarts a run from scratch. Stage-1
resume keys on the durable GitHub-side signal, not the transient
`ISSUE_URL:` stdout line (which does not survive across sessions):

```bash
gh issue list --state open --label react-frontend-sdlc \
  --json number,url,title,body --limit 100
```

If a managed issue already covers the task argument, the issue stage is
satisfied and the run skips to stage 2; stage 1 repeats the same dedup
search before creating, so no duplicate is opened even on a racing
re-run. Later stages are detected the same artifact-first way:
`specs/<slug>/` completeness and readiness PASS, Ralph's `EXIT_SIGNAL`
success, the zero-findings review-stage record (with the a11y gate result), the QA verdict, and
PR/check/comment state. A review-clean run whose QA verdict is FAIL
resumes at stage 3 (loop-back) while stage 3 budget remains.

## Terminal states

- **SUCCESS** — stage 6's exit condition met (CI green, or skip-with-note when
  CI is absent, + the `BMAD FR/NFR Review Gate` status green on the PR head,
  never skipped, + zero unresolved AI review comments, + the review gate passing
  on the head, never skipped); the run report links the issue, the specs chain,
  and the PR and carries the review-gate table.
- **ESCALATED** — a guard breached, Ralph's circuit breaker tripped
  (never reset by the plugin), or setup-check failed. The run report
  embeds the failing stage's escalation block.

Capability gaps — no CI (`ci.provider: null`), no reviewer app, a `null`
`make.*` target, or a `false` capability flag such as
`capabilities.visual_testing`, `capabilities.lighthouse`, or
`capabilities.dynamic_a11y_testing` — do NOT escalate. They degrade the
dependent lane with a skip-with-note; see the
[degrade matrix](degrade-matrix.md).

## Workflow form

The same loop is available as Claude Code workflows for the stages that
benefit from fan-out and unattended repetition — see
[workflows.md](workflows.md):

- `/react-frontend-sdlc:fe-sdlc-pr-until-green` runs stage 6 as a
  sensor-driven state machine: `scripts/pr-state.sh` reads the PR and
  renders one verdict (`BLOCKED`, `FIX`, `GATE`, `REQUEST`, `WAIT`, `READY`); the
  workflow requests the AI reviewers with the exact mentions, waits for
  their reviews, dispatches `ci-fixer` and `pr-comment-resolver`, pushes,
  runs the mandatory FR/NFR gate on any head whose gate status is missing or failed,
  and repeats until every reachable reviewer approves the head and CI and
  the FR/NFR gate are green, then runs the six-reviewer review gate on the final
  head (a gate that pushes fixes moves the head, so the PR is re-read and the
  gate re-runs) before reporting SUCCESS. Its exit condition is stage 6's, made
  verifiable.
- `/react-frontend-sdlc:fe-sdlc-review-panel` runs stage 4 with every
  lens in parallel and three refuters per finding.
- `/react-frontend-sdlc:fe-sdlc-fr-nfr-review` runs the stage-4 BMAD
  FR/NFR gate as its own bounded loop — one `fr-nfr-reviewer` gate run per
  iteration, root-cause fixes by `react-implementer`, until zero new
  findings with verdict PASS — on every PR with a non-empty change set: against the PR description and
  linked issues, the `specs/<slug>/` bundle when there is one, and the
  baseline NFR catalog always; `fe-sdlc-pr-until-green` runs it on any
  head whose `BMAD FR/NFR Review Gate` status is missing or failed (a
  pending status is waited on).
- `/react-frontend-sdlc:fe-sdlc-feature` composes stages 0–6 for one
  planned feature and nests the three workflows above.

Every workflow keeps the per-stage counters and the canonical escalation
block; a degrade path ends in `SUCCESS-WITH-REPORT` exactly as it does in
the commands.
