# Review gate record format

The gate record is one JSON file per head commit, written by the orchestrator
and read by `scripts/review_gate_check.py`. It lives at
`$(git rev-parse --git-dir)/review-gate/<head-sha>.json`, inside the git
directory, so it is never committed or pushed.

## Record

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `schema` | string | yes | Exactly `review-gate/v1` |
| `plugin` | string | yes | Non-empty name of the plugin that ran the gate |
| `target` | string | yes | Non-empty: `PR #<n>` once the pull request exists, `branch <name>` before it; nothing else |
| `head_sha` | string | yes | Full 40 lowercase hex head commit; must equal `--head` |
| `round` | integer | yes | Gate round for this `target`, 1 to 5 (see Rounds) |
| `reviewers` | array | yes | Exactly one entry per role, six in total |

## Reviewer entry

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `role` | string | yes | One of `fr-nfr`, `code`, `security`, `performance`, `architecture`, `qa-ops` |
| `agent` | string | yes | The gate agent name for the role (table below) |
| `model` | string | yes | Model the reviewer ran on: the family alias (`opus`, `sonnet`, ...) or a full model id of that family (for example `claude-opus-5-5`) |
| `model_override_reason` | string | when the `model` family is not the routed one | Why the routed model was not used; at least 10 characters |
| `session` | string | yes | Where it ran: `claude-p:<session or process id>`, `remote:<session id>` or `subagent:<agent>` |
| `commit` | string | yes | Full 40-hex head commit the verdict applies to; must equal `--head` |
| `mode` | string | yes | `full` or `delta` |
| `verdict` | string | yes | Exactly `PASS`, `PASS WITH CONDITIONS` or `FAIL` |
| `summary` | string | yes | One line for the public table (escaped and capped at 200 characters when rendered). For `security`: counts only, see Security summary |
| `evidence` | string | yes | Private evidence: where and how the reviewer verified. Never rendered |
| `conditions` | array | when verdict is `PASS WITH CONDITIONS` | At least one condition (below). When present under a passing verdict it must be an array |
| `findings` | array | no | Findings behind a `FAIL` or a condition; kept for the fix loop. When present under a passing verdict it must be an array, and every finding's `severity` must be exactly `blocking` or `non-blocking`; `blocking` fails the gate under `PASS` and `PASS WITH CONDITIONS` |
| `reviewed_commit` | string | in delta mode | Full 40-hex commit the earlier verdict covered; the delta is `reviewed_commit..commit` |
| `fr_nfr` | object | for `fr-nfr` only | Requirement counts (below) |

A condition is `{"id": "C1", "text": "...", "resolved": true, "evidence": "..."}`.
Every listed condition, under `PASS` and under `PASS WITH CONDITIONS` alike,
needs `resolved` as the boolean `true` and a non-empty `evidence`; the checker
rejects it otherwise. Ids echoed in `REVIEW_GATE_FAIL` lines (condition, finding,
unknown role) appear only if they fullmatch `[A-Za-z0-9][A-Za-z0-9._-]{0,31}`,
else as `?`.

`fr_nfr` is `{"ready": 18, "partial": 1, "gap": 0, "partial_decisions": [...]}`.
`gap` must be the integer `0`, `partial_decisions`, when present, must be an
array, `partial` must equal the number of `partial_decisions`, and each decision is `{"id": "NFR-4", "owner": "@maintainer",
"decision": "..."}` with all three fields non-empty.

## Routing table

| Role id | Agent | Default model |
| --- | --- | --- |
| `fr-nfr` | `gate-fr-nfr-reviewer` | `opus` |
| `code` | `gate-code-reviewer` | `opus` |
| `security` | `gate-security-reviewer` | `opus` |
| `performance` | `gate-performance-reviewer` | `opus` |
| `architecture` | `gate-architecture-reviewer` | `opus` |
| `qa-ops` | `gate-qa-ops-reviewer` | `opus` |

The check compares the model family: `opus` and a full id such as
`claude-opus-5-5` both count as opus, and `render` shows the family. A different
family needs a `model_override_reason` of at least 10 characters.

## Security summary

The `security` reviewer's `summary` must fullmatch this counts-only grammar
(ASCII digits, no other text, no trailing newline):

```text
<n> open[, <n> blocking][, <n> re-verified fixed]
```

Examples: `0 open`, `2 open, 1 blocking`, `0 open, 3 re-verified fixed`. Prose,
reordered clauses or any extra text fail the check. `PASS` needs an open count of
0; with open above 0 the verdict must be `PASS WITH CONDITIONS` or `FAIL`. A
summary with `blocking` above 0 fails the check under `PASS` or
`PASS WITH CONDITIONS`, so `2 open, 1 blocking` is valid only with `FAIL`.

## Rounds

Each target (one pull request or, before it exists, one branch) gets at most 5 gate rounds, counted by
`round`. A new head never resets the count and records for any other `target`
never count. Once a pull request exists the target is `PR #<n>`; before that it is
`branch <name>`, and rounds recorded for `branch <name>` count towards `PR #<n>`
for that branch's pull request (next round = highest round across both + 1), so
opening the PR never restarts the count. Before computing or reserving a new
round, run `<checker command> check` on the record for the current head; on exit 0
reuse it (render the table) and spend no round. The 5-round cap applies only when
no passing record exists for the head. The checker rejects `round` outside 1 to 5.
After `BLOCKED` at round 5 the run stops and a human decides; the plugin must not
start round 6.

## Checker

Run the checker with the exact command the plugin lens map gives under its
"Checker command" heading, never an interpreter command of your own:

```text
<checker command> check  --record <record file> --head <40-hex sha>
<checker command> render --record <record file> --head <40-hex sha>
```

`--head` must be 40 lowercase hex characters, else exit 2 (`REVIEW_GATE_ERROR`).
`check` exits 0 on `REVIEW_GATE: PASS (6/6 on <sha12>)` and 1 with
`REVIEW_GATE_FAIL: <role>: <reason>` lines plus `REVIEW_GATE_RERUN: <roles>`.
`render` prints the table only for a record that passes `check` for that head,
and never prints evidence, conditions or findings. Cells have URL schemes
(`://`) and `www.` defanged with a zero-width space so they do not autolink.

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
block. The orchestrator transcribes it into the record and adds `agent`,
`model`, `session` and `round` itself.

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
- `security` puts counts in `summary` (for example `0 open, 3 re-verified fixed`,
  grammar above) and every detail in `evidence` and `findings` only. Escalation
  text and iteration logs never repeat that detail.
- `fr_nfr` appears for `fr-nfr` and for no other role.
