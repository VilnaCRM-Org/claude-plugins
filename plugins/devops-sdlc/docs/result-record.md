# Result record

Every run of a devops-sdlc command ends, on every path, with one result record. The record is a JSON object with a fixed core that every worker plugin and the team lead read the same way, plus one namespaced extension object per worker. `scripts/result_record.py` renders, validates and posts it (FR-5, NFR-14).

The core schema is `schemas/sdlc-result-record.schema.json` at the marketplace root. The plugin vendors a byte-identical copy at `contract/result-record.core.schema.json`, and `tests/test_result_record.py` fails on any difference. When the two copies change, change both in one commit.

## Core keys

The keys appear in this order. `escalation` appears only when `status` is `ESCALATED`.

| Key | Meaning |
| --- | --- |
| `schema_version` | The integer `1`. |
| `status` | `SUCCESS` or `ESCALATED`. |
| `worker` | The plugin that wrote the record, such as `devops-sdlc`. Matches `^[a-z][a-z0-9-]*$`. |
| `plugin_version` | The version of that plugin. |
| `issue`, `pr` | The issue number and the pull request number, or `null` when no pull request exists. |
| `branch`, `head_sha` | The branch and the 7 to 40 digit lowercase hex commit the record is keyed by. |
| `stages` | Objects with `stage`, `result` (`PASS`, `IN_PROGRESS`, `ESCALATED`) and `iterations`. |
| `gates` | Objects with `name`, `outcome` (`passed`, `failed`, `not run`) and `reason`. |
| `evidence` | Paths of logs and reports. |
| `degrade_notes` | One line per degraded behavior, such as a skipped optional check or a hand-off. |
| `escalation` | `stage`, `exit_condition`, `blocking_finding`, `recommended_action` and `owner`. |
| `extensions` | One object per worker. |

## The devops-sdlc extension

`extensions.devops-sdlc` holds `scale` (`quick-flow`, `bmad-method` or `enterprise`), `scale_reason`, `services_touched` (the integer S1 of the scale decision), `flags` and `rollouts` (names). A
`SUCCESS` record of this worker must hold all five. Three more keys are optional and checked when present (Story 8.35): `components`, `mcp` and `best_practices`. The namespace of another worker is
checked only to be an object; its strings still pass the secret check.

### Components, MCP and best-practice keys

- `components`: the sorted array of the selected component ids (`C-nn`, no duplicates); it is empty for a docs-only run (`extension-components`).
- `mcp`: the summary of `target/do-sdlc/mcp-calls.jsonl` as `mcp_guard.py summary` prints it: `calls`, `counts` per server and class, and `denied` (server, tool, reason). `validate --mcp-log FILE` requires it to equal the summary of that file (`mcp-log`). The log holds only an argument hash and size, and `render` redacts the summary, so no credential value reaches the record (`extension-mcp`).
- `best_practices`: the line `best-practices: N applicable, N pass, N not applicable, N blocking fail` printed by `best_practice.py check`. A `SUCCESS` record needs 0 blocking fail (`extension-best-practices`, `best-practices-blocking`).

`render` fills them from `--components IDS` (comma separated, empty for none), `--mcp-log FILE` and `--best-practices LINE`.

## Facts file of an escalated run

`render` reads a facts file with every core key except `schema_version`, `pr`, `evidence`, `degrade_notes` and `extensions`, which default. The facts of an `ESCALATED` run that stops before a feature branch exists, such as the setup-failure path of `/do-sdlc`, use the checked-out branch and `git rev-parse HEAD`:

```json
{"status": "ESCALATED", "worker": "devops-sdlc", "plugin_version": "<plugin version>", "issue": 31,
 "branch": "<current branch>", "head_sha": "<git rev-parse HEAD>", "stages": [], "gates": [],
 "escalation": {"stage": "0", "exit_condition": "profile valid and governance block present",
  "blocking_finding": "<what failed>", "recommended_action": "<fix>", "owner": "<maintainer>"}}
```

Write the file with a shell redirect, never an editor tool.

## Commands

Run them with `python3 -I plugins/devops-sdlc/scripts/result_record.py`.

