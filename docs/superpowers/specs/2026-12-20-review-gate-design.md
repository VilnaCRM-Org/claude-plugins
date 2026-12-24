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
| `fr-nfr` | `gate-fr-nfr-reviewer` | opus | BMAD FR/NFR: every requirement READY with evidence, 0 GAP; every PARTIAL carries a recorded owner decision |
| `code` | `gate-code-reviewer` | opus | Claude Code review flow: correctness, architecture boundaries, tests, readability, docs drift |
| `security` | `gate-security-reviewer` | opus | Vulnerability search plus re-verification of earlier findings; details never posted publicly |
| `performance` | `gate-performance-reviewer` | opus | Hot paths, DB round trips, load-test thresholds, regressions against a baseline |
| `architecture` | `gate-architecture-reviewer` | opus | C4/workspace model, ADRs, layer boundaries |
| `qa-ops` | `gate-qa-ops-reviewer` | opus | e2e/contract/parity checks, deploy config, docs |

Orchestration and verification of the gate run on opus; every fix the gate
routes goes to the plugin's implementer agent, which runs on sonnet.

### Verdicts

Each reviewer returns exactly one of `PASS`, `PASS WITH CONDITIONS`, `FAIL`
on a named commit. The gate passes only when every one of the six reviewers
has `PASS`, or `PASS WITH CONDITIONS`, with every listed condition resolved and its
resolution evidenced, on the current head commit.

### Isolation

Every reviewer runs in its own dedicated Claude session or isolated subagent,
reads the code fresh, and receives only: the repository, the base and head
commits, the requirement source, and the plugin's lens map. It never receives
the implementer's summary, conclusions, or another reviewer's verdict. Two extra
inputs are allowed: a reviewer's own `mode` and `reviewed_commit` for a delta
re-run, and, for the security reviewer only, its earlier finding ids as bare ids
for re-verification.

### Loop

0. Reuse check on the record of the current head, before a round is computed or
   reserved: exit 0 reuses it and spends no round; a check that fails only because
   the record was transcribed wrongly is corrected and run again, with no round
   spent; exit 2, or any exit code other than 0 and 1, while a record file exists
   stops the run; no record starts the next round; exit 1 goes on at step 4 with
   that record, before any round is computed or reserved and before the cap is
   applied (step 5 then applies below round 5; at round 5 the run ends
   `BLOCKED`).
1. Run the reviewers that need a verdict on the head commit, in parallel: those
   whose latest entry passed the check, on an earlier head, in delta mode (they
   review `reviewed_commit..head` only), the others in full mode.
2. Collect verdicts into the gate record.
3. Run the checker at once, before anything is routed.
4. On exit 1, first close what needs no code change (a verified or owner-accepted
   condition gets `resolved` and `evidence`) and check again; exit 0 then passes
   with no push.
5. Still exit 1: route each `FAIL` finding and open condition to the implementer
   (sonnet), push the fix and start the next round on the new head. An entry that
   is missing, or that fails only because the reviewer's own reply breaks the record format, the
   reviewer could not run or an owner decision was missing that is recorded now,
   with nothing to fix in the code, has that reviewer run again on the same head
   in full mode as the next round, with no fix and no push; with both kinds, the
   push comes first and that reviewer runs again on the new head in full mode.
   Step 5 applies only when the round of the record is below 5, whether step 0
   found the record or this run wrote it; at round 5 the run ends as `BLOCKED`
   with no fix and no push.
   When a finding or condition can be closed only by an owner decision that is
   not recorded (a code change cannot close it), nothing is routed. Then, or
   when the implementer changes nothing, there is no next round: the run ends as
   `BLOCKED` at the current round and names that decision or fix as the next
   action.
6. The round cap is 5; a failing round 5 ends the run as `BLOCKED` with the last
   failing verdicts.

Exit 2, or any exit code other than 0 and 1, other than a transcription error
(corrected and checked again in the same round) and the reuse check while no
record exists for the head, stops the run as `BLOCKED` at the current round: no
fix task, reviewer re-run, push or new round. The blocking finding is the
checker's single `REVIEW_GATE_ERROR` line; a human repairs the cause it names and
runs the gate again, and the record is never edited to pass. A run that the reuse check stops names the highest round it can read from the
records (at least 1), or the count in the attempts ledger where the lens map
makes that the counter.

### Rounds

