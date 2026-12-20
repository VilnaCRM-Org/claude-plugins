---
description: "Run the six-reviewer review gate on a pull request or the checked-out branch head and print the verdict table: FR/NFR, code, security, performance, architecture and QA/ops must all pass before any finish step"
argument-hint: "[--pr <n>] [--base <ref>]"
---

# /fe-sdlc-review-gate — six-reviewer gate on the head commit

The standalone form of the review gate that `/fe-sdlc-finish-pr` and `/fe-sdlc`
require before they finish. It runs the
[review-gate skill](../skills/review-gate/SKILL.md) on the checked-out head: six
reviewers (`fr-nfr`, `code`, `security`, `performance`, `architecture`,
`qa-ops`), each in its own isolated session or subagent, each reading the code
fresh and receiving only the repository, the base and head commits, the
requirement source and the plugin's lens map. The gate is additional to
`/fe-sdlc-review` and the mandatory accessibility gate, and final: a PR is not
ready until it passes on the current head commit.

## Inputs

- First action (stage contract): run

  ```bash
  "${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"
  ```

  On exit 1, ABORT and instruct the user to run `/fe-sdlc-setup`.
- The target: `--pr <n>`, else the current branch's PR (`gh pr view`), else the
  current branch against the default branch (`--base <ref>` overrides the base).
- `specs/<slug>/` — the requirement source for the `fr-nfr` reviewer.
- The lens map:
  `${CLAUDE_PLUGIN_ROOT}/skills/review-gate/references/plugin-lenses.md`.

## Procedure

1. Resolve the base and head commits (`git rev-parse HEAD` is the head). The
   working tree must be clean and pushed; otherwise report BLOCKED with the
   dirty or unpushed state.
2. Follow the review-gate skill: run the six gate reviewers in isolated
   sessions and collect the verdicts into the record under
   `$(git rev-parse --git-dir)/review-gate/`. Route every `FAIL` finding and
   open condition to a `react-implementer` subagent (Task tool). The
   implementer runs no git: this command commits the remediation (hooks
   enabled) and pushes it, which changes the head, so each push starts the next
   round on the new head.
3. Verify the record on the current head:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
   ```

   A non-zero exit is BLOCKED: re-run the roles named on the
   `REVIEW_GATE_RERUN:` line.
4. Print the verdict table:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" render --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json"
   ```

## Loop & exit condition

Exit condition: `review_gate_check.py check` exits 0 on the current head
(`## Review Gate: PASS`). Any push after the check invalidates it; the head
changes, so the gate runs again.

## Iteration guard

`MAX_ITERATIONS=5` — `review_gate <n>/5`, the gate's own round cap. A fifth failing round ends the
run as BLOCKED.

## Failure escalation

BLOCKED emits the canonical block and stops:

```text
=== SDLC ESCALATION ===
stage: review-gate       iteration: <n>/5
exit_condition: review_gate_check.py check exits 0 on the head
status: NOT MET
blocking_finding: <the failing roles with their REVIEW_GATE_FAIL reasons>
iteration_log: <one line per round>
recommended_action: <the owner decision or fix that is missing>
=== END ===
```

End with `## Review Gate: PASS` or `## Review Gate: BLOCKED`, the rendered
table, and `rounds: <n>/5`. A security vulnerability's details never go into
the table, a PR comment or a commit message.
