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
| `fr-nfr` | `gate-fr-nfr-reviewer` | fable | Every FR/NFR READY with evidence, 0 GAP, every PARTIAL carries an owner decision |
| `code` | `gate-code-reviewer` | opus | Correctness, architecture boundaries, tests, readability, docs drift |
| `security` | `gate-security-reviewer` | fable | Vulnerability search plus re-verification of earlier findings |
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
  [references/plugin-lenses.md](references/plugin-lenses.md).
- Never pass the implementer's summary, conclusions, earlier prose or any other
  reviewer's verdict. The only exception is the security reviewer's earlier
  finding ids, passed as bare ids for re-verification.
- The reviewer reads the code fresh and answers in the reply format of
  [the record format](references/record-format.md).

## Loop

1. Run every reviewer that still needs a verdict on the head commit, in parallel.
2. Collect each reply into the record.
3. Route every `FAIL` finding and every open condition to the plugin's
   implementer agent (sonnet) and push the fix.
4. On the new head, re-run each reviewer that failed or had open conditions in
   full mode, and each reviewer that passed in delta mode (`reviewed_commit..head`
   only). Every re-run writes a new verdict on the new head.
5. Run the check command. Repeat from step 3 until it exits 0.
6. The round cap is 5. A fifth failing round ends the run as `BLOCKED` with the
   last failing verdicts.

## Record

The record is JSON at `$(git rev-parse --git-dir)/review-gate/<head-sha>.json`.
It sits inside the git directory, so it is never committed or pushed and the
private evidence stays local. Its fields, the allowed verdict strings, the
routing defaults and the reviewer reply format are in
[the record format](references/record-format.md).

## Check and render

Verify the record on the current head:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
```

Exit 0 prints `REVIEW_GATE: PASS (6/6 on <short sha>)`. Exit 1 prints one
`REVIEW_GATE_FAIL: <role>: <reason>` line per failure and a
`REVIEW_GATE_RERUN: <roles>` line naming the reviewers to run again. Exit 2 is
an unreadable record or bad arguments.

Render the public table for the pull request body or the close-out record:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py" render --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json"
```

## Rules

- A security vulnerability's details never go into a PR body, a comment or a
  commit message. Only the counts-only summary is public.
- Every PARTIAL FR or NFR needs a recorded owner decision.
- The finish step is blocked on a non-zero check. Never edit the record to make
  it pass; re-run the reviewer instead.
- A reviewer that cannot run is `FAIL` with the reason, never a skipped role.

## Output contract

End with `## Review Gate: PASS` or `## Review Gate: BLOCKED`, followed by:

- the rendered table;
- the rounds used, as `rounds: <n>/5`;
- for `BLOCKED`, the failing roles with their reasons and the next action
  (usually the owner decision or fix that is missing).