One rule for every plugin. A target is one pull request or, before it exists, one branch and gets at
most 5 rounds, counted by the record's `round` (the checker rejects anything
outside 1 to 5). A new head never resets the count. Once a pull request exists the
`target` is `PR #<n>`; before it exists it is `branch <name>`, and rounds recorded
for `branch <name>` count towards `PR #<n>` for that branch's pull request (next
round = highest round across both + 1), so opening the PR never restarts the
count. Records for any other `target` never count. Before computing or reserving a
new round, run `<checker command> check` on the record for the current head; on
exit 0 reuse it (render the table) and spend no round (other results as Loop step
0 says). The 5-round cap applies
only when no passing record exists for the head, and only to starting a round.
After an exit 2 stop a human may
rename a rejected record to `<head-sha>.round-<n>.rejected`; that round stays
spent (the skill's Rounds). After `BLOCKED` at round 5 the
run stops and a human decides; the plugin must not start round 6.

### Record

The gate record is JSON at `$(git rev-parse --git-dir)/review-gate/<head-sha>.json`.
It lives inside the git directory, so it is never committed or pushed: the
security reviewer's private evidence stays local. The public table rendered from
it (`render`) shows each reviewer's escaped, capped `summary` only. The security
summary is counts-only and must fullmatch
`<n> open[, <n> blocking][, <n> re-verified fixed]` (for example
`0 open, 3 re-verified fixed`); prose fails the check. A security `PASS` has an
open count of 0 and no findings; open items need `PASS WITH CONDITIONS`, one
condition each, or `FAIL`. Escalation and `BLOCKED` text and any iteration log
carry only `REVIEW_GATE_FAIL` lines, the checker's single `REVIEW_GATE_ERROR`
line on exit 2 and finding ids and roles, never security finding text; the
implementer reads detail from the local record.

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
      "model": "opus",
      "session": "subagent:gate-fr-nfr-reviewer",
      "commit": "<40-hex>",
      "mode": "full",
      "verdict": "PASS WITH CONDITIONS",
      "summary": "18 READY, 1 PARTIAL (owner decision recorded), 0 GAP",
      "evidence": "spec bundle path, requirement-to-test table",
      "conditions": [
        {"id": "C1", "text": "Record a load baseline", "resolved": true, "evidence": "commit abc123, test x"}
      ],
      "fr_nfr": {
        "ready": 18, "partial": 1, "gap": 0,
        "partial_decisions": [{"id": "NFR-4", "owner": "@maintainer", "decision": "Accepted for now"}]
      }
    }
  ]
}
```

A reviewer whose model differs from the routing table must carry a
`model_override_reason` of at least 10 letters or digits (for example the routed
model was unavailable).

### Checker

`skills/review-gate/scripts/review_gate_check.py` (Python 3.10+, stdlib only).
`--head` is required, must be 40 lowercase hex characters, and is compared with
the record's `head_sha` and every reviewer's `commit`.

Output contract (the implemented strings):

| Command | Exit | Output |
| --- | --- | --- |
| `check --record FILE --head SHA` | 0 | `REVIEW_GATE: PASS (6/6 on <sha12>)` |
| `check` | 1 | `REVIEW_GATE_FAIL: <role>: <reason>` lines (`<role>` is a reviewer role or `record`; at most 20 per role, then `and <n> more`), then `REVIEW_GATE_RERUN: <role,…>` when reviewers need a re-run |
| `render --record FILE --head SHA` | 0 | the Markdown table, only when the record passes `check` for that head |
| `render` | 1 | no table; `REVIEW_GATE_ERROR: render refused…` and the fail lines on stderr |
| any | 2 | `REVIEW_GATE_ERROR: <reason>` on stderr: bad arguments, malformed `--head`, unreadable, over 1 MiB, a list or object over 100 items, or invalid record |

The check fails closed, and the format is closed: the record, a reviewer entry, a
condition, a finding, `fr_nfr` and a partial decision accept only their
documented keys, and a duplicate key or too deep nesting is exit 2. The record
format document
(`shared/review-gate/skills/review-gate/references/record-format.md`) is the
source of truth for the list:

- Visible text has at least one letter or digit that is not a blank letter.
  Fixed values are compared as written, without stripping.
- No list or object, at any depth, holds more than 100 items (room above any
  real review); a larger one is exit 2 with one reason and its items are not
  checked, which bounds the time and memory of a rejected record.
- Record: at most 1 MiB; `schema`; a 40-hex `head_sha` equal to `--head`; a
  visible `plugin`; `target` exactly `PR #<n>` or `branch <name>` (no whitespace
  or category `C*` character in the name); `round` an integer 1 to 5; no unknown
  reviewer role (a `record` failure).
