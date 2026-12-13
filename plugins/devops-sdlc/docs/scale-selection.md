# Delivery-scale selection

The delivery scale decides how much planning a change gets. `scripts/scale_select.py` computes it from seven measurable signals and the profile globs, never from judgement, and records the reason. The scale is one of `quick-flow`, `bmad-method` or `enterprise`.

```text
python3 -I scripts/scale_select.py --changes FILE [--profile FILE] [--repo DIR] [--label scale:NAME] [--protected FILE]
python3 -I scripts/scale_select.py bundle-check --scale S --dir D [--ledger FILE]
python3 -I scripts/scale_select.py platform --selection FILE [--catalog PATH] [--profile FILE] [--sizes FILE]
```

## Input

The change list is written by the planner from the plan:

```json
{"files": [{"path": "charts/a/templates/x.yaml", "lines": 12}], "contract_change": "none"}
```

`contract_change` is `none`, `additive` or `breaking`. Without `--profile` the profile is `<repo>/.claude/devops-sdlc.yml`; it is validated first and a violation prints the `VIOLATION:` lines and exits 1. Without `--protected` the file `<repo>/protected-config.toml` is read when it exists; its `files` entries count as protected paths (S5).

## Signals

| Signal | Computation | Profile key |
| --- | --- | --- |
| S1 services touched | Distinct service directories: the path segment directly under the first matching `scale.service_roots` prefix. `charts/a/x` and `charts/b/y` are two, any number of files of `charts/a` are one. A file directly under a root is no service. | `scale.service_roots` |
| S2 DB migration | Any file matches `scale.migration_globs`. | `scale.migration_globs` |
| S3 contract change | The input field. | none |
| S4 hosting layer or IAM | Any file matches `scale.hosting_globs`. | `scale.hosting_globs` |
| S5 protected path | Any file matches `scale.protected_globs` or an entry of `protected-config.toml`. | `scale.protected_globs` |
| S6 blast radius | Any file matches `scale.shared_globs`. | `scale.shared_globs` |
| S7 planned diff lines | The sum of `lines`. | none |

Globs use `**/` for any number of directories (including none), `**` for anything, `*` for one path segment and `?` for one character.

## Rule

In this order, the first branch that holds decides:

1. `enterprise` when S4, S5 or S6 holds, or S1 is at least `scale.enterprise_min_services` (3), or S3 is `breaking`.
2. `quick-flow` when S1 is at most 1, none of S2 to S6 holds and S7 is at most `scale.quick_max_lines` (200).
3. `bmad-method` otherwise.

Both thresholds are tighten-only: `validate_profile.py` rejects `scale.quick_max_lines` above 200 and `scale.enterprise_min_services` above 3.

## Label

An issue label `scale:<name>` may raise the result (order `quick-flow`, `bmad-method`, `enterprise`) and never lowers it. A lowering label leaves the scale unchanged, sets `label_ignored` to true and adds a note to `degrade_notes`. A label that is not one of the three names is a usage error (exit 2).

## Output

```json
{"signals": {"S1": 2, "S2": true, "S3": "additive", "S4": false, "S5": false, "S6": true, "S7": 640},
 "scale": "enterprise", "reason": "enterprise: S6 blast radius holds", "label": null,
 "label_ignored": false, "degrade_notes": []}
```

`reason` starts with the scale and names the deciding branch. The planning command writes the same object to `scale-decision.json` in the bundle, to the `SCALE:` line of the state comment and to the result record (`scale`, `scale_reason` and `services_touched`, the integer S1).

## Bundle check

`bundle-check` lists what a planning bundle still lacks and exits 1, or prints `COMPLETE` and exits 0.

| Scale | Required files |
| --- | --- |
| `quick-flow` | `prd.md` (tech-spec depth), `epics.md`, `scale-decision.json`, `rollout-plan.md`, `flag-plan.md`, `contract-table.md`, and `migration-plan.md` when `signals.S2` of `scale-decision.json` is true |
| `bmad-method` | The quick-flow files, `research.md`, `product-brief.md` |
| `enterprise` | The bmad-method files, `architecture.md`, `implementation-readiness.md` with a `Verdict:` line |

At every scale `prd.md` needs headings that begin with `Executive Summary`, `Functional Requirements`, `Non-Functional Requirements` and `Product Scope`. Each finding is one line `MISSING: <file>` or `MISSING: prd.md heading: <name>`.

When `--ledger FILE` is given for an enterprise bundle, the ledger must also mention `rollout-safety-reviewer`.
The check is by name only: it looks for the reviewer name anywhere in the ledger and does not read a verdict,
so a FAILED or SKIPPED entry still satisfies it and `COMPLETE` is not proof of a passing review: treat the reviewer result as unverified and read its verdict in the ledger until the ledger schema lands and the check can read it.
When the name is absent `MISSING: ledger entry: rollout-safety-reviewer pass` is printed.

The ledger writer is a later story, so the check stays opt-in until the ledger schema lands. Until then an enterprise run without `--ledger` prints `degrade_notes: enterprise: rollout-safety-reviewer pass not checked, no --ledger` and still exits 0. The follow-up is to make the ledger mandatory for enterprise once Epic 5 and Epic 6 define it.

Exit codes: 0 success, 1 invalid profile or incomplete bundle, 2 usage error or unreadable input.

## Platform short form

A sizing or platform change has no service directories to count, so `platform` takes the output of `component_catalog.py select` instead of a change list. It prints one JSON object whose `checks` list
holds every required proof and every drill of the selected components (each with the component ids that need it) and, last, the cost check. Without `--profile` the cost row is the bare node count;
with `--profile` it is the `cost_check.py money` run on the profile `cost` block.

`--sizes` is a file with `main_nodes`, or with `nodes` (its length counts). A count above three adds the three-node limit finding to `findings` and the run exits 1. Without `--profile` and without
`--sizes` no sizing input was read, so the cost row reads `outcome: not run` with the reason `no sizing input`; it is never a pass. A `main_nodes` that is not an integer or a `nodes` that is not a
list exits 2. A component id that the catalog does not hold, an unreadable file or a profile without a usable `cost` block exits 2; a clean run exits 0.
