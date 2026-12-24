# Review gate record format

The gate record is one JSON file per head commit, written by the orchestrator
and read by `scripts/review_gate_check.py`. It lives at
`$(git rev-parse --git-dir)/review-gate/<head-sha>.json`, inside the git
directory, so it is never committed or pushed.

## Closed format

The record format is closed. The record, a reviewer entry, a condition, a
finding, `fr_nfr` and a partial decision hold only the keys listed below; any
other key fails the check. A key appears at most once in an object.
No array or object in the record, at any depth, holds more than 100 items (the
conditions, findings or partial decisions of an entry among them); a larger one
is exit 2 with one reason, and its items are not checked.

"Visible text" means a string with at least one letter or digit (Unicode category
`L*` or `N*`), not counting the blank letters U+115F, U+1160,
U+3164, U+FFA0, U+13441 and U+13442.
A well-formed id is a string that fullmatches `[A-Za-z0-9][A-Za-z0-9._-]{0,31}`.
Fixed values (`schema`, `role`, `agent`, `model`, `verdict`, `mode`, `severity`,
ids, `target`, commits) are compared as written: surrounding spaces or line
breaks are not stripped.

Every character of category `C*` is refused in a branch name, zero-width joiner
(U+200D) and non-joiner (U+200C) included, although git accepts them. A branch
whose name holds one (some emoji sequences and scripts use them) has no
`branch <name>` target: rename it before the first gate round, or run the gate
once the pull request exists and use `PR #<n>`.

The checker reads one record. It cannot verify what a text claims: that a session
or commit exists, that `reviewed_commit` is an ancestor, that an owner accepted
anything or that the counts are the reviewer's own.

## Record

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `schema` | string | yes | Exactly `review-gate/v1` |
| `plugin` | string | yes | Name of the plugin that ran the gate; visible text (not compared with the plugin) |
| `target` | string | yes | `PR #<n>` once the pull request exists (`<n>` a positive number without a leading zero), `branch <name>` before it; nothing else. `<name>` is not empty and holds no whitespace and no character of Unicode category `C*` (control, format, surrogate, private use, unassigned). Which of the two applies is not checked |
| `head_sha` | string | yes | Full 40 lowercase hex head commit; must equal `--head` |
| `round` | integer | yes | Gate round for this `target`, 1 to 5 (see Rounds) |
| `reviewers` | array | yes | Exactly one entry per role, six in total |

## Reviewer entry

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `role` | string | yes | One of `fr-nfr`, `code`, `security`, `performance`, `architecture`, `qa-ops` |
| `agent` | string | yes | The gate agent name for the role (table below) |
| `model` | string | yes | Model the reviewer ran on (see Routing table); visible text, also with an override reason |
| `model_override_reason` | string | when the `model` family is not the routed one | Why the routed model was not used. Whenever present: a string with at least 10 letters or digits (as counted for visible text) |
| `session` | string | yes | Where it ran: `claude-p:<session or process id>`, `remote:<session id>` or `subagent:<agent>`; one of these prefixes, as written, followed by visible text (the name is not checked further) |
| `commit` | string | yes | Full 40-hex head commit the verdict applies to; must equal `--head` |
| `mode` | string | yes | `full` or `delta` |
| `reviewed_commit` | string | in delta mode only | Full 40-hex commit the earlier verdict covered, different from `commit`; the delta is `reviewed_commit..commit`. Absent in full mode |
| `verdict` | string | yes | Exactly `PASS`, `PASS WITH CONDITIONS` or `FAIL` |
| `summary` | string | yes | Visible text on one line, without any line break, also at the end; for the public table (see Checker). For `security`: counts only, see Security summary |
| `evidence` | string | yes | Private evidence: where and how the reviewer verified; visible text. Never rendered |
| `conditions` | array | when verdict is `PASS WITH CONDITIONS` | At least one condition then (below) |
| `findings` | array | no | Findings behind a `FAIL` or a condition; kept for the fix loop (below) |
| `fr_nfr` | object | for `fr-nfr`, not allowed for another role | Requirement counts (below) |

An entry with verdict `FAIL` fails the gate, and its `conditions` and `findings`
are not checked further; its other fields, `fr_nfr` and the security summary
grammar are. The rules for conditions, findings and the security counts below
apply to every passing verdict.

## Conditions

A condition is `{"id": "C1", "text": "...", "resolved": true, "evidence": "..."}`:
a well-formed `id`, unique among the entry's conditions, a visible `text`,
`resolved` as the boolean `true` and a visible `evidence`. This holds under
`PASS` as well as under `PASS WITH CONDITIONS`.

`resolved` means that the condition needs no further work on this head: either
it was met, and `evidence` says how that was verified, or its item stays open and
the owner recorded an acceptance of it. The acceptance is then the `evidence`:
who accepted, when and where. Neither the reviewer nor the orchestrator can
accept on the owner's behalf. An accepted item stays counted as open. The
orchestrator writes `resolved` and `evidence`, which is not a change of the
reply. The checker tests only the boolean and that `evidence` is visible text.

