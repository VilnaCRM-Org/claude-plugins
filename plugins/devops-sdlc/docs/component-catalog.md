# Component catalog

`contract/component-catalog.yml` is the machine-readable list of the infrastructure components C-01 to C-37, in eight layers. It is read with the restricted YAML reader of the plugin and is checked by `scripts/component_catalog.py validate`. No version literal lives in it: pins live in `platform/versions.yaml` of the platform repository.

## What an entry holds

Each entry names the component, its layer, delivery kind and phase, the repository that owns it, the org plan ids it implements, the path globs it owns, the add-on pins it lists, its owning skill, its needs N1 to N10, its apply owners, its proofs and drills, its state (`defined`, `after-spike` or `deferred`), its `data_state` and its human steps.
A need is `Y`, `H` (a human step) or a dash with a reason. The agent never applies: every `H` need names an owner in `apply_owner`.

```text
python3 -I scripts/component_catalog.py validate
python3 -I scripts/component_catalog.py show C-nn
python3 -I scripts/component_catalog.py select --diff BASE..HEAD [--hints C-nn,...]
python3 -I scripts/component_catalog.py budget --selection FILE
```

## Selection

`select` maps the changed paths of a diff to components through their globs and prints sorted JSON: for each component its owning skill, applicable needs, apply owners, proofs, drills, human steps and `after_spike` entry. The diff wins over a hint. A changed add-on pin selects the component that lists it and always C-17, the owner of `platform/versions.yaml`.
A deleted file selects the component it belonged to.
A docs-only diff selects nothing. A path that matches no component and is not on the allow list is reported as `unowned`. A component in state `after-spike` is `blocked_by_spike` until a decision record of the spike holds a `Status: accepted` line; a change that is independent of the choice proceeds.

The selection is the input that the plan stage is meant to take: each selected component is to be listed in a "Components" section and only the owning skills are loaded. No command or agent of this plugin wires that step yet. The QA stage requires exactly the proofs of the selection; a required proof that does not run ends the run `ESCALATED`.

## The owning-skill rule

Each component has exactly one owning skill, and that skill holds exactly one section for the component. The section states the files, the rule and the evidence of each need, the proof line and the apply-owner line of the catalog. `component_catalog.py guide-rows` prints the decision-guide triage rows from the catalog and the skill folders, never from a literal count.
A second owner, a section in the wrong skill, two sections in one skill, or a section for an unknown component fails `tests/test_component_coverage.py`.

## Proofs

A proof belongs to the closed set of the catalog: the static gates G1 to G8, the runtime proofs R1 to R7 with their variants, the deletion and evidence proof DE, and the drills of the profile schema. `budget` sums the QA minutes of the selected proofs and fails over `quality.max_qa_minutes`, with the instruction to split the pull request.

## Add a 38th component in one pull request

A new platform part cannot land without a catalog entry, because its path is `unowned` and blocks the review. One pull request therefore holds:

1. The entry C-38 in `contract/component-catalog.yml` with all keys, its globs, needs, proofs and `data_state`, and no version literal.
2. The section of the component in its owning skill, with the proof line and the apply-owner line equal to the catalog.
3. The add-on pin key in `platform/versions.yaml` of the platform repository, if the component has one.
4. The tests: the validation and coverage tests of the catalog, and the version-literal test over the new text.
5. The count amendments: re-pin the count of 37 in `COMPONENT_COUNT` of `scripts/component_catalog.py`, in `LANDING_COMPONENTS` of `tests/component_state.py` and in the count assertions of `tests/test_component_catalog.py`.

Findings against the org plan that the new component exposes go to [the findings file](org-plan-findings.md); the plugin never edits the org plan.