- Reviewer: exactly one per role; the expected agent; a visible `model` of the
  routed family in a documented form, or a `model_override_reason`, which
  whenever present has at least 10 letters or digits; a `session` with a
  documented prefix; a one-line `summary`; a 40-hex `commit` equal to
  `--head`; `mode` `full` (no `reviewed_commit`) or `delta` (a 40-hex
  `reviewed_commit` other than `commit`); visible `summary` and `evidence`; a
  security summary in the counts-only grammar; `fr_nfr` only on `fr-nfr`.
- `fr-nfr`: `ready` a non-negative integer, `gap` 0, `partial` equal to the
  number of partial decisions, `ready` plus `partial` at least 1, and each
  decision id well-formed and unique.
- Under `PASS` and `PASS WITH CONDITIONS`: `conditions` and `findings` are arrays
  when present; each has a well-formed unique id; a condition has `text`,
  `resolved: true` and `evidence`; a finding has `severity` `non-blocking` (a
  `blocking` one fails) and `location`, `failure` and `fix`.
- Security: no blocking count under a passing verdict; `PASS` has 0 open, no
  findings and no conditions (an accepted item stays open);
  `PASS WITH CONDITIONS` has 1 or more open, equal to the number of conditions
  and at least the number of findings. The open count is the number the reviewer
  reported, resolved items included.
- An entry with verdict `FAIL` is reported as failed.
- A condition is resolved when it was verified or when the owner accepted it. The
  orchestrator writes `resolved` and its `evidence`, which is not a change of the
  reply.
- A record that fails only through a transcription error is corrected to match
  the reply and checked again, without a new round; nothing is changed beyond the
  reply. Both rules are stated in full in the record format.

Ids and unknown names are echoed in `REVIEW_GATE_FAIL` lines only when they
fullmatch `[A-Za-z0-9][A-Za-z0-9._-]{0,31}`, else as `?`. At most 20 failure
lines are printed per role, then one `and <n> more` line.

`render` prints only validated values: role, agent, verdict and model name come
from fixed enums (the model shows as its family, or `other` for an overridden
model outside the known families),
the session and summary cells have control, format and surrogate characters
removed, are capped at 200 characters and escaped
(backslash, backtick, `*`, `_`, `[`, `]`, `<`, `>`, `&`, `!`, `@`, `#`, `|`, `~`
and `$` are backslash-escaped, newlines collapsed; `@` and `#` also get a
zero-width space so mentions and issue references do not link; `://`, `www.` and
`GH-` before a digit are defanged with a zero-width space so bare URLs and issue
shorthands do not autolink). The table is written as UTF-8.
Evidence,
conditions and findings are never printed for any role. The whole table is built
before any of it is printed.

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
  record; a non-zero `check` is `BLOCKED` (on exit 2 as the Loop section above
  says).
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
3. **Routing.** Planning, orchestration, verification and all six reviewers run
   on opus; implementation and every fix run on sonnet. The checker enforces opus
   for every reviewer; any other model needs a recorded `model_override_reason`.
   (An earlier revision of this PR routed the `fr-nfr` and `security` reviewers to
   a different model; the owner replaced that with opus for every review.)
4. **Interpreter.** The checker is stdlib-only and each plugin runs it with the
   exact command its lens map gives under "Checker command". devops runs it through
   its hash-verified trusted interpreter, `"$TRUSTED_PYTHON" -I`; the checker is
   inside its verified set. php, react and rust run
   `python3 "<plugin root>/skills/review-gate/scripts/review_gate_check.py"`,
   matching their path-scoped allowlist entry. The shared skill text never
   hard-codes a bare `python3` command.
5. **Round semantics.** 5 rounds per target (a pull request, or its branch before it exists), counted by
   the record's `round`. A new head never resets it, and records for another
   `target` never count. After `BLOCKED` at round 5 the run stops, a human decides,
   and the plugin does not start round 6. The checker enforces the cap by
   rejecting `round` above 5.
6. **Private detail stays local.** The record lives in the git directory.
   Escalation text, `BLOCKED` text and iteration logs carry only
   `REVIEW_GATE_FAIL` lines and finding ids and roles.
   **Amendment (2026-12-23):** on exit 2 they may also carry the checker's single
   `REVIEW_GATE_ERROR` line.
7. **Self-attestation limit.** The orchestrator writes the record, so the checker
   validates its shape and internal consistency, not its truth. A dishonest or
   mistaken orchestrator can still write a passing record. The controls are the
   independent reviewer sessions, the rendered table in the PR body, and the CI
   gate on this repository that reviews the shared gate itself.
