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

### Rounds

One rule for every plugin. A target is one pull request or one task and gets at
most 5 rounds, counted by the record's `round` (the checker rejects anything
outside 1 to 5). A new head never resets the count, and records for a different
`target` never count. After `BLOCKED` at round 5 the run stops and a human
decides; the plugin must not start round 6.

### Record

The gate record is JSON at `$(git rev-parse --git-dir)/review-gate/<head-sha>.json`.
It lives inside the git directory, so it is never committed or pushed: the
security reviewer's private evidence stays local. The public table rendered from
it (`render`) shows each reviewer's escaped, capped `summary` only. The security
summary is counts-only and must fullmatch
`<n> open[, <n> blocking][, <n> re-verified fixed]` (for example
`0 open, 3 re-verified fixed`); prose fails the check. Escalation and `BLOCKED`
text and any iteration log carry only `REVIEW_GATE_FAIL` lines and finding ids and
roles, never security finding text; the implementer reads detail from the local
record.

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

`skills/review-gate/scripts/review_gate_check.py` (Python 3.10+, stdlib only).
`--head` is required, must be 40 lowercase hex characters, and is compared with
the record's `head_sha` and every reviewer's `commit`.

Output contract (the implemented strings):

| Command | Exit | Output |
| --- | --- | --- |
| `check --record FILE --head SHA` | 0 | `REVIEW_GATE: PASS (6/6 on <sha12>)` |
| `check` | 1 | one `REVIEW_GATE_FAIL: <role>: <reason>` line per failure (`<role>` is a reviewer role or `record`), then `REVIEW_GATE_RERUN: <role,…>` when reviewers need a re-run |
| `render --record FILE --head SHA` | 0 | the Markdown table, only when the record passes `check` for that head |
| `render` | 1 | no table; `REVIEW_GATE_ERROR: render refused…` and the fail lines on stderr |
| any | 2 | `REVIEW_GATE_ERROR: <reason>` on stderr: bad arguments, malformed `--head`, unreadable or invalid JSON record |

The check fails closed. Record: `schema`, a 40-hex `head_sha` equal to `--head`,
non-empty `plugin` and `target`, `round` an integer 1 to 5. Reviewer: exactly one
per role, the expected agent, a 40-hex `commit` equal to `--head`, `mode` `full`
or `delta` (delta needs a 40-hex `reviewed_commit`), a routed model or a
`model_override_reason` of at least 10 characters, non-empty session, summary and
evidence, a security summary in the counts-only grammar, `fr_nfr` only on the
`fr-nfr` role, no `blocking` finding under `PASS` or `PASS WITH CONDITIONS`, and
every condition resolved with evidence.

`render` prints only validated values: role, agent, verdict and model name come
from fixed enums (an overridden model outside the known names shows as `other`),
the session and summary cells are capped at 200 characters and escaped
(backslash, backtick, `*`, `_`, `[`, `]`, `<`, `>`, `&`, `!`, `@`, `#` and `|`
are backslash-escaped, newlines collapsed; `@` and `#` also get a
zero-width space so mentions and issue references do not link). Evidence,
conditions and findings are never printed for any role.

### Shipping one definition in every plugin

Plugins install independently, so each plugin carries its own copy. The single
source of truth is `shared/review-gate/`; `tools/review-gate/sync.py` copies it
into every plugin (`--write`) and CI fails when any copy drifts (`--check`).
The source mirrors the installed layout (`shared/review-gate/skills/review-gate/**`
and `shared/review-gate/agents/*.md`), so relative links resolve in the source as
they do in a plugin. `sync.py` manages exactly the six gate agent files, refuses a
source without `SKILL.md` or without the agents, never writes through symlinks, and
writes through a temp file and `os.replace`.
Each plugin owns exactly one non-synced file,
`skills/review-gate/references/plugin-lenses.md`, which maps the six roles to
that plugin's own skills, agents, make targets, and finish step, plus a
"Checker command" heading with the exact command that runs the checker there.

### Wiring

- Every finish or close-out command and orchestrator runs the gate as a
  blocking step before it marks a PR ready, reports DONE, or writes its result
  record; a non-zero `check` is `BLOCKED`.
- The PR body or close-out record carries the `render` table.
- Every plugin adds a `<prefix>-review-gate` command to run the gate on its own.
- The managed CLAUDE.md governance block each plugin writes names the gate as a
  required step before finish.

## ADR

Status: accepted · Date: 2026-12-20

1. **The gate is a finish prerequisite in every plugin.** One reviewer set and
   one pass bar for php, react, rust and devops, instead of per-plugin lens
   subsets.
2. **Shared source plus sync.** Plugins install independently, so each carries a
   copy; `shared/review-gate/` is the only place to edit, `tools/review-gate/sync.py`
   copies it, and CI fails on drift. Only `references/plugin-lenses.md` is
   plugin-owned.
3. **Routing exception.** The gate's `fr-nfr` and `security` reviewers run on
   fable; the other four reviewers and orchestration run on opus and fixes on
   sonnet. This is the one deliberate exception to the usual model routing, because
   requirement traceability and vulnerability search are the two judgements where a
   weaker reviewer is most costly. Any other model needs a recorded
   `model_override_reason`.
4. **Interpreter.** The checker is stdlib-only and each plugin runs it with the
   exact command its lens map gives under "Checker command". devops runs it through
   its hash-verified trusted interpreter, `"$TRUSTED_PYTHON" -I`; the checker is
   inside its verified set. php, react and rust run
   `python3 "<plugin root>/skills/review-gate/scripts/review_gate_check.py"`,
   matching their path-scoped allowlist entry. The shared skill text never
   hard-codes a bare `python3` command.
5. **Round semantics.** 5 rounds per target (a pull request or a task), counted by
   the record's `round`. A new head never resets it, and records for another
   `target` never count. After `BLOCKED` at round 5 the run stops, a human decides,
   and the plugin does not start round 6. The checker enforces the cap by
   rejecting `round` above 5.
6. **Private detail stays local.** The record lives in the git directory.
   Escalation text, `BLOCKED` text and iteration logs carry only
   `REVIEW_GATE_FAIL` lines and finding ids and roles.
7. **Self-attestation limit.** The orchestrator writes the record, so the checker
   validates its shape and internal consistency, not its truth. A dishonest or
   mistaken orchestrator can still write a passing record. The controls are the
   independent reviewer sessions, the rendered table in the PR body, and the CI
   gate on this repository that reviews the shared gate itself.
