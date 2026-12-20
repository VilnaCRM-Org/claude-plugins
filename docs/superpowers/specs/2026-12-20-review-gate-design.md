# Shared reviewer gate (`review-gate`) — design

Status: accepted · Applies to: every plugin under `plugins/`

## Problem

Each plugin ends a run with its own finish or close-out step
(`/sdlc-finish-pr`, `/fe-sdlc-finish-pr`, `/rs-sdlc-finish-pr`, `/do-sdlc-finish-pr`
and the orchestrators `/sdlc`, `/fe-sdlc`, `/rs-sdlc`, `/do-sdlc` with the
`sdlc-orchestrator` agent). Today each plugin reviews with its own subset of
lenses (code quality, security, FR/NFR). No plugin requires the same full set of
independent reviewers before it finishes a task or a pull request, so the bar
differs from plugin to plugin.

## Decision

One shared reviewer gate, defined once and shipped by every plugin, is a
**blocking prerequisite** of every finish or close-out step. A plugin may not
mark a pull request ready, report a task finished, or post its close-out record
until the gate passes on the current head commit.

### The six reviewers

| Role id | Agent | Model (routing) | Scope |
| --- | --- | --- | --- |
| `fr-nfr` | `gate-fr-nfr-reviewer` | fable | BMAD FR/NFR: every requirement READY with evidence, 0 GAP; every PARTIAL carries a recorded owner decision |
| `code` | `gate-code-reviewer` | opus | Claude Code review flow: correctness, architecture boundaries, tests, readability, docs drift |
| `security` | `gate-security-reviewer` | fable | Vulnerability search plus re-verification of earlier findings; details never posted publicly |
| `performance` | `gate-performance-reviewer` | opus | Hot paths, DB round trips, load-test thresholds, regressions against a baseline |
| `architecture` | `gate-architecture-reviewer` | opus | C4/workspace model, ADRs, layer boundaries |
| `qa-ops` | `gate-qa-ops-reviewer` | opus | e2e/contract/parity checks, deploy config, docs |

Orchestration and verification of the gate run on opus; every fix the gate
routes goes to the plugin's implementer agent, which runs on sonnet.

### Verdicts

Each reviewer returns exactly one of `PASS`, `PASS WITH CONDITIONS`, `FAIL`
on a named commit. The gate passes only when every one of the six reviewers
has `PASS`, or `PASS WITH CONDITIONS` with every condition resolved and its
resolution evidenced, on the current head commit.

### Isolation

Every reviewer runs in its own dedicated Claude session or isolated subagent,
reads the code fresh, and receives only: the repository, the base and head
commits, the requirement source, and the plugin's lens map. It never receives
the implementer's summary, conclusions, or another reviewer's verdict.

### Loop

1. Run the reviewers that still need a verdict on the head commit, in parallel.
2. Collect verdicts into the gate record.
3. Route each `FAIL` finding and each open condition to the implementer
   (sonnet), push the fix.
4. On the new head: re-run every reviewer that failed or had open conditions
   in full mode, and every reviewer that passed in delta mode (it reviews
   `reviewed_commit..head` only). Each re-run writes a new verdict on the new head.
5. Repeat until `review_gate_check.py check` exits 0, or the round cap (5) is
   reached, which ends the run as `BLOCKED` with the last failing verdicts.

### Record

The gate record is JSON at `$(git rev-parse --git-dir)/review-gate/<head-sha>.json`.
It lives inside the git directory, so it is never committed or pushed: the
security reviewer's private evidence stays local. The public table rendered from
it (`render`) shows each reviewer's `summary` only; the security summary is
counts-only (for example `0 open, 3 re-verified fixed`).

```json
{
  "schema": "review-gate/v1",
  "plugin": "rust-backend-sdlc",
  "target": "PR #123",
  "head_sha": "<40-hex>",
  "round": 2,
  "reviewers": [
    {
      "role": "fr-nfr",
      "agent": "gate-fr-nfr-reviewer",
      "model": "fable",
      "session": "subagent:gate-fr-nfr-reviewer",
      "commit": "<40-hex>",
      "mode": "full",
      "verdict": "PASS WITH CONDITIONS",
      "summary": "18 READY, 1 PARTIAL (owner decision recorded), 0 GAP",
      "evidence": "spec bundle path, requirement-to-test table",
      "conditions": [
        {"id": "C1", "text": "…", "resolved": true, "evidence": "commit abc123, test x"}
      ],
      "fr_nfr": {
        "ready": 18, "partial": 1, "gap": 0,
        "partial_decisions": [{"id": "NFR-4", "owner": "@maintainer", "decision": "…"}]
      }
    }
  ]
}
```

A reviewer whose model differs from the routing table must carry a non-empty
`model_override_reason` (for example the routed model was unavailable).

### Checker

`skills/review-gate/scripts/review_gate_check.py` (Python 3.10+, stdlib only):

- `check --record FILE --head SHA` → prints `REVIEW_GATE: PASS` and exits 0, or
  prints one `REVIEW_GATE_FAIL: <reason>` line per failure plus
  `REVIEW_GATE_RERUN: <role,…>` and exits 1. Exit 2 on usage or parse errors.
- `render --record FILE` → the Markdown verdict table for the PR body or the
  task close-out (role, agent, model, session, commit, verdict, summary).

### Shipping one definition in every plugin

Plugins install independently, so each plugin carries its own copy. The single
source of truth is `shared/review-gate/`; `tools/review-gate/sync.py` copies it
into every plugin (`--write`) and CI fails when any copy drifts (`--check`).
Each plugin owns exactly one non-synced file,
`skills/review-gate/references/plugin-lenses.md`, which maps the six roles to
that plugin's own skills, agents, make targets, and finish step.

### Wiring

- Every finish or close-out command and orchestrator runs the gate as a
  blocking step before it marks a PR ready, reports DONE, or writes its result
  record; a non-zero `check` is `BLOCKED`.
- The PR body or close-out record carries the `render` table.
- Every plugin adds a `<prefix>-review-gate` command to run the gate on its own.
- The managed CLAUDE.md governance block each plugin writes names the gate as a
  required step before finish.
