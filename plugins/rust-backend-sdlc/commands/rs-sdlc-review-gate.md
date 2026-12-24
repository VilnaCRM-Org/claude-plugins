---
description: "Run the six-reviewer review gate on a pull request or the checked-out branch head and print the verdict table: FR/NFR, code, security, performance, architecture and QA/ops must all pass before any finish step."
argument-hint: "[--pr <n>] [--base <ref>]"
---

# rs-sdlc-review-gate — six-reviewer gate on the head commit

The standalone form of the review gate that /rs-sdlc-finish-pr and /rs-sdlc require before they finish. The command runs the `review-gate` skill on the checked-out head: six reviewers (`fr-nfr`, `code`, `security`, `performance`, `architecture`, `qa-ops`), each in its own isolated session or subagent, each reading the code fresh and receiving only the repository, the base and head commits, the requirement source and the plugin's lens map. It then proves the result with `review_gate_check.py` and prints the verdict table. The command is report-only: it changes no tracked file, never commits, pushes, labels or comments, and never fixes a finding. The findings are fixed by `rust-implementer` under /rs-sdlc-finish-pr, which commits and pushes and then runs the gate again on the new head.

## Inputs

- **Argument:** `--pr <n>` (`^[1-9][0-9]*$`), the pull request to review; its head must be the checked-out commit. Without it: the checked-out branch, as `branch <name>`. `--base <ref>` (`^[A-Za-z0-9._/-]+$`) overrides `ci.base_ref` as the diff base.
- **Profile** `.claude/rust-sdlc.yml`, read with the Read tool after it validates. Keys used by this command: `ci.base_ref`, `project.default_branch`, `project.repo` and `capabilities.run_in_container`. The reviewers read the other keys their lens rows name.
- **Lens map** `${CLAUDE_PLUGIN_ROOT}/skills/review-gate/references/plugin-lenses.md`, read with the Read tool: the skills, agents, targets and evidence each reviewer uses.
- **Requirement source:** the planning bundle `SPECS_DIR` (the single directory the Glob `specs/<N>-*/` matches), else the pull-request description and the issue it closes.
- **Record:** `$(git rev-parse --git-dir)/review-gate/<head-sha>.json`, written with the Write tool; it stays inside the git directory and is never committed or pushed. Its `round` field is the gate round of the head.
- **Plugin root:** the resolved, absolute `${CLAUDE_PLUGIN_ROOT}`, passed in every Task prompt.

## Procedure

Every `make` call except the foreground allowlist `make.ci_list`, `make help`, `make.check_commit_message`, `make.doctor`, `make.install_hooks`, and every `git commit` / `git push` and `bmalph run`, runs through the Bash tool with `run_in_background: true` (never a trailing `&`), logs to `target/rust-sdlc/logs/<stage>-<UTC>.log` and is polled with `common.sh wait_log` at most every 30 s.

In container mode, before the first make target, raw container-route call or hooked git call, check `docker compose ps --status running --quiet app`; empty output starts `make.start` in the background (≤ 900 s, one restart attempt); `docker info` failing or the stack not starting is D25.