## Findings

A finding is `{"id": "F1", "severity": "non-blocking", "location": "file:line",
"failure": "...", "fix": "..."}`: a well-formed `id`, unique among the entry's
findings, a `severity` of exactly `blocking` or `non-blocking`, and visible
`location`, `failure` and `fix`. A passing entry holds `non-blocking` findings
only. The `file:line` form of `location` is not checked.

## FR/NFR counts

`fr_nfr` is `{"ready": 18, "partial": 1, "gap": 0, "partial_decisions": [...]}`.
`ready` is a non-negative integer, `gap` is the integer `0`, `partial` is an
integer equal to the number of `partial_decisions` (none when the array is left
out), and `ready` plus `partial` is at least 1. Each decision is
`{"id": "NFR-4", "owner": "@maintainer", "decision": "..."}` with all three
fields visible text; the `id` is well-formed and unique among the partial
decisions. Who `owner` names is not checked.

Ids echoed in `REVIEW_GATE_FAIL` lines (condition, finding, partial decision,
unknown role, undocumented or duplicate key) appear only if well-formed, else as
`?`.

## Routing table

| Role id | Agent | Default model |
| --- | --- | --- |
| `fr-nfr` | `gate-fr-nfr-reviewer` | `opus` |
| `code` | `gate-code-reviewer` | `opus` |
| `security` | `gate-security-reviewer` | `opus` |
| `performance` | `gate-performance-reviewer` | `opus` |
| `architecture` | `gate-architecture-reviewer` | `opus` |
| `qa-ops` | `gate-qa-ops-reviewer` | `opus` |

The check compares the model family (`fable`, `opus`, `sonnet`, `haiku`).
`model` takes one of these forms:

- the alias, for example `opus`;
- `claude-<family>-<version>`, where the version is one or two numbers of one or
  two digits, then an optional eight-digit date and an optional `[1m]`, for
  example `claude-opus-5-5`;
- the older `claude-<version>-<family>-<date>`, where the version is one or two
  single digits and the date is eight digits or `latest`, for example
  `claude-3-opus-20240229`.

`render` shows the family. Another family, or another form, needs a
`model_override_reason`; `render` shows `other` when no form matches.

## Security summary

The `security` reviewer's `summary` must fullmatch this counts-only grammar
(ASCII digits, no other text, no trailing newline):

```text
<n> open[, <n> blocking][, <n> re-verified fixed]
```

Examples: `0 open`, `2 open, 1 blocking`, `0 open, 3 re-verified fixed`. Prose,
reordered clauses or any extra text fail the check.

- `PASS` has `0 open` and lists no findings and no conditions: an accepted item
  stays open and needs `PASS WITH CONDITIONS`.
- `PASS WITH CONDITIONS` has 1 or more open items: the open count equals the
  number of conditions (one condition per open item; only the numbers are
  compared) and is at least the number of findings.
- The open count is the number the reviewer reported. It is taken before any
  condition is resolved, so it includes items that were later resolved and is
  never lowered in the record.
- A `blocking` count above 0 fails the check under `PASS` and
  `PASS WITH CONDITIONS`, so `2 open, 1 blocking` is valid only with `FAIL`.

## Rounds