| Command | Behavior |
| --- | --- |
| `render FACTS [--format json or report] [--task T] [--slug S or --out FILE]` | Reads the facts of a finished run, stamps `schema_version`, orders the keys and drops `escalation` from a `SUCCESS` record. `--slug S` writes the record to `target/do-sdlc/result/<issue>-S.json`, scoped to the issue of the record; `--out` writes to exactly the `FILE` given (see the note below). |
| `validate [--profile P] [--base B --head H or --changes FILE] RECORD` | Prints `VALID` and exits 0, or one `VIOLATION: <rule>: <detail>` line per broken rule and exits 1. |
| `post [--profile P] [--base B --head H or --changes FILE] [--repo R] [--mcp-log FILE] --issue N [--pr M] [--allow-network] RECORD` | Validates first with the same inputs and refuses to post an invalid record (exit 1). A record that carries an `mcp` summary needs `--mcp-log`: without it the post is refused, and with it the summary must equal the summary of the log. Then writes one comment on the issue and one on the pull request. The repository comes from `--repo` or `project.repo` of the profile. |

Note: `--slug` takes lowercase letters and digits, separated by single hyphens, and cannot be combined with `--out`. Both create missing parent directories; `--out` applies no issue scoping, so a run that uses it must pass its own path or overlapping runs overwrite each other.

Exit codes: 0 success, 1 invalid record or failure, 2 usage, unreadable input or posting without `--allow-network`, 3 comment conflict.

## Comment

The comment starts with the marker `<!-- sdlc-result -->`, then a line `<!-- head: <head_sha> -->`, then the record in a fenced `json` block. It is found by marker and author. A second post for the same head SHA edits that comment, and a post for another head SHA creates a new one. Every body passes the redactor before it is posted.

## Human report

`render --format report` prints eight fields, in this order: `task`, `branch`, `result`, `stages`, `artifacts`, `degrade_notes`, `targets_not_run` and `escalation`. The value of `result:` equals the record `status`.

## Validation rules

`validate` reports every rule that a record breaks:

- `core-key`: a missing core key, or a key outside the core and `extensions`.
- `status`, `schema-version`, `worker`, `issue`, `pr`, `head-sha` and the other scalar rules: a value of the wrong type or outside its vocabulary.
- `stage-*`, `gate-*`, `escalation-*`, `extension-*`: the shape of the nested objects, including a key outside the five of `extensions.devops-sdlc` and a `scale` outside the three names.
- `escalation-missing` and `escalation-on-success`: `ESCALATED` needs `escalation`, `SUCCESS` has none.
- `failed-gate`: a `failed` gate in a `SUCCESS` record.
- `not-run-gate`: a `not run` required gate in a `SUCCESS` record. The required gates are `quality.required_gates` of the profile; without a profile every gate of the record is required.
- `required-gate-missing`: with a profile, a required gate that the record does not list.
- `fr-nfr-gate`: a `SUCCESS` record needs the gate `fr-nfr-gate` with outcome `passed`.
- `review-gate`: a `SUCCESS` record needs the gate `review-gate` with outcome `passed`, which the finish step records only after `review_gate_check.py check` exited 0 on the head SHA of the record.
  A record of an earlier release without that gate is invalid for a `SUCCESS` result; an `ESCALATED` record needs no such gate. The rendered table of the gate belongs to the pull request body and the close-out, never to a secret-bearing field.
- `secret-shape`: a string or key that the redactor would change.

## The two accepted `not run` gates

A `SUCCESS` record accepts a `not run` required gate in exactly two cases, and they may coexist (FR-5, FR-39).

Gate RS with reason `not applicable` means that no service directory is touched. It is valid only when `extensions.devops-sdlc.services_touched` is 0 and equals the S1 that `validate` recomputes with `scale_select.py` from the change list (`--changes FILE`) or from `git diff --name-only B...H` (`--base B --head H`). The check runs for a record of any status that claims it.

Without `--profile`, or without a diff or change list, the record is rejected (`rs-not-applicable`). Every other record, an `ESCALATED` one on the setup-failure path included, validates without them.

Gate R3 with reason `not applicable: bootstrap, stack not yet available` is the bootstrap waiver. It needs all of these (`bootstrap-waiver`):

- a `bootstrap-mode:` line in `degrade_notes` that names the `approval_ref` of the profile entry;
- a `bootstrap` profile entry that waives exactly `R3`, lists the current repository, has an `until` date that has not passed, names `approved_by` and `approval_ref`, and sits beside an unmapped `make.stack_test`;
- a platform contract whose `stack.status` is not `available` and whose `contract_version` does not exceed the `contract_version_ceiling` of the entry. The contract is read from `contract/platform-contract.yml` or from `--contract FILE`.

Any other `not run` required gate, including R3 or RS with another reason, makes the record invalid.