### 1. Validate the profile

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"
```

Exit 1 → stop with `run /rs-sdlc-setup on the default branch and commit the result` and the escalation block (`blocking_finding: validate-profile.sh exit 1`, the `VIOLATION:` lines in `iteration_log`). Nothing else runs.

### 2. Resolve the head and the base

1. `git rev-parse HEAD` gives `<head>`. With `--pr <n>`, `gh pr view <n> --json number,state,headRefOid` must show an `OPEN` pull request whose `headRefOid` equals `<head>`; a mismatch or a non-zero exit → `ESCALATED` (`blocking_finding: PR #<n> head <sha7> is not the checked-out commit <head7>`, `recommended_action: check out the pull-request head, then re-run /rs-sdlc-review-gate`).
2. `git status --porcelain --untracked-files=no` prints nothing; tracked changes → `ESCALATED` (`blocking_finding: uncommitted tracked changes: <files>`, `recommended_action: commit them through the stage that owns them, then re-run /rs-sdlc-review-gate`). The reviewers judge the commit, never a working tree.
3. Base: `git merge-base <ci.base_ref> HEAD` prints `<base>` (one `git fetch origin <project.default_branch>` when the ref is missing; still missing → `<base>` is `HEAD` with `DEGRADED: base ref <ci.base_ref> unavailable; the gate reviewed against HEAD (D24)`).
4. **Reuse first:** run the check command of step 3 on the record of `<head>` before computing or reserving a round; exit 0 → a passing record exists for this head: reuse it, run no reviewer, spend no round, and go on with step 4 (print the result). A check that fails only because the record was transcribed wrongly is corrected (Corrections in the record format) and run again: no round is spent. A record of the head that exits 1 starts no round: go on at step 4 of the review-gate skill's Loop with that record, before any round is computed or reserved and before the cap is applied; if it still exits 1, step 5 applies when its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push. This command fixes nothing: step 5 here runs only the reviewers with nothing to fix in the code, as this run's one round (step 3), and findings end the run `BLOCKED`. On exit 2 while a record file exists for `<head>`, stop as the exit 2 rule of step 3 says, with no new round. A run that the reuse check stops names the highest round it can read from the records (at least 1), or the count in the attempts ledger where the lens map makes that the counter. With no record for `<head>`, restate `review-gate round <r>/5`, `<r>` being the highest `round` among the records under `$(git rev-parse --git-dir)/review-gate/` whose `target` equals this one, and the `.rejected` files of the head or its ancestors (review-gate skill, Rounds), plus one (1 without such a record). The target is `PR #<n>` once a pull request exists, else `branch <name>`; rounds recorded for `branch <name>` count toward that branch's `PR #<n>` (next = highest across both + 1). Records of another target never count and a new head never resets `<r>`; when there is no record for the head and that highest round is already 5, stop `BLOCKED` with `iteration: 5/5 (review_gate)` and never start round 6. The 5-round cap applies only when no passing record exists for the head, and only to starting a round.

### 3. Run the gate

Read `${CLAUDE_PLUGIN_ROOT}/skills/review-gate/SKILL.md` with the Read tool and follow its isolation and record rules for exactly one round on `<head>`: every reviewer that needs a verdict on `<head>` (no entry for it on `<head>` passes the check) runs in parallel, in a dedicated session when the host can start one, else as the isolated subagent `rust-backend-sdlc:gate-<role>-reviewer`; the prompt of each carries only the repository, `<base>`, `<head>`, the requirement source, the lens map and its mode (`delta` with `reviewed_commit` for a reviewer whose latest entry passed the check, on an earlier head, `full` for every other one, except in the first round after a rejected record (every reviewer `full`)). Write the record with `plugin` `rust-backend-sdlc`, `target`, `round`, each reviewer's `mode` (and `reviewed_commit` in delta mode) and a counts-only `security` summary, then run:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
```

Run it at once after the replies are collected, before anything is routed. Exit 0 → the gate passes. A check that fails, with exit 1 or exit 2, only because of a transcription error is first corrected, as the Corrections section of the record format says, and checked again in the same round: before a fix is routed, a round is spent or the run is blocked. On exit 1, first close what needs no code change (a verified or owner-accepted condition gets `resolved` and `evidence`) and check again: exit 0 then passes with no push. Still exit 1: the `REVIEW_GATE_FAIL:` lines are the failing roles and `REVIEW_GATE_RERUN:` names the reviewers to run again; this run ends `BLOCKED` and fixes nothing. An entry that is missing, or that fails only because the reviewer's own reply breaks the record format, the reviewer could not run or an owner decision was missing that is recorded now, with nothing to fix in the code, needs no fix and no push: below round 5, run this command again and that reviewer runs on the same head in full mode as the next round (with findings or open conditions too, the fix and push come first). Exit 2 on an existing record → `ESCALATED` at the current round: no fix task, reviewer re-run or new round; `blocking_finding` is the checker's single `REVIEW_GATE_ERROR` line (with the command as written above and its exit code); a human repairs the cause it names and runs the gate again, and the record is never edited to pass. The exit 2 of the reuse check (step 2 item 4) while no record exists for `<head>` only means no passing record: the round starts normally. An exit code other than 0, 1 and 2 is handled like exit 2; without a `REVIEW_GATE_ERROR` line, name the exit code. A reviewer that cannot run is a `FAIL` of its role with the reason, never a skipped role, and the record is never edited to make the check pass.

### 4. Print the result

After an exit 2 stop run no render: there is no table.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" render --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
```