Each target (one pull request or, before it exists, one branch) gets at most 5
gate rounds, counted by `round`. A new head never resets the count and records
for any other `target` never count. Once a pull request exists the target is
`PR #<n>`; before that it is `branch <name>`, and rounds recorded for
`branch <name>` count towards `PR #<n>` for that branch's pull request (next
round = highest round across both + 1), so opening the PR never restarts the
count. Reuse comes before counting ([Loop](../SKILL.md#loop) step 0 of the
skill): a record of the head that exits 1 starts no round, and step 4 goes on
with it, also after round 5. After an exit 2 stop a human renames a rejected record to
`<head-sha>.round-<n>.rejected` and that round stays spent
([Rounds](../SKILL.md#rounds) of the skill). The 5-round cap applies only when no
passing record exists for the head, and only to starting a round. The checker rejects `round` outside 1 to 5; it does not check how
rounds were counted. After `BLOCKED` at round 5 the run stops and a human
decides; the plugin must not start round 6.

## Checker

Run the checker with the exact command the plugin lens map gives under its
"Checker command" heading, never an interpreter command of your own:

```text
<checker command> check  --record <record file> --head <40-hex sha>
<checker command> render --record <record file> --head <40-hex sha>
```

`--head` must be 40 lowercase hex characters, else exit 2 (`REVIEW_GATE_ERROR`).
Exit 2 is also the answer to bad arguments and to a record that cannot be read:
a missing or unreadable file, more than 1 MiB (1048576 bytes), not UTF-8 JSON,
not an object, `reviewers` not an array of objects, a duplicate key, too deep
nesting or an array or object with more than 100 items. An error names at most
the record file, never its directory or an argument value; a duplicate-key error
also names the key (`?` when it is not a well-formed id). What a run does on exit 2 is in the
[Loop](../SKILL.md#loop) of the skill. `check` exits 0 on `REVIEW_GATE: PASS (6/6 on <sha12>)` and 1 with
`REVIEW_GATE_FAIL: <role>: <reason>` lines, where `<role>` is one of the six
roles or `record` (an unknown role is a `record` failure), plus
`REVIEW_GATE_RERUN: <roles>` when a reviewer role fails. At most 20 failure lines
are printed per `<role>`, then one `REVIEW_GATE_FAIL: <role>: and <n> more`
line.

`render` prints the table only for a record that passes `check` for that head
(else exit 1), and never prints evidence, conditions or findings. Session and
summary cells have control, format and surrogate characters removed and
whitespace collapsed, are capped at 200 characters before escaping and have
Markdown characters (including `~` and `$`) escaped. `@`, `#`, `://`, `www.` and
`GH-` before a digit (any case) get a zero-width space so they do not autolink.
The table is written as UTF-8.

## Corrections

The record is never edited to make the check pass: verdicts, counts, findings and
conditions are never changed beyond the reviewer's reply. A record that fails
only because it was transcribed wrongly (a mistyped key, value or format) is
corrected to match the reply exactly, and that is not a new round. The fields the
orchestrator adds itself (`agent`, `model`, `session`, `target`) are corrected
only to what actually happened; `round` is never lowered. `resolved` and the
resolution `evidence` of a condition record only what was verified or what the
owner accepted (see Conditions). A reply that itself breaks a rule of this
document is not repaired in the record: the reviewer runs again as the
[Loop](../SKILL.md#loop) says (after an exit 2 stop, when a human runs the gate
again).

## Example

```json
{
  "schema": "review-gate/v1",
  "plugin": "example-plugin",
  "target": "PR #123",
  "head_sha": "0123456789abcdef0123456789abcdef01234567",
  "round": 2,
  "reviewers": [
    {
      "role": "fr-nfr",
      "agent": "gate-fr-nfr-reviewer",
      "model": "opus",
      "session": "subagent:gate-fr-nfr-reviewer",
      "commit": "0123456789abcdef0123456789abcdef01234567",
      "mode": "full",
      "verdict": "PASS WITH CONDITIONS",
      "summary": "18 READY, 1 PARTIAL (owner decision recorded), 0 GAP",
      "evidence": "spec bundle path, requirement-to-test table",
      "conditions": [
        {"id": "C1", "text": "Record a load baseline", "resolved": true,
         "evidence": "commit abc123, test x"}
      ],
      "fr_nfr": {
        "ready": 18, "partial": 1, "gap": 0,
        "partial_decisions": [
          {"id": "NFR-4", "owner": "@maintainer", "decision": "Accepted for now"}
        ]
      }
    }
  ]
}
```

The example shows one entry; a real record carries all six.

## Reviewer reply format

Every gate agent ends its reply with exactly one fenced `review-gate-reply`
block. The orchestrator transcribes it into the record, adds `agent`, `model` and
`session` to the entry and `resolved` and `evidence` to each condition, and sets
the record's own fields, `round` among them.

```review-gate-reply
role: <role id>
verdict: PASS | PASS WITH CONDITIONS | FAIL
commit: <full head sha reviewed>
mode: full | delta
reviewed_commit: <earlier commit, delta mode only>
summary: <one line, public; security: counts only>
evidence: <private: what was read, run and compared>
conditions:
  - id: C1
    text: <what must be done before the condition is resolved>
findings:
  - id: F1
    severity: blocking | non-blocking
    location: <file:line>
    failure: <the concrete input or state that goes wrong>
    fix: <the root-cause correction>
fr_nfr:                      # fr-nfr only
  ready: <n>
  partial: <n>
  gap: <n>
  partial_decisions:
    - id: <requirement id>
      owner: <who decided>
      decision: <the recorded decision>
```

Rules for the reply:

- `commit` is the head the reviewer actually checked out and read.
- `FAIL` lists at least one blocking finding; `PASS WITH CONDITIONS` lists at
  least one condition; `PASS` lists neither blocking findings nor open conditions.
- `summary` is one line. No list or object holds more than 100 items: more than
  100 findings are grouped.
- An empty `conditions`, `findings` or `partial_decisions` is written as `[]` or
  left out, never as a bare key or `null`. `reviewed_commit` is left out in full
  mode.
- Only the keys shown here are used, with a unique id for each condition and
  finding and every finding field filled in.
- `security` lists no findings and no conditions under `PASS`; under
  `PASS WITH CONDITIONS` it lists one condition per open item and no more
  findings than open items.
- `security` puts counts in `summary` (for example `0 open, 3 re-verified fixed`,
  grammar above) and every detail in `evidence` and `findings` only. Escalation
  text and iteration logs never repeat that detail.
- `fr_nfr` appears for `fr-nfr` and for no other role.

The checker does not inspect the findings and conditions of a `FAIL` entry, so
these rules, a blocking finding under `FAIL` among them, are the reviewer's to
keep there.
