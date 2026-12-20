---
description: "Run the shared six-reviewer review gate on a PR or branch: FR/NFR, code, security, performance, architecture and QA/ops, looped through php-implementer until all six pass or BLOCKED"
argument-hint: "[pr-number | branch]"
allowed-tools: ["Bash", "Read", "Glob", "Grep", "Task"]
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
  branch.
- `specs/<slug>/` — the requirement source for the `fr-nfr` reviewer.
- The lens map: `${CLAUDE_PLUGIN_ROOT}/skills/review-gate/references/plugin-lenses.md`.

## Procedure

1. Resolve the base and head commits (`git rev-parse HEAD` is the head).
   Check out the target branch if the argument names another one. The
   working tree must be clean and pushed; otherwise report BLOCKED with
   the dirty or unpushed state.
2. Follow the review-gate skill: run the six gate reviewers in isolated
   sessions, collect the verdicts into the record under
   `$(git rev-parse --git-dir)/review-gate/`, and route every `FAIL`
   finding and open condition to a `php-implementer` subagent (Task
   tool). This command commits and pushes that remediation (the implementer
   runs no git), which changes the head, so each push starts the next
   round on the new head.
3. Verify the record on the current head:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
   ```

   Non-zero is BLOCKED: rerun the roles named on the
   `REVIEW_GATE_RERUN:` line.
4. Print the result table:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" render --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json"
   ```

## Loop & exit condition

Exit condition: `review_gate_check.py check` exits 0 on the current head
(`## Review Gate: PASS`). Any push after the check invalidates it; the
record is keyed by head sha, so a new head needs a new run.

## Iteration guard

`MAX_ITERATIONS=5`: one iteration is one gate round (reviewers, then the
implementer fix and push). Restate `review_gate iteration <n>/5` every
turn. A fifth failing round ends the run as BLOCKED.

## Failure escalation

On a fifth failing round, a reviewer that cannot run, or a missing
requirement source, emit the canonical report and stop:

```text
=== SDLC ESCALATION ===
stage: review-gate       iteration: <n>/5
exit_condition: review_gate_check.py exits 0 on the current head
status: NOT MET
blocking_finding: <first failing role and its REVIEW_GATE_FAIL reason>
iteration_log: <one line per round: failing roles + remediation summary>
recommended_action: <human next step, e.g. owner decision for a PARTIAL requirement>
=== END ===
```

Never include security finding details in the report; counts only.