Print, in this order: the degrade notes (one `DEGRADED: <note>` line each, or `degrade_notes: none`); the rendered table (a failing check has none; after an exit 2 stop, the `REVIEW_GATE_ERROR` line instead); `review-gate round <r>/5`; then `## Review Gate: PASS` as the last line of a passing run, or `## Review Gate: BLOCKED` followed by the failing roles with their reasons (after an exit 2 stop there are none) and the escalation block. A security finding's details are never printed; only the counts-only summary is.

## Loop & exit condition

Exit condition (stage `review-gate`): review gate PASS on the head SHA: six reviewers, each PASS or PASS WITH CONDITIONS with every condition resolved

One invocation is one round: it never loops. The fix loop belongs to /rs-sdlc-finish-pr, which routes every `FAIL` finding and every open condition to `rust-implementer`, commits and pushes the fix, and runs the gate again on the new head; reviewers whose latest entry passed the check run again in delta mode (`reviewed_commit..head`), the others in full mode. A new push always invalidates the record of the old head, so the check on the new head reads a new record. Degrade paths never fake a pass: a missing reviewer verdict, requirement source or lens row is a `FAIL`.

## Iteration guard

`MAX_ITERATIONS=5`: the gate's round cap. The round is restated as `review-gate round <r>/5`, is stored in the record's `round` field, and the next head's record continues from the highest round of the same target, so a push never resets it. A failing round at `review-gate round 5/5`, or an invocation that would start a sixth round, ends `BLOCKED` with `iteration: 5/5 (review_gate)` and the last failing verdicts.

## Failure escalation

Every escalation prints the canonical block, with any log tail printed above it:

```text
=== SDLC ESCALATION ===
stage: review-gate
iteration: <n>/5
exit_condition: review gate PASS on the head SHA: six reviewers, each PASS or PASS WITH CONDITIONS with every condition resolved
status: NOT MET
blocking_finding: <REVIEW_GATE_FAIL line | command + exit code (check exit 2: plus the REVIEW_GATE_ERROR line) | file:line>
iteration_log: <one line per reviewer: "<role>: <verdict> on <sha7> -> <summary>">
recommended_action: <the human action or the command: /rs-sdlc-finish-pr to fix and re-run, an owner decision for a PARTIAL requirement>
=== END ===
```

Triggers, each with its `blocking_finding` and `recommended_action`:

- Profile invalid → `validate-profile.sh exit 1`; `run /rs-sdlc-setup on the default branch and commit the result`.
- The head is not the pull request's head, or tracked changes → the mismatch or the files; check out the head or commit the changes, then re-run /rs-sdlc-review-gate.
- A `REVIEW_GATE_FAIL:` line from the check (exit 1) below round 5 that is not from a transcription error → the first line verbatim; for a missing entry, a reply that breaks the record format, a reviewer that could not run, or an owner decision that is recorded now (nothing to fix in the code), run /rs-sdlc-review-gate again; otherwise run /rs-sdlc-finish-pr so `rust-implementer` fixes the findings and the failing roles run again, or record the owner decision a PARTIAL requirement needs.
- `review_gate_check.py` exit 2 on an existing record (unreadable or invalid record, bad arguments) that is not from a transcription error → the single `REVIEW_GATE_ERROR` line, with the command as written in step 3 and its exit code; `iteration` is the current round; repair the cause the checker names, then run the gate again; no reviewer re-run or new round in this run, and the record is never edited to pass.
- No requirement source → `no requirement source for the fr-nfr reviewer`; run /rs-sdlc-plan for the issue.
- A reviewer that cannot start in a session or as a subagent → its role and the reason; start the missing session type, then re-run.
- `review-gate round 5/5` failing → `iteration: 5/5 (review_gate)` with the failing roles; review the findings by hand before another run.
