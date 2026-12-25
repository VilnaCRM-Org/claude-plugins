---
stepsCompleted:
  [
    step-01-validate-prerequisites,
    step-02-design-epics,
    step-03-create-stories,
    step-04-final-validation,
  ]
inputDocuments:
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/prd.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/architecture.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/research.md
  - specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/epics.md (format reference)
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/epics.md (delta bundle, Epic 8; integrated 2026-12-13)
workflowType: "epics-stories"
project_name: "devops-sdlc"
date: 2026-11-29
author: BMAD PM/SM agents (bmad-create-epics-and-stories), autonomous run for the product owner's surrogate
mode: autonomous (C menus answered by the surrogate; every decision recorded as an Assumption)
---

# Epics and Stories: Kubernetes-native `devops-sdlc` Claude Code Plugin (0.2.0)

## Overview

This document decomposes the PRD (40 FRs, 21 NFRs) and the architecture (the implementation contract, which wins over the PRD where it names an amendment) into 7 epics and 71 stories (the original 0.2.0 baseline: 30 execution waves and 359 acceptance criteria). Epic 8 of the delta bundle is part of the same plan (see the integration paragraph below). Paths are relative to
`plugins/devops-sdlc/` unless prefixed `repo/` (the marketplace root). "Story N.M" and "V1 to V8" are defined in this file;
"AM-n" and "ADR-n" are the architecture's.

> Integration of the delta bundle (applied 2026-12-13, readiness finding IR-82): the delta bundle `specs/autonomous/2026-12-12-devops-sdlc-infra-components/` adds Epic 8 (Stories 8.1 to 8.54, 307 acceptance criteria, FR-41 to FR-84 and NFR-22 to NFR-38) and extends this plan.
> The merged plan has 8 epics, 125 stories, 41 waves and 672 acceptance criteria (307 of Epic 8 plus the 365 of this bundle: the 0.2.0 baseline of
> 359 plus six criteria added later, one to Story 6.5 by IR-84 and the rest to Stories 1.2, 4.4 and 7.5). No story id of this file
> changes and no story is removed or split. The Epic 8 stories, their assumptions A17 to A24 and their wave names E1 to E11 are in the delta `epics.md`; this file carries the edges to them, the merged Wave Plan and the changed counts. Where a story below has an integration note, the note is a binding addition to the criteria of that story and is counted in no total. Wherever a
> figure of the original plan is kept for history or for a retained 0.1.0 fact, the text says so.

> Assumption A1: the BMAD workflow `bmad-create-epics-and-stories` ran non-interactively. Step 1 extracted 40 FRs and 21 NFRs; step 2 designed the epics; step 3 wrote the stories; step 4 validated coverage, dependencies and file ownership (results in "FR Coverage Map" and "Validation"). Every menu was answered with the recommended option.
>
> Assumption A2 (releasable at each release point): "releasable" means the plugin installs, the V1 to V8 gates exit 0 with the retained 0.1.0 suites still running, no command, agent or skill refers to a missing component, no 0.1.0 command or agent references skill content that a story changed (checked by `tests/test_release_points.py`, created in Story 4.2 and run with
> `RELEASE_POINT=1 RELEASE_EPIC=<n>` at the ends of Epics 4 to 7; at the ends of Epics 1 to 3 the same property is checked by `component_state.py check --epic <n>` of Story 1.14, because the test module does not exist before Story 4.2), and the documentation describes what is shipped. The retained suites pin 0.1.0 totals and text: `tests/test_prompt_contracts.py` requires
> exactly 8 commands, 7 agents and 14 skills, the 0.1.0 contract strings (`validate-profile --repo .`, `Only PASSED satisfies a required gate.`, `Return PASSED, FAILED, SKIPPED or BLOCKED`) in every one of them and both guides to list exactly the skill folders; `tests/prompt_judge.py` pins 31 artifacts and `tests/test_prompt_judge.py` asserts 31; `tests/test_scenarios.py`
> asserts 36 scenarios and changes only with `tests/scenarios.json` in Stories 6.1 and 6.6 (plus the one relocation edit of Story 1.4); the retained agent CLI caps the whole prompt corpus at `MAX_CONTEXT = 330_000` bytes and the 0.1.0 corpus already measures 326,104 (A14); the retained prompt judge bounds the whole plugin tree at `MAX_SNAPSHOT_BYTES = 2_000_000` bytes and
> `MAX_FILES = 500` and the 0.1.0 tree already measures 950,094 bytes in 72 files (A16); and the CI job must be able to resolve the base ref (A10). Without a change V1 would fail from the first fixture-heavy stories (the plugin snapshot of the prompt judge, A16) and from Story 4.1 (two new skill folders) and at every new agent or rewritten command of Epic 5, until Stories 6.1,
> 6.2 and 6.5. Story 1.14 (ADR-37) therefore comes first, with Story 1.17 for the path-specific assertions: the suites measure the 0.1.0 set read at the base ref and a declared component manifest, assert the 0.1.0 contract strings only on components unchanged since the base, and require the exact guide inventory once a guide differs from the base (Story 5.4); Stories 6.2 and
> 6.5 then rebase them on the final set. Every epic ends on a release point. The additive set is Epics 1 to 4: they add scripts, tests, a contract and new skills with new names, so the 0.1.0 commands, agents, skills and the JSON profile keep working and the end of each of these epics is a release point of one cumulative 0.1.x line (ADR-42): the Wave Plan runs the Epic 4 skill
> stories (4.1 in W5, 4.3 in W6, 4.4 and 4.5 in W7) before Epics 2 and 3 end (W6 and W11), so `check --epic <n>` for n from 1 to 4 requires the components of the epics up to n, tolerates every component of an additive epic (1 to 4) that is already on disk, exits 1 only for a component of Epics 5 to 7, and applies the corpus ceiling of the highest additive epic present on disk
> (326,104 until the first Epic 4 skill exists, 460,000 from then on), so it passes at the last wave of each of Epics 1 to 4 (W5, W6, W11, W12) in wave order and in story-id order alike; a 0.1.x release point is a verification checkpoint with no tag and no version bump (`.claude-plugin/plugin.json` stays `0.1.0`, so the `MANIFEST_SHA256` that the 0.1.0 reader verifies stays
> valid and the tag gate of `ci.yml` is never triggered; a tag with its own version bump and manifest hash would be a maintainer release step outside Ralph's stories, A10, and the version changes in Story 7.3 only); Epics 1 to 4 change no existing skill, command, agent, guide, document or `devops.py`; the retained files they do change are named and each is an allowed FR-35
> change class: the redaction trio, its importers and two loader tests (Story 1.4), one constant of `scripts/agent_cli.py` (Story 1.15), the two plugin-snapshot constants of `tests/prompt_judge.py` (Story 1.14, ADR-40), the checkout step of the CI workflow `devops-quality.yml` (Story 1.14, ADR-41) and the retained suites (Stories 1.14, 1.17 and 4.2). The new routes of Epics 1
> and 2 live in the new entry script `devops_k8s.py` that no 0.1.0 command calls and the v2 profile schema in the new `docs/profile-schema-v2.md`, so the 0.1.0 setup flow (`devops.py discover`, the JSON profile, `docs/profile-schema.md`) and its four-file hash-verified reader keep working at each release point (A15), and each of their ends satisfies the check; Epic 4 contains
> only new skills under new names. The cutover epic is Epic 5: its Stories 5.1 to 5.4 rewrite in place skills that the 0.1.0 commands and agents load (for example `bmad-autonomous-planning`, `python-pulumi` and the guides) and Stories 5.5 to 5.18 swap the agents and commands; stories inside it mix old and new prompts and are not released alone, and the Wave Plan schedules all
> of them after every additive story (the end of Epic 4). At the end of Epic 5 the new flow is complete and the three retired agents and three retired skills remain on disk unused, so the end of Epic 5 is a release point. Epic 6 removes the code only the old flow used and adds the verification assets. Epic 7 deletes the retired components and releases 0.2.0 (ADR-25).
>
> Integration of the delta bundle (A2 amended, IR-82): the additive set is Epics 1 to 4 and 8, and `component_state.py check --epic n` ranks the epochs 1, 2, 3, 4, 8, 5, 6, 7 (Story 8.2); the Epic 8 skills are tolerated at `--epic` 1 to 4 once they are on disk. The release points `RELEASE_POINT=1 RELEASE_EPIC=<n>` also apply to n = 8 after Story 8.53: `test_release_points.py`
> accepts `RELEASE_EPIC=8`, and the 0.1.x line includes Epic 8 with no tag and no version bump. The totals pinned in this assumption (31 artifacts, 36 scenarios, `MAX_CONTEXT = 330_000`, `MAX_SNAPSHOT_BYTES = 2_000_000`, 500 files and the corpus and tree measures) describe the retained 0.1.0 code and the original 0.2.0 baseline; the current values are those of A14 and A16 as
> superseded below.
>
> Assumption A3 (acceptance-criteria form): each criterion is one list item `- **Given** ..., **When** ..., **Then** ... (ids)`; long items wrap onto indented continuation lines of at most 400 characters. The form is the one the product owner specified. The sibling bundle wrote the keywords unbolded; bmalph's story parser reads the `### Story` headings, the three description
> lines, the acceptance-criteria line and the dependency line, and treats criteria as free text, so the
> bold keywords do not change parsing. Every id in parentheses is an FR or NFR of the PRD; the `**Traces:**` line of each story is the union of its criteria's ids.
>
> Assumption A4 (sizing): a story targets one agent session and one to eight files. Script stories own a script, its test module and its fixtures, so "tests for every new script" is part of every script story (each carries the criterion that line and branch coverage of its module is 100%); skill stories own one or two `SKILL.md` files.
>
> Assumption A5 (plugin-quality and prompt-contract checks): the repository already runs `tools/plugin-quality/lint/lint_all.py`, `claude plugin validate --strict` and the Python gates of `devops-quality.yml`. Every story runs them (V1 to V8); Stories 6.2 (prompt-contract tests), 6.7 (lint and plugin validation conformance) and 6.8 (Python quality conformance) own the tests and
> the conformance work for the whole surface.
>
> Assumption A6 (single-writer files): files edited by more than one story are edited in a dependency chain, never in parallel: `scripts/miniyaml.py` and `tests/test_miniyaml.py` (1.1, 1.2, 1.3), `scripts/contract_check.py` and `tests/test_contract_check.py` (2.1, 2.2, 2.3, 2.4), `tests/fixtures/charts/` (2.2, 2.3, 3.2), `scripts/devops.py` (6.3 only; Epics 1 to 4 do not edit
> it, A15), `scripts/devops_k8s.py` (1.13, 2.6), `scripts/validate_profile.py` and `tests/test_validate_profile.py` (1.5, 1.16), `tests/fixtures/profiles/` (1.5, then only its subfolders `bootstrap/` and `rollout/` by 1.16), `scripts/flag_files.py` and `tests/test_flag_files.py` (2.8, 2.11), `scripts/fr_nfr_gate.py` and `tests/test_fr_nfr_gate.py` (5.5, 5.6),
> `tests/component_state.py` and `tests/test_component_state.py` (1.14, 1.15, 1.17), `scripts/qa_gates.py` (3.1, 3.4, 3.6) and `tests/test_qa_gates.py` (3.1, 3.2, 3.3, 3.4, 3.6), `tests/test_prompt_contracts.py` (1.14, 1.17, 4.2, 6.2, 6.7), `tests/prompt_judge.py` and `tests/test_prompt_judge.py` (1.4, 1.14, 6.5), `tests/test_scenarios.py` (1.4, 6.1, 6.6),
> `tests/scenarios.json` (6.1, 6.6), `tests/test_source_reader.py` (5.4 only; 6.5 does not touch it), `tests/component_manifest.json` (1.14 only: written once with the whole target roster, so a story that adds or retires a component edits no shared file), `repo/.github/workflows/devops-quality.yml` (1.14, 7.3), `commands/do-sdlc-finish-pr.md` (5.15, 5.16, 5.17),
> `skills/SKILL-DECISION-GUIDE.md` and `skills/AI-AGENT-GUIDE.md` (5.4, 7.1), `README.md` (7.2 only), `repo/README.md` (7.3 only), `docs/profile-schema-v2.md` (1.5, 5.9), `docs/profile-schema.md` (5.9, 7.2), `docs/sdlc-loop.md` (5.18, 7.2), `docs/automation-inventory.md` and `scripts/automation_coverage.py` (6.4 only; 7.1 depends on 6.4 because it claims all of `docs/`),
> `docs/testing/test-plan.md` (7.2, 7.5), the re-scope documents (5.10, 7.4). Fixtures that exercise a size boundary, a symlink or a shallow clone (the ceiling trees of Story 1.15, the prompt-contract trees of Story 1.17, the git fixtures of Stories 1.14 and 4.2, the symlink cases of the allowlist and reader tests) are generated in temporary directories at test time and never
> committed (A16), so no story owns them as files. Stories of one wave touch disjoint files.
>
> Integration of the delta bundle (A6 amended, IR-82): the delta adds these chains. `tests/component_state.py` and `tests/component_manifest.json` (1.14, 1.17, 8.2); `scripts/validate_profile.py` and `docs/profile-schema-v2.md` (1.16, 8.3, 8.4); `scripts/qa_gates.py` (3.x, 8.15, 8.20); `scripts/allowlist.py` (2.5, 8.10, 8.34); `tests/test_devops_tool.py` (2.6, 8.34);
> `tests/test_component_state.py` (1.14, 8.2, 8.52, 8.53); `contract_check.py`, `pin_versions.py`, `scale_select.py`, `discovery.py`, `result_record.py`, `devops_k8s.py`, `agent_cli.py` and `prompt_judge.py` (each Epic 8 story after the last 0.2.0 story that writes the file before Epic 5); `tests/scenarios.json` (6.1, 6.6, 8.54).
>
> Assumption A7 (commit convention): Ralph commits use `<type>(#<N>): story N.M <title>` as the Constraints section of the architecture requires; the earlier plugins of this repository used `type(scope): subject (#PR)`, and the PR title keeps the repository form at merge. This is the user's stated convention for plugin work and is not changed here.
>
> Assumption A8 (tracker comments): Story 7.4 writes to two GitHub issues; it runs after the documents exist and is the only story that writes outside the repository. If the owner of #26 has not acknowledged the comment it posts nothing for #26 and records the note (FR-14).
>
> Assumption A9 (delivery scale of this rewrite): Enterprise, computed by the rule of the architecture (see `run-summary.md`); this bundle therefore contains the architecture and readiness documents and the `rollout-safety-reviewer` pass is part of the review of Stories 5.7 and 5.13.
>
> Assumption A10 (release base ref): the repository has no tags. Story 1.4 creates the local tag `devops-sdlc-v0.1.0` on commit `41858fd` (the head that carries plugin version 0.1.0) before it moves any file; the tag is pushed by the coordinating command or a maintainer, never by Ralph. `tests/test_release_points.py` and the FR-35 diff use `RELEASE_BASE` (default
> `devops-sdlc-v0.1.0`); when the tag does not exist the test falls back to the commit `41858fd` and, when neither resolves (a shallow clone), it fails closed with a message naming the missing ref and never skips. The repository's CI would hit exactly that case: `.github/workflows/devops-quality.yml` uses `actions/checkout` without `fetch-depth`, which makes a depth-1 clone of
> the pull-request merge commit in which neither the local-only tag nor commit `41858fd` resolves, so every suite that reads the base ref (`component_state.py` and the suites that use it) would fail in the DevOps runtime job on every pull request until release. Story 1.14 therefore sets `fetch-depth: 0` on the checkout step of the `runtime` job, with a test of the workflow text
> and a shallow-clone fixture test of the fail-closed message, and Story 7.3 keeps it (ADR-41).
>
> Assumption A14 (prompt-corpus budget, ADR-38): `scripts/agent_cli.py` `read_plugin_components` raises `Plugin context exceeds the evaluation limit` once `commands/`, `agents/` and `skills/` together exceed `MAX_CONTEXT`, and `fr_nfr_gate.py` and `behavior_judge.py` hand the plugin root to it. The 0.1.0 corpus is 326,104 bytes over 31 components (3,896 bytes of headroom); the
> end of Epic 5 holds 47 components (the final 40 plus the seven retiring ones until Story 7.1). Story 1.15 raises the cap to 600,000 (derived in the story: the corpus peak plus an 8,000-byte allowance for the composed request, which in 0.1.0 leaves only 3 bytes for the largest scenario prompt), adds a corpus measurement and a ceiling per release point to
> `component_state.py check` (epics 1 to 3: 326,104; epic 4: 460,000; epics 5 and 6: 592,000; epic 7: 530,000) and keeps the module change to one constant plus the three literals that pin the old cap in retained tests, both allowed FR-35 change classes; per-session component selection is the recorded fallback and needs its own ADR and story.
>
> Assumption A15 (0.1.0 surface until the cutover, ADR-39 and ADR-36): the 0.1.0 commands run a four-file hash-verified reader (`plugin.json`, `devops.py`, `agent_cli.py`, `automation_coverage.py`) until Story 5.4 extends it to every module, so until then `devops.py` is neither edited nor made to import a new module, the new routes (`generate-profile`, `tool`, `exec`,
> `preflight`) live in `scripts/devops_k8s.py`, which no 0.1.0 command calls, `docs/profile-schema.md` keeps describing the 0.1.0 JSON profile and the v2 schema is written to `docs/profile-schema-v2.md`; Story 5.9 swaps the document and the setup command together. One retained file that the 0.1.0 commands run does change before the cutover: the constant of
> `scripts/agent_cli.py` (Story 1.15), which is one of the four files that the 0.1.0 reader hash-verifies, so a host that installs a 0.1.x checkpoint tree records a new `AGENT_CLI_SHA256` for that file from Story 1.15 on, and the commit message of Story 1.15 says so (ADR-39); the checkpoints change neither the version nor the manifest of `.claude-plugin/plugin.json` (A2,
> ADR-42), so its `MANIFEST_SHA256` stays valid. The assumption numbers continue after the PRD's A11 to A13.
>
> Assumption A16 (plugin-snapshot budget, ADR-40): `tests/prompt_judge.py` `plugin_snapshot()` walks every file of the plugin root (caches excepted), raises `Plugin inputs exceed assessment bounds.` once `MAX_FILES` (500) files or `MAX_SNAPSHOT_BYTES` (2,000,000) bytes are passed and `Plugin inputs must not contain symlinks.` on a symlink; the retained
> `test_default_inventory_is_exactly_31_in_repository` and the live judge of Story 7.5 snapshot the real plugin, and the 0.1.0 plugin measures 950,094 bytes in 72 files. The planned final tree is estimated at 3,426,620 bytes in 448 files (950,094 + 23 new scripts at about 33,000 bytes + 33 new test modules at about 30,000 + 24 committed fixture trees at about 12,500 bytes and
> 12 files + ten skills at 12,500 + six agents at 8,500 + 25 percent growth of the 326,104-byte corpus + 170,000 for documents and contract files); with 30 percent headroom that is 4,454,606 bytes and 582 files, rounded up to `MAX_SNAPSHOT_BYTES = 4_500_000` and `MAX_FILES = 600`. Story 1.14 raises exactly those two constants (an allowed FR-35 change class), Story 1.15 adds a
> per-release-point bytes, files and no-symlink check to `component_state.py check` and Story 7.5 re-checks it; size-boundary, symlink and shallow-clone fixtures are generated in temporary directories at test time and never committed. The fallback if the measured tree exceeds the budget is a recorded ADR to make `plugin_snapshot` skip `tests/fixtures` (a behaviour change with its own tests).
>
> Integration of the delta bundle (A14 and A16 superseded, IR-82; ADR-46 of the delta, PRD AM-59 and AM-67): the figures above are the original 0.2.0 baseline. `MAX_CONTEXT = 890_000` bounds the whole-corpus read of the judge snapshot; the additive ceiling is 746,000, the peak ceiling of Epics 5 and 6 is 878,000 and the final ceiling of Epic 7 is 816,000; the per-session ceiling
> is 540,000 bytes (60 percent of 300,000 tokens at 3.0 bytes per token, the `budget` subcommand). `MAX_SNAPSHOT_BYTES = 6_500_000` and `MAX_FILES = 810`, and `expected_artifacts()` is 51 at the end (Stories 8.1 and 8.2). Stories 1.14 and 1.15 keep their text and carry a note that their values are superseded by Stories 8.1 and 8.2.
>
> Assumptions A17 to A24 of the delta `epics.md` apply to this plan by reference and are not repeated: A17 Epic 8 is additive; A18 the epoch order 1, 2, 3, 4, 8, 5, 6, 7; A19 single writer and files that do not exist yet; A20 size of a story; A21 adapting outside content; A22 offline unit tests; A23 open items of the PRD answered; A24 no hook file in the plugin tree (since 2026-12-24 except the safety rules hook, ADR-60 amendment).

## Verification Kit

Every story ends with V1 to V8 from the repository root (exactly the Constraints rule of the architecture), plus its own command:

| Id  | Command                                                                                                                                                                                                                               |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| V1  | `uvx --with pyyaml==6.0.3 coverage@7.6.7 run --rcfile=/dev/null --branch --source=plugins/devops-sdlc/scripts -m unittest discover -s plugins/devops-sdlc/tests` then `uvx coverage@7.6.7 report --rcfile=/dev/null --fail-under=100` |
| V2  | `uvx ruff@0.15.6 check plugins/devops-sdlc` and `uvx ruff@0.15.6 format --check plugins/devops-sdlc`                                                                                                                                  |
| V3  | `uvx ty@0.0.21 check plugins/devops-sdlc/scripts`                                                                                                                                                                                     |
| V4  | `uvx --python 3.12 'bandit[toml]@1.8.6' -c pyproject.toml -r plugins/devops-sdlc/scripts`                                                                                                                                                           |
| V5  | `uvx xenon@0.9.3 --max-absolute B --max-modules B --max-average A plugins/devops-sdlc/scripts`                                                                                                                                        |
| V6  | `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py` (0 findings)                                                                                                                                  |
| V7  | `npx --yes markdownlint-cli2 'plugins/devops-sdlc/**/*.md'`                                                                                                                                                                           |
| V8  | `claude plugin validate plugins/devops-sdlc --strict`                                                                                                                                                                                 |

**Plan correction (wave W26 review, V4):** the V4 row pins `--python 3.12`, and `.github/workflows/devops-quality.yml` does the same (protected-config, needs the `approved-config-change` label). Under the default Python 3.14 bandit 1.8.6 cannot parse any file, yet exits 0 and scans nothing, which is a silent hole in the security gate.

**Note (2026-12-23):** the direct bandit command of V4 was replaced by `python3 tools/ci/bandit_scan.py plugins/devops-sdlc/scripts plugins/devops-sdlc/tests/ledger_reference plugins/devops-sdlc/tests/fixtures_runner.py`, which holds the pins and fails on an incomplete scan. The V7 command runs with the pin: `npx --yes markdownlint-cli2@0.24.0`.

The stories of Epic 8 (delta bundle) add V9, `component_state.py check --epic 4`, to this kit.

## Epic List

- **1 Contract foundations (additive scripts)**: User outcome: shared building blocks: YAML, redaction, profile, records, scale, pinning, discovery, and the transition-tolerant retained suites; Stories: 1.1 to 1.17; FRs and NFRs: FR-4, FR-5, FR-6, FR-8, FR-9, FR-10, FR-15, FR-16, FR-19, FR-21, FR-22, FR-26, FR-27, FR-28, FR-30, FR-31, FR-33, FR-35, FR-37, FR-39, NFR-2, NFR-4,
  NFR-5, NFR-6, NFR-7, NFR-9, NFR-10, NFR-11, NFR-13, NFR-14, NFR-17, NFR-18, NFR-20; Release point: yes, 0.1.x (additive)
- **2 Platform contract and safety guards (additive)**: User outcome: a versioned platform contract and a write-path guard with guarded clients; Stories: 2.1 to 2.11; FRs and NFRs: FR-11, FR-21, FR-24, FR-25, FR-26, FR-27, FR-28, FR-29, FR-30, FR-31, FR-32, FR-34, FR-35, FR-40, NFR-2, NFR-4, NFR-5, NFR-8, NFR-11, NFR-13, NFR-15, NFR-18, NFR-21; Release point: yes, 0.1.x (additive)
- **3 Kubernetes QA gates (additive)**: User outcome: ordered static and runtime QA gates with fixtures and a CI job; Stories: 3.1 to 3.7; FRs and NFRs: FR-2, FR-19, FR-20, FR-21, FR-28, FR-30, FR-31, FR-32, FR-39, NFR-1, NFR-2, NFR-7, NFR-8, NFR-11, NFR-15, NFR-18, NFR-19, NFR-20, NFR-21; Release point: yes, 0.1.x (additive)
- **4 New skills (additive)**: User outcome: the ten new skills: contract, chart conventions, static gates, QA protocol, progressive delivery, feature flags, zero-downtime database, GitOps promotion, supply chain, local stack; Stories: 4.1 to 4.5; FRs and NFRs: FR-19, FR-20, FR-21, FR-24, FR-25, FR-26, FR-27, FR-28, FR-29, FR-30, FR-33, FR-35, FR-40, NFR-16; Release point: yes,
  0.1.x (additive: new skill names only)
- **5 Skill cutover, agents and stage commands (flow cutover)**: User outcome: the ten retained or adapted skills and two guides, ten agents and eight commands on the Kubernetes flow, ending with the team lead; Stories: 5.1 to 5.18; FRs and NFRs: FR-1, FR-2, FR-3, FR-4, FR-5, FR-6, FR-7, FR-8, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-17, FR-18, FR-19, FR-20,
  FR-21, FR-22, FR-23, FR-26, FR-27, FR-28, FR-29, FR-30, FR-31, FR-32, FR-33, FR-34, FR-35, FR-40, NFR-2, NFR-5, NFR-6, NFR-7, NFR-8, NFR-9, NFR-14, NFR-16, NFR-17, NFR-18, NFR-20, NFR-21; Release point: yes, at the end of the epic only (the whole epic is the cutover release unit)
- **6 Verification and reuse assets**: User outcome: scenario catalog, prompt-contract tests, retained suites, conformance; Stories: 6.1 to 6.8; FRs and NFRs: FR-1, FR-3, FR-4, FR-5, FR-11, FR-12, FR-16, FR-17, FR-18, FR-21, FR-22, FR-23, FR-26, FR-27, FR-31, FR-33, FR-34, FR-35, FR-36, FR-39, FR-40, NFR-1, NFR-2, NFR-3, NFR-4, NFR-5, NFR-6, NFR-7, NFR-8, NFR-9, NFR-10, NFR-12,
  NFR-13, NFR-16, NFR-18, NFR-20, NFR-21; Release point: yes
- **7 Cutover, packaging and release**: User outcome: retirement, docs, manifest, tracker re-scope and the release gate; Stories: 7.1 to 7.5; FRs and NFRs: FR-5, FR-6, FR-12, FR-13, FR-14, FR-18, FR-22, FR-26, FR-33, FR-36, FR-38, NFR-1, NFR-2, NFR-3, NFR-8, NFR-9, NFR-12, NFR-14, NFR-16, NFR-17; Release point: yes, release 0.2.0
  - **8 Infrastructure component skills, best practices, companions and MCP** (delta bundle, Stories in its `epics.md`): User outcome: the 37 infrastructure components of the organisation plan are covered by eleven new skills and six extended skills, a component catalog with selection, ten new scripts with 14 test modules, proofs for the host, the add-ons, the data tier, the
    observability pipeline and the drills, a best-practice catalog with its reviewer rules, one pinned companion, and three pinned MCP servers behind a guard; Stories: 8.1 to 8.54; FRs and NFRs: FR-41 to FR-84, NFR-22 to NFR-38; Dependencies: after the Epic 4 stories that it extends and before Story 5.4 and the Epic 5 cutover (Stories 5.1 to 5.5 depend on Story 8.53); Release
    point: yes, 0.1.x (additive, Stories 8.1 to 8.53), with the tail Story 8.54 in W39, inside the Epic 7 line (Story 7.5 depends on it)

## Wave Plan

A wave is the set of stories whose dependencies are all in earlier waves; the first-wave stories of the cutover epic (5.1, 5.2, 5.3, 5.5) depend on Stories 4.2 and 8.53, so Epic 5 starts only after the last additive wave (W23, the end of Epic 8; W12 is the end of Epic 4) by the dependency graph alone; stories of one wave touch disjoint files (A6) and may run in parallel. Stories 5.9
and 5.10 depend on Story 5.4,
which extends the hash-verified reader that their commands link to, so they run after it. Wave order is the valid build order; story-id order is valid only among the stories of Epics 1 to 7 that have no edge to an Epic 8 story, because the edges from Epic 5 and 7 stories to Epic 8 stories point to larger ids. Epics 1 to 4 form one cumulative 0.1.x line (A2, ADR-42): the last wave of
Epic 1 is W5, of Epic 2 W6, of Epic 3 W11 and of Epic 4 W12, Epic 4 skill stories already run in W5 to W7, and `check --epic <n>` tolerates additive components of later
additive epics, so the check holds at each of those waves (audited in the column of the releasability audit of `implementation-readiness.md`).

Story 8.54 is placed in W39 next to Story 7.2, after Story 7.1 (W38) and Story 6.6, so every dependency lies in an earlier wave and the wave rule holds with no exception. Factual note: the code of Story 8.54 landed in the W38 commit, after Story 7.1 in the same commit.

| Wave | Stories                                                          |
| ---- | ---------------------------------------------------------------- |
| W1   | 1.1, 1.4, 1.7, 2.10                                              |
| W2   | 1.2, 1.8, 1.14                                                   |
| W3   | 1.3, 1.5, 1.10, 1.15, 2.1                                        |
| W4   | 1.6, 1.9, 1.11, 1.12, 1.16, 1.17, 2.2, 2.5, 2.7, 2.8             |
| W5   | 1.13, 2.3, 2.9, 2.11, 3.5, 4.1                                   |
| W6   | 2.4, 2.6, 4.3                                                    |
| W7   | 3.1, 4.4, 4.5                                                    |
| W8   | 3.2                                                              |
| W9   | 3.3                                                              |
| W10  | 3.4, 3.7                                                         |
| W11  | 3.6                                                              |
| W12  | 4.2                                                              |
| W13  | 8.1, 8.3, 8.10                                                   |
| W14  | 8.2, 8.4, 8.11, 8.12, 8.13                                       |
| W15  | 8.5, 8.28, 8.30                                                  |
| W16  | 8.6, 8.29, 8.31                                                  |
| W17  | 8.7, 8.8, 8.9, 8.23, 8.24, 8.32                                  |
| W18  | 8.14, 8.16, 8.21, 8.22, 8.25, 8.33, 8.35, 8.45, 8.46, 8.47, 8.48 |
| W19  | 8.15, 8.17, 8.18, 8.19, 8.26, 8.34                               |
| W20  | 8.20, 8.27, 8.36, 8.41, 8.42, 8.43, 8.44                         |
| W21  | 8.37, 8.39, 8.40, 8.49, 8.52                                     |
| W22  | 8.38, 8.50, 8.51                                                 |
| W23  | 8.53                                                             |
| W24  | 5.1, 5.2, 5.3, 5.5                                               |
| W25  | 5.4, 5.6                                                         |
| W26  | 5.7, 5.8, 5.9                                                    |
| W27  | 5.10                                                             |
| W28  | 5.11                                                             |
| W29  | 5.12                                                             |
| W30  | 5.13                                                             |
| W31  | 5.14                                                             |
| W32  | 5.15                                                             |
| W33  | 5.16                                                             |
| W34  | 5.17                                                             |
| W35  | 5.18                                                             |
| W36  | 6.1, 6.2, 6.3                                                    |
| W37  | 6.4, 6.5, 6.6, 6.7, 6.8                                          |
| W38  | 7.1                                                              |
| W39  | 7.2, 8.54                                                        |
| W40  | 7.3, 7.4                                                         |
| W41  | 7.5                                                              |

Merged numbering (IR-82): W1 to W12 are unchanged; the 11 waves of Epic 8 (E1 to E11 of the delta `epics.md`) are W13 to W23; the original waves W13 to W30 are renumbered W24 to W41; Story 8.54 is placed in W39, inside the Epic 7 line after the Epic 6 release point of W37. The merged plan has 41 waves. The table above is the single wave list, so the 0.2.0 wave names that older
documents of this bundle use for the cutover and later (W13 to W30) read as W24 to W41.

## FR Coverage Map

FR-1 to FR-40 and NFR-1 to NFR-21 are covered below. FR-41 to FR-84 and NFR-22 to NFR-38 are covered by the Stories of Epic 8 in the delta `epics.md` (its coverage map and Validation); the integration notes of this file add no requirement.

| Requirement | Covering stories                                                                                                                                                                                       |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| FR-1        | 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 5.15, 5.18, 6.2, 6.7                                                                                                                                                |
| FR-2        | 3.6, 5.14, 5.18                                                                                                                                                                                        |
| FR-3        | 5.12, 5.15, 6.2                                                                                                                                                                                        |
| FR-4        | 1.8, 1.10, 5.18, 6.6                                                                                                                                                                                   |
| FR-5        | 1.9, 5.16, 5.17, 5.18, 6.6, 7.2                                                                                                                                                                        |
| FR-6        | 1.11, 5.3, 5.11, 5.12, 7.2                                                                                                                                                                             |
| FR-7        | 5.10, 5.18                                                                                                                                                                                             |
| FR-8        | 1.3, 1.13, 5.9                                                                                                                                                                                         |
| FR-9        | 1.1, 1.2, 1.3, 1.5, 1.6, 1.11, 5.9                                                                                                                                                                     |
| FR-10       | 1.7, 1.16, 5.9                                                                                                                                                                                         |
| FR-11       | 2.5, 2.6, 5.9, 5.17, 6.1, 6.3                                                                                                                                                                          |
| FR-12       | 5.1, 6.3, 7.1                                                                                                                                                                                          |
| FR-13       | 5.10, 7.4                                                                                                                                                                                              |
| FR-14       | 5.10, 7.4                                                                                                                                                                                              |
| FR-15       | 1.5, 1.11, 5.3, 5.8, 5.11                                                                                                                                                                              |
| FR-16       | 1.5, 5.8, 5.12, 6.1                                                                                                                                                                                    |
| FR-17       | 5.4, 5.7, 5.13, 6.2                                                                                                                                                                                    |
| FR-18       | 5.5, 5.6, 5.13, 5.15, 5.16, 6.1, 7.2, 7.5                                                                                                                                                              |
| FR-19       | 1.2, 3.1, 3.2, 3.3, 3.6, 3.7, 4.2, 5.14                                                                                                                                                                |
| FR-20       | 3.4, 3.5, 3.6, 3.7, 4.2, 4.5, 5.14                                                                                                                                                                     |
| FR-21       | 1.16, 2.3, 2.5, 3.1, 4.4, 5.6, 5.15, 5.16, 5.17, 6.1                                                                                                                                                   |
| FR-22       | 1.14, 1.17, 5.5, 5.7, 5.8, 5.18, 6.2, 6.7, 7.1, 7.5                                                                                                                                                    |
| FR-23       | 5.1, 5.5, 5.7, 5.8, 6.2                                                                                                                                                                                |
| FR-24       | 2.1, 2.2, 4.1                                                                                                                                                                                          |
| FR-25       | 2.1, 2.4, 4.5                                                                                                                                                                                          |
| FR-26       | 1.16, 2.3, 2.4, 2.5, 2.6, 2.7, 4.4, 5.2, 5.9, 5.16, 5.17, 6.1, 7.1                                                                                                                                     |
| FR-27       | 1.1, 1.16, 2.1, 2.8, 2.11, 4.3, 5.7, 5.11, 6.1, 6.2                                                                                                                                                    |
| FR-28       | 1.2, 2.1, 2.2, 2.3, 3.2, 3.5, 4.1, 4.3, 4.4, 5.7                                                                                                                                                       |
| FR-29       | 2.10, 4.4, 5.7, 5.11                                                                                                                                                                                   |
| FR-30       | 1.16, 2.3, 3.2, 3.3, 4.5, 5.7                                                                                                                                                                          |
| FR-31       | 1.16, 2.9, 3.3, 5.1, 5.7, 6.1                                                                                                                                                                          |
| FR-32       | 2.1, 3.3, 5.2                                                                                                                                                                                          |
| FR-33       | 1.14, 1.15, 1.17, 4.1, 4.2, 4.3, 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 6.2, 6.7, 7.1, 7.5                                                                                                                      |
| FR-34       | 2.8, 2.11, 5.2, 5.3, 6.2                                                                                                                                                                               |
| FR-35       | 1.4, 1.5, 1.13, 1.14, 1.15, 1.17, 2.6, 4.1, 5.3, 5.4, 5.5, 5.7, 5.8, 5.9, 6.2, 6.3, 6.4, 6.5                                                                                                           |
| FR-36       | 6.1, 6.3, 7.2                                                                                                                                                                                          |
| FR-37       | 1.12                                                                                                                                                                                                   |
| FR-38       | 7.2, 7.3                                                                                                                                                                                               |
| FR-39       | 1.9, 1.16, 3.6, 6.1                                                                                                                                                                                    |
| FR-40       | 2.8, 2.11, 3.4, 4.3, 5.7, 5.8, 6.1                                                                                                                                                                     |
| NFR-1       | 3.7, 6.7, 7.3, 7.5                                                                                                                                                                                     |
| NFR-2       | 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13, 1.14, 1.15, 1.16, 1.17, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 3.1, 3.4, 3.5, 3.6, 5.5, 5.6, 6.3, 6.8, 7.3, 7.5 |
| NFR-3       | 6.1, 6.5, 7.5                                                                                                                                                                                          |
| NFR-4       | 1.4, 1.8, 1.9, 2.7, 2.8, 6.1, 6.5                                                                                                                                                                      |
| NFR-5       | 1.5, 1.6, 1.13, 2.6, 5.4, 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 5.15, 5.18, 6.2, 6.8                                                                                                                      |
| NFR-6       | 1.10, 5.18, 6.6                                                                                                                                                                                        |
| NFR-7       | 1.16, 3.4, 5.17, 5.18, 6.2                                                                                                                                                                             |
| NFR-8       | 2.3, 2.4, 2.5, 2.6, 2.7, 3.5, 5.1, 5.17, 6.1, 7.5                                                                                                                                                      |
| NFR-9       | 1.5, 5.5, 5.6, 5.7, 5.8, 5.11, 5.12, 6.1, 6.2, 7.3                                                                                                                                                     |
| NFR-10      | 1.5, 1.12, 6.2                                                                                                                                                                                         |
| NFR-11      | 1.16, 2.3, 3.2                                                                                                                                                                                         |
| NFR-12      | 6.4, 7.2, 7.5                                                                                                                                                                                          |
| NFR-13      | 1.1, 1.8, 1.12, 2.7, 2.8, 6.8                                                                                                                                                                          |
| NFR-14      | 1.9, 5.18, 7.5                                                                                                                                                                                         |
| NFR-15      | 2.3, 3.2, 3.7                                                                                                                                                                                          |
| NFR-16      | 4.1, 5.4, 5.9, 6.2, 7.2                                                                                                                                                                                |
| NFR-17      | 1.6, 5.9, 7.1                                                                                                                                                                                          |
| NFR-18      | 1.1, 1.2, 1.3, 1.4, 1.8, 1.9, 1.10, 1.13, 1.14, 1.15, 1.16, 1.17, 2.2, 2.5, 2.6, 3.1, 3.2, 3.4, 3.5, 3.6, 5.4, 5.5, 5.6, 5.9, 5.17, 6.1                                                                |
| NFR-19      | 3.4, 3.7                                                                                                                                                                                               |
| NFR-20      | 1.3, 1.6, 1.7, 1.8, 1.9, 1.10, 1.12, 1.13, 3.6, 5.9, 6.6                                                                                                                                               |
| NFR-21      | 2.9, 3.3, 5.1, 6.1                                                                                                                                                                                     |

Coverage: 40 of 40 FRs and 21 of 21 NFRs are covered by at least one story; every story traces to at least one requirement.

## Epic 1: Contract foundations (additive scripts)

The shared building blocks every later epic uses: a YAML subset reader and writer, the relocated redaction modules, the YAML profile with its validator and lossless migration, the governance block, the GitHub comment adapter with the result record and the state comment, scale selection, version pinning and setup discovery. Everything here is additive: the 0.1.0 commands,
agents, skills and the JSON profile keep working, so the plugin is releasable after this epic (as 0.1.x, no behavior change for users). Stories 1.15 to 1.17 (round-fix 2) are appended: the plugin-context budget of the retained agent CLI, the profile rules split out of Story 1.5, and the path-specific prompt-contract assertions; none of them is a dependency of an earlier story.

### Story 1.1: YAML subset reader: block structure, scalars, comments, documents

As a plugin maintainer,
I want a stdlib reader for the block-style YAML the profile and the contract use,
So that no later story needs a YAML dependency.

**Acceptance Criteria:**

- **Given** a block document with nested mappings, sequences of mappings, plain, single-quoted and double-quoted scalars and comments, **When** `miniyaml.loads` parses it, **Then** it returns the structure the equivalent JSON would give, with `true`, `false`, `null`, integers and finite decimals such as `0.001` and `0.3` (no exponent, `.inf` or `.nan`) typed as numbers and
  every other scalar a string, and numeric rollout thresholds such as `0.001` and `0.3` compare numerically in the ladder checker (FR-9, FR-27, NFR-13)
- **Given** a stream with documents separated by `---`, **When** `miniyaml.loads_all` parses it, **Then** it returns one object per non-empty document in order (FR-9)
- **Given** input with tab indentation, a duplicate mapping key or inconsistent indentation, **When** it is parsed, **Then** `YamlError` is raised with the line number and the message names the construct, and no partial result is returned (NFR-18)
- **Given** `tests/test_miniyaml.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/miniyaml.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/miniyaml.py`, `tests/test_miniyaml.py`, `tests/fixtures/yaml/`

**Traces:** FR-9, FR-27, NFR-2, NFR-13, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -c 'import sys; sys.path.insert(0, "plugins/devops-sdlc/scripts"); import miniyaml; assert miniyaml.loads("a:\n  - b: 1\n") == {"a": [{"b": 1}]}'`

**Depends on:** none

### Story 1.2: YAML subset reader: flow collections, block scalars, rejected constructs, manifest corpus

As a plugin maintainer,
I want the reader to accept rendered Kubernetes manifests and refuse what it cannot parse safely,
So that `contract_check.py` and the QA gates can read helm output without a dependency.

**Acceptance Criteria:**

- **Given** flow mappings and sequences such as `{a: 1, b: [x, y]}` and the literal `|` and folded `>` block scalars with `-` and `+` chomping, **When** they are parsed, **Then** the values equal the JSON equivalents, including embedded colons, quotes and trailing newlines (FR-9, FR-28)
- **Given** an anchor, an alias, a tag, a merge key `<<` or a document using directives, **When** it is parsed, **Then** `YamlError` names the construct and line, which callers report as `not run (unsupported input)` (NFR-18)
- **Given** a value that starts a block sequence on the same line as its mapping key, such as `a: - x`, **When** it is parsed, **Then** `YamlError` names the construct and line, because real YAML refuses it and the 1.1 reader reads it as the string `- x` (NFR-18)
- **Given** the corpus `tests/fixtures/yaml/rendered/` holding a Rollout, HPA, PDB, ServiceMonitor, NetworkPolicy, ClusterAnalysisTemplate, `ClusterImagePolicy` and a ConfigMap with a shell script, **When** each file is parsed, **Then** every document parses and a golden JSON next to it matches exactly (FR-28, FR-19)
- **Given** `tests/test_miniyaml.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/miniyaml.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/miniyaml.py`, `tests/test_miniyaml.py`, `tests/fixtures/yaml/rendered/`

**Traces:** FR-9, FR-19, FR-28, NFR-2, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_miniyaml.py`

**Depends on:** 1.1

### Story 1.3: YAML subset writer with deterministic output

As a plugin maintainer,
I want `miniyaml.dumps` to emit the profile subset byte-for-byte reproducibly,
So that a second setup run on an unchanged repository changes nothing.

**Acceptance Criteria:**

- **Given** a nested structure of mappings, sequences, strings, integers, booleans and null, **When** `dumps` runs twice, **Then** the two outputs are byte-identical, keys keep insertion order, indentation is two spaces and the file ends with one newline (NFR-20, FR-8)
- **Given** strings that look like other types or contain a colon followed by a space, a space followed by a hash sign, a leading `-`, `yes`, `no`, `null`, digits, decimals such as `0.3` or are empty, **When** they are dumped and loaded, **Then** they are quoted, and the numbers `0.001`, `0.3` and `7` dump unquoted and load back as numbers, so `loads(dumps(x)) == x` holds (FR-9)
- **Given** a value of an unsupported type (set, bytes, float NaN), **When** it is dumped, **Then** a `TypeError` names the path of the value (NFR-18)
- **Given** `tests/test_miniyaml.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/miniyaml.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/miniyaml.py`, `tests/test_miniyaml.py`

**Traces:** FR-8, FR-9, NFR-2, NFR-18, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_miniyaml.py`

**Depends on:** 1.2

### Story 1.4: Relocate the redaction modules into scripts with one `redact` entry point

As a plugin maintainer,
I want the redaction modules available to runtime scripts,
So that every body posted to GitHub passes the same tested redactor.

**Acceptance Criteria:**

- **Given** `tests/redaction.py`, `redaction_scan.py` and `redaction_shell.py`, **When** they are moved to `scripts/` with `git mv`, **Then** the existing functions keep their bodies (only import lines change) and `redaction.redact(text) -> str` is added as
  `secret_shapes.mask(redact_text(secret_shapes.mask_flow_data(secret_shapes.mask_named_values(text))))` (amendment AM-6, owned by Story 1.4; the pure alias of the first draft could not meet AC 2, so the plan owner is asked to acknowledge this amendment in the pull request description): `redact_text` keeps its 0.1.0 body and the new file
  `scripts/secret_shapes.py` removes the unnamed secret shapes that AC 2 lists (a new public name and a new file, allowed change classes under FR-35; no other body
  changes), the importers `tests/behavior_judge.py`, `tests/prompt_judge.py` and `tests/citation_safety.py` are updated to the new location in the same commit, and every `test_redaction*.py` passes from the new location, including the bounded-time subprocess test of `test_redaction.py`, whose child process runs with `scripts/` as its working directory (FR-35)
- **Given** text seeded with an AWS access key, a bearer token, a private key block, a password in a URL, kubeconfig credentials and sealed or raw secret data, **When** `redact` runs, **Then** none of the seeded values survives and the surrounding text is kept (NFR-4)
- **Given** the three modules, **When** the V1 gate runs, **Then** they are inside the coverage source and reach 100% line and branch coverage with tests added where branches were uncovered (NFR-2)
- **Given** the moved modules were never measured by ty, bandit, xenon (B, B, A) or the 100% branch bar, **When** V3, V4 and V5 run on them, **Then** each exits 0; where one fails, a behaviour-preserving refactor covered by the existing redaction tests is made in this story, and such a refactor is an allowed change class under FR-35 (NFR-2, FR-35)
- **Given** the repository has no tags, **When** Story 1.4 starts (before any `git mv`), **Then** it creates the local tag `devops-sdlc-v0.1.0` on commit `41858fd` (`git tag devops-sdlc-v0.1.0 41858fd`; it stops when the tag exists on another commit), Ralph never pushes the tag, and the FR-35 retained-module diff and `tests/test_release_points.py` use it as the base ref (A10, FR-35)
- **Given** `tests/test_scenarios.py` (line 45) and `tests/test_prompt_judge.py` (line 168), whose importlib loader tests assert `pathlib.Path(redaction.__file__).resolve() == pathlib.Path(path).parent / 'redaction.py'` for `tests/behavior_judge.py` and `tests/prompt_judge.py`, **When** the redaction trio has moved to `scripts/`, **Then** both assertions are changed in the same
  commit to expect `PLUGIN/scripts/redaction.py` (the loader tests still run from a foreign directory), every other assertion of both modules is unchanged, V1 is green from this story on, and the edit is an allowed FR-35 change class (relocation follow-through of retained tests) (FR-35, NFR-18)

**Files:** `scripts/redaction.py`, `scripts/redaction_scan.py`, `scripts/redaction_shell.py`, `scripts/secret_shapes.py`, `tests/test_secret_shapes.py`, `tests/test_redaction.py`, `tests/test_redaction_quoted_context.py`, `tests/test_redaction_shell_context.py`, `tests/behavior_judge.py`, `tests/prompt_judge.py`, `tests/citation_safety.py`, `tests/test_scenarios.py`, `tests/test_prompt_judge.py`

**Traces:** FR-35, NFR-2, NFR-4, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `test -z "$(ls plugins/devops-sdlc/tests/redaction*.py 2>/dev/null)"` and `git rev-parse devops-sdlc-v0.1.0^{commit}` (prints a hash starting `41858fd`)

**Depends on:** none

### Story 1.5: Profile v2 validator: core schema and model routing

As a plugin maintainer,
I want `validate_profile.py` to enforce the YAML profile schema,
So that every command stops early on an unsafe or loose profile (the rollout, bootstrap, hosting scope and wait rules follow in Story 1.16).

**Acceptance Criteria:**

- **Given** a valid profile fixture, **When** `validate_profile.py --profile F` runs, **Then** it prints `VALID` and exits 0, and `load_profile()` returns the parsed object (FR-9)
- **Given** at least twelve invalid fixtures, one per rule: unknown key, missing required key, a `quality.*` value looser than its gate, a `make.*` value holding a raw command, `latest` or a floating range in `versions`, a writable test or prod context, a context in two lists, `scale.*` thresholds looser than the defaults, an unknown engine, a duplicate target id, a `make.*`
  value with a path separator, a missing resolution date, **When** each is validated, **Then** the exit code is 1 and one `VIOLATION: <key>: <reason>` line names the rule (FR-9, NFR-10, NFR-5)
- **Given** a `make.*` value of `null`, **When** it is validated, **Then** it is accepted as capability absent and is never replaced by a raw command (NFR-5)
- **Given** `tests/test_validate_profile.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/validate_profile.py` is 100% and every test passes (NFR-2)
- **Given** `models.review` or `models.judge` set to a Sonnet model id, **When** validated, **Then** the exit code is 1 with a `VIOLATION: models.review` line, and an id matching `^claude-opus-` is accepted (NFR-9)
- **Given** `models.implement` or `models.plan` set to an Opus id or to any id not matching `^claude-sonnet-`, **When** validated, **Then** the exit code is 1 with a `VIOLATION: models.implement` or `VIOLATION: models.plan` line, and an id matching `^claude-sonnet-` is accepted (NFR-9, FR-15, FR-16)
- **Given** the 0.1.0 `commands/do-sdlc-setup.md`, which links `docs/profile-schema.md` to build the JSON profile until Story 5.9, **When** this story ends, **Then** `docs/profile-schema.md` is byte-identical to the base ref and the v2 schema is written to the new `docs/profile-schema-v2.md` (Story 5.9 moves it over the old document), so the unchanged 0.1.0 setup flow keeps its
  schema (FR-9, FR-35)

**Files:** `scripts/validate_profile.py`, `tests/test_validate_profile.py`, `tests/fixtures/profiles/`, `docs/profile-schema-v2.md`

**Traces:** FR-9, FR-15, FR-16, FR-35, NFR-2, NFR-5, NFR-9, NFR-10

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/validate_profile.py --profile plugins/devops-sdlc/tests/fixtures/profiles/valid.yml` and `git diff --quiet devops-sdlc-v0.1.0 -- plugins/devops-sdlc/docs/profile-schema.md`

**Depends on:** 1.2

### Story 1.6: Lossless migration of the 0.1.0 JSON profile

As a existing plugin user,
I want my JSON profile converted to the YAML profile without losing a value,
So that upgrading needs one setup run and no manual copy.

**Acceptance Criteria:**

- **Given** the 0.1.0 fixture profile with commands, environments, account ids, regions, backends and a credentialed preview command, **When** `migrate_profile.py --json F --out G` runs, **Then** `G` validates with exit 0 and every value is either present in `G` or listed in a `degrade_notes` line of the output (FR-9, NFR-17)
- **Given** a command `["make", "test-unit"]`, **When** it is migrated, **Then** it becomes the value of the existing `make.*` key of the stage it served (for example a unit-test command maps to `make.stack_test` only when the 0.1.0 stage was an end-to-end test, otherwise it is not mapped), and a command with no matching existing `make.*` key, or one that is not a bare make
  target, is written to `degrade_notes` and never copied, so the migrated file always passes `validate_profile.py` (NFR-5, NFR-17)
- **Given** a second migration of the same input, **When** it runs, **Then** the output file is byte-identical (NFR-20)
- **Given** `tests/test_migrate_profile.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/migrate_profile.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/migrate_profile.py`, `tests/test_migrate_profile.py`, `tests/fixtures/profiles/v1/`

**Traces:** FR-9, NFR-2, NFR-5, NFR-17, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_migrate_profile.py`

**Depends on:** 1.3, 1.5

### Story 1.7: Managed governance block

As a repository maintainer,
I want `inject_governance.py` to write and restore the managed block,
So that agents in every governed repository read the same seven rules.

**Acceptance Criteria:**

- **Given** `CLAUDE.md` and `AGENTS.md` without the markers, **When** `inject_governance.py --root R` runs, **Then** one block between `<!-- devops-sdlc:begin -->` and `<!-- devops-sdlc:end -->` is inserted in each file and states skill triage without silent skips, repository rules first, tighten-only quality bars, execution through make, the `type(#issue): subject` commit form
  with hooks never bypassed, protected configuration escalated to a maintainer, and the plugin command list (FR-10)
- **Given** a file already holding an edited block, **When** the script runs again, **Then** the block is replaced, not duplicated, text outside the markers is untouched and a third run is byte-identical (FR-10, NFR-20)
- **Given** `--check` on a file whose block differs, **When** it runs, **Then** it prints the file name and exits 1 without writing (FR-10)
- **Given** `tests/test_inject_governance.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/inject_governance.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/inject_governance.py`, `tests/test_inject_governance.py`, `tests/fixtures/governance/`

**Traces:** FR-10, NFR-2, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_inject_governance.py`

**Depends on:** none

### Story 1.8: GitHub marker-comment adapter

As a plugin maintainer,
I want `gh_comments.py` to find and upsert marker comments with a concurrency check,
So that the state comment, the result record, the re-scope comment and the gate marker share one tested adapter.

**Acceptance Criteria:**

- **Given** a fake `gh` executable on `PATH` and an issue with no marker comment, **When** `upsert` runs twice with the same marker and author, **Then** exactly one comment exists, created by the first call and edited by the second (FR-4, NFR-20)
- **Given** a comment edited by someone else between the read and the write, **When** `upsert` runs with `expected_updated_at`, **Then** it raises a conflict that CLIs map to exit 3 and nothing is overwritten (FR-4)
- **Given** a body containing a secret-shaped string, **When** it is posted, **Then** the posted body is the redacted text and posting without `--allow-network` is refused (NFR-4, NFR-13)
- **Given** a `gh` failure or malformed JSON, **When** any call runs, **Then** the error is raised, never swallowed, so callers record a degrade note (NFR-18)
- **Given** `tests/test_gh_comments.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/gh_comments.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/gh_comments.py`, `tests/test_gh_comments.py`, `tests/fixtures/bin/gh`

**Traces:** FR-4, NFR-2, NFR-4, NFR-13, NFR-18, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_gh_comments.py`

**Depends on:** 1.4

### Story 1.9: Result record: render, validate, post

As a sdlc-team-lead,
I want one schema-versioned SUCCESS or ESCALATED record on every run,
So that I read all workers in one format.

**Acceptance Criteria:**

- **Given** facts of a finished run, **When** `result_record.py render` runs, **Then** it prints a record with `schema_version: 1` and all required keys in a fixed order, `escalation` only when `status` is `ESCALATED` (FR-5, NFR-14)
- **Given** the fixtures in `tests/fixtures/results/` (valid SUCCESS, valid ESCALATED, and invalid: extra key outside the core and `extensions`, status `PASSED`, ESCALATED without `escalation`, SUCCESS with a `failed` gate, SUCCESS with a `not run` required gate, SUCCESS whose `fr-nfr-gate` is not `passed`, unknown `extensions.devops-sdlc.scale`, secret-shaped string),
  **When** `validate <record>` runs on each (a record with RS `not applicable` runs with `--profile tests/fixtures/profiles/valid.yml --changes tests/fixtures/results/changes-no-service.json` or `changes-service.json`), **Then** valid ones exit 0 and each invalid one exits 1 naming the rule (FR-5, NFR-14, NFR-18)
- **Given** a record and a PR, **When** `post [--profile P --base B --head H] --issue N --pr M <record>` runs twice for one head SHA, **Then** it validates the record first and refuses to post one that fails, and one `<!-- sdlc-result -->` comment exists on the issue and one on the PR, the second call edits it, and the body is redacted (FR-5, NFR-20, NFR-4)
- **Given** the human report, **When** it is rendered, **Then** it has the eight fields and its `result:` equals the record `status` (FR-5)
- **Given** `tests/test_result_record.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/result_record.py` is 100% and every test passes (NFR-2)
- **Given** a record with the worker-neutral core keys and `extensions.devops-sdlc` holding `scale`, `scale_reason`, `services_touched` (an integer), `flags` and `rollouts`, **When** `validate` runs, **Then** it exits 0; a key outside the core and `extensions`, a non-integer `services_touched`, or a key outside those five keys inside `extensions.devops-sdlc`, exits 1; and a
  record of another worker (`worker: php-sdlc` with its own extension object)
  validates against the core alone (FR-5, NFR-14)
- **Given** `contract/result-record.core.schema.json` and the marketplace-root `schemas/sdlc-result-record.schema.json`, **When** the test compares them, **Then** they are byte-identical and the test fails on any difference; if the shared result format exists, the core is reconciled to it in this story (FR-5)
- **Given** a SUCCESS record whose only `not run` required gate is RS with reason `not applicable` and `extensions.devops-sdlc.services_touched` equal to 0, **When** `validate --profile tests/fixtures/profiles/valid.yml --base B --head H <record>` runs over a diff that touches no service directory, **Then** it exits 0 only because `scale_select.py` recomputes S1 = 0 from that
  diff and it equals `services_touched`, the same record
  over a diff that touches a service, or without `--profile`, or without a diff or change list (`--changes tests/fixtures/results/changes-no-service.json` or `changes-service.json` in the fixture runs), exits 1, a record without RS `not applicable`, an ESCALATED record included, exits 0 without `--profile` or a diff, the same record with `services_touched` of 1 or more, or
  with RS `not run` for any other reason, exits 1, and a record that also has a valid R3 bootstrap waiver exits 0 because
  the two exceptions may coexist while any other `not run` gate exits 1 (FR-5, FR-39, NFR-18)
- **Given** a SUCCESS record whose only `not run` required gate is R3 with reason `not applicable: bootstrap, stack not yet available`, a `bootstrap-mode:` line in `degrade_notes` and a valid unexpired bootstrap entry, **When** `validate` runs, **Then** it exits 0;
  the same record without the note or approval, past `until`, with another gate `not run` (other than RS `not applicable` with `extensions.devops-sdlc.services_touched` equal to 0, which may coexist), or with
  `stack.status: available` exits 1 (FR-39, NFR-18)

**Files:** `scripts/result_record.py`, `tests/test_result_record.py`, `tests/fixtures/results/`, `docs/result-record.md`, `contract/result-record.core.schema.json`, `repo/schemas/sdlc-result-record.schema.json`

**Traces:** FR-5, FR-39, NFR-2, NFR-4, NFR-14, NFR-18, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/result_record.py validate plugins/devops-sdlc/tests/fixtures/results/valid-success.json` (`valid-success.json` has no RS `not applicable`, so it needs no profile or diff)

**Depends on:** 1.8, 1.5

### Story 1.10: State comment and ledger mirror

As a sdlc-team-lead,
I want the issue state comment kept equal to the local ledger,
So that a run resumes at the right stage and I can read its progress.

**Acceptance Criteria:**

- **Given** a ledger with three stage records, **When** `state_comment.py render` runs, **Then** the comment has the marker, the five-column table, `COUNTERS:`, `DONE_STAGE`, `RESUME_STAGE`, `BLOCKED_STAGE`, the `GATE1:` line (`pending` or `approved by <login>`) and the `SCALE:` line, with ledger states mapped to `PASS`, `IN_PROGRESS`, `ESCALATED` (FR-4)
- **Given** a state comment whose recorded head is an ancestor of HEAD, one that is not, and a review record whose head differs from HEAD, **When** `resume` runs, **Then** the first is valid, the second is invalid and re-run, the third is invalid for review and QA (FR-4, NFR-6)
- **Given** `gh` unreachable, **When** `resume` runs, **Then** the cache copy under `target/do-sdlc/state/` is used and a degrade note is printed (NFR-6, NFR-18)
- **Given** two `sync` calls and one concurrent foreign edit, **When** they run, **Then** one comment exists, the foreign edit is rejected with exit 3 and counters are never reset (NFR-20, FR-4)
- **Given** `tests/test_state_comment.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/state_comment.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/state_comment.py`, `tests/test_state_comment.py`

**Traces:** FR-4, NFR-2, NFR-6, NFR-18, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_state_comment.py`

**Depends on:** 1.8

### Story 1.11: Delivery-scale selection and bundle check

As a product owner,
I want the delivery scale computed from measurable signals with the reason recorded,
So that effort is sized the same way every time.

**Acceptance Criteria:**

- **Given** a table of inputs covering S1 = 1, 2, 3 (including three charts `charts/a`, `charts/b` and `charts/c` under the one root `charts/`, which give S1 = 3 and `enterprise`, and many files of one chart, which give S1 = 1), S7 = 200 and 201, and each of S2 to S6 alone, and S3 `breaking`, **When** `scale_select.py` runs on each, **Then** the scale is `quick-flow`,
  `bmad-method` or `enterprise` exactly as the rule says, with signals and a one-line reason naming the deciding branch (FR-6)
- **Given** an issue label `scale:enterprise` on a computed `quick-flow`, and a label `scale:quick-flow` on a computed `enterprise`, **When** the script runs, **Then** the first raises the scale and the second leaves it unchanged with `label_ignored` true and a degrade note (FR-6)
- **Given** a profile with `scale.quick_max_lines: 300`, **When** it is validated, **Then** the validator of Story 1.5 rejects it (tighten-only) (FR-6, FR-9)
- **Given** bundle directories for each scale, one with a missing `flag-plan.md`, **When** `bundle-check --scale S --dir D` runs, **Then** complete bundles exit 0 and the incomplete one exits 1 naming the missing file or `prd.md` heading (FR-15)
- **Given** `tests/test_scale_select.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/scale_select.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/scale_select.py`, `tests/test_scale_select.py`, `tests/fixtures/bundles/`, `docs/scale-selection.md`

**Traces:** FR-6, FR-9, FR-15, NFR-2

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_scale_select.py`

**Depends on:** 1.5

### Story 1.12: Version pinning

As a platform engineer,
I want `pin_versions.py` to record exact tool and chart versions with date and source,
So that no floating version reaches a chart, a policy or a doc.

**Acceptance Criteria:**

- **Given** a recorded registry file and a profile naming Argo CD, Argo Rollouts and its Gateway API plugin, Helm, Tilt, k3d, the policy-controller, cosign, Trivy, kubeconform, kube-linter, VictoriaMetrics, VictoriaLogs, Vector, cert-manager, Sealed Secrets, GO Feature Flag, CloudNativePG, Pulumi and Kubernetes, **When** `pin_versions.py` runs, **Then** the `versions` block
  holds an exact version, a resolution date and a source for each, unresolved ones are marked `unverified` (FR-37)
- **Given** a second run on unchanged input, **When** it runs, **Then** the profile is byte-identical (FR-37, NFR-20)
- **Given** a floating range or `latest` in the block, **When** `validate_profile.py` runs, **Then** it exits 1 (FR-37, NFR-10)
- **Given** network resolution requested without `--allow-network`, **When** the script runs, **Then** it refuses and exits 2 (NFR-13)
- **Given** `tests/test_pin_versions.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/pin_versions.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/pin_versions.py`, `tests/test_pin_versions.py`, `tests/fixtures/registry/`

**Traces:** FR-37, NFR-2, NFR-10, NFR-13, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_pin_versions.py`

**Depends on:** 1.3, 1.5

### Story 1.13: Setup discovery and deterministic profile generation

As a repository maintainer,
I want discovery of the Kubernetes and hosting-layer targets of a repository,
So that setup proposes a correct profile without running anything.

**Acceptance Criteria:**

- **Given** fixture repositories (chart-only, with a Pulumi hosting layer, with flag files, empty), **When** `devops_k8s.py generate-profile --repo DIR` runs (a new entry script that no 0.1.0 command calls; the 0.1.0 `devops.py discover` route, its JSON shape and its `DISCOVERED` status are not touched, ADR-39), **Then** Helm charts including library charts, Kustomize bases,
  Tiltfile, k3d config, the platform repository, Rollout and AnalysisTemplate files, `ClusterImagePolicy` and conftest policy directories, flag files and Pulumi roots equal the golden profile of each fixture (FR-8, FR-35)
- **Given** a repository Makefile, **When** discovery runs, **Then** `make.*` keys are filled with existing target names read from the text, missing ones are `null`, and Make is never executed (FR-8, NFR-5)
- **Given** an unchanged repository, **When** profile generation runs twice, **Then** the second profile is byte-identical and `.claude/settings.json` is never written (FR-8, NFR-20)
- **Given** `tests/test_discovery.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/discovery.py` and `scripts/devops_k8s.py` is 100% and every test passes (NFR-2)
- **Given** the retained `tests/test_runtime.py`, `tests/test_runtime_edges.py` and `tests/test_entrypoints.py` (which pin the `devops.py discover` output and `DISCOVERED`) and the unchanged 0.1.0 `commands/do-sdlc-setup.md` (which consumes that output until Story 5.9), **When** the V1 gate runs after this story, **Then** they pass without being edited, `scripts/devops.py` is
  byte-identical to the base ref and imports none of the new modules, and no 0.1.0 command, agent or skill calls `devops_k8s.py`, so the hash-verified 0.1.0 reader never has to cover an unverified sibling (ADR-36, ADR-39) (FR-35, NFR-18)

**Files:** `scripts/discovery.py`, `scripts/devops_k8s.py`, `tests/test_discovery.py`, `tests/fixtures/repos/`

**Traces:** FR-8, FR-35, NFR-2, NFR-5, NFR-18, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/devops_k8s.py generate-profile --repo plugins/devops-sdlc/tests/fixtures/repos/chart-only` and `git diff --quiet devops-sdlc-v0.1.0 -- plugins/devops-sdlc/scripts/devops.py`

**Depends on:** 1.3, 1.5, 1.6

### Story 1.14: Transition-tolerant retained suites, snapshot bounds and CI base ref

As a plugin maintainer,
I want the retained 0.1.0 suites to measure the 0.1.0 component set read at the base ref and a declared manifest instead of pinned totals,
So that new skills, new agents and rewritten commands do not fail V1 before Stories 6.2 and 6.5 rebase those suites, the growing plugin tree stays inside the snapshot bounds of the prompt judge, and the CI runtime job can resolve the base ref.

**Acceptance Criteria:**

- **Given** `tests/component_state.py` and the base ref `RELEASE_BASE` (A10), **When** it runs, **Then** it reads the 0.1.0 set with `git ls-tree` (8 commands, 7 agents, 14 skills, 2 guides), classifies every file under `commands/`, `agents/` and `skills/` as `unchanged`, `rewritten`, `added` or `retired` by blob comparison, and fails closed with a message naming the missing
  ref when neither the tag nor commit `41858fd` resolves (A10, NFR-18)
- **Given** `tests/component_manifest.json`, **When** it is loaded, **Then** it declares the permitted additions (the ten new skills with epic 4, the five new agents and `sdlc-orchestrator` with epic 5) and the seven retiring components (`infrastructure-implementer`, `qa-infrastructure-tester`, `state-migration-reviewer`, `infrastructure-quality`, `delivery-and-rollback`,
  `state-migration`, `terraform-terraspace`, retired by Story 7.1, all present or all absent), and a component that is neither in the base set nor in the manifest fails the suite naming it (FR-33, FR-22)
- **Given** `tests/test_prompt_contracts.py`, **When** the V1 gate runs, **Then** the counts 8, 7 and 14 are asserted on the base set read from the ref, the 0.1.0 contract strings only on components classified `unchanged`, and both guide inventories compare the unchanged 0.1.0 skills until a guide differs from the base and the exact set of all skill folders afterwards (Story 5.4) (FR-35, FR-33)
- **Given** `tests/prompt_judge.py` and `tests/test_prompt_judge.py`, **When** they run, **Then** the constant `EXPECTED_ARTIFACTS` is replaced by a function that returns 31 minus the retired plus the manifest additions present in the tree, the inventory test asserts that function, and the message no longer names a fixed 31-artifact baseline (FR-35)
- **Given** a fixture tree built in a temporary git repository at test time (never committed) with one added skill, one rewritten command, one retired component and one undeclared component, **When** the suites run on it, **Then** the first three pass and the undeclared component fails naming its path; on the real tree after this story every retained suite passes with no prompt
  component changed (FR-35, NFR-18)
- **Given** `component_state.required(epic)` and the command `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic <n>`, **When** they are called with 1 to 7, **Then** they return the base components still required plus every manifest addition of that epic or earlier, `check` exits 1 naming the path when a required component is missing, a manifest
  component of epic 5, 6 or 7 exists while n is 4 or less, a manifest component of a higher rank exists while n is 5 or more (the rank order is 1, 2, 3, 4, 8, 5, 6, 7) or, for epics 1 to 4, a base component is `rewritten`; for n from 1 to 4 the manifest components of the additive epics 1 to 4 and 8 that are already on disk are tolerated because the Wave Plan runs the Epic 4
  skills before Epics 2 and 3 end (ADR-42), and a
  temporary-repository fixture with an Epic 4 skill on disk passes `check --epic 1`, `--epic 2` and `--epic 3` and fails `--epic 1` when a manifest agent of Epic 5 is on disk; 6 equals 5, and 7 is the exact 0.2.0 set of 8 commands, 10 agents, 31 skills and 2 guides; `test_release_points.py` (Story 4.2) reaches the same function through `RELEASE_EPIC` (ADR-37, FR-33)
- **Given** `tests/test_component_state.py` exists, **When** the V1 gate runs, **Then** every branch of `component_state.py` is exercised and every test passes (the module is test support, outside the coverage source of `scripts/`) (NFR-2)
- **Given** `tests/prompt_judge.py`, whose `plugin_snapshot()` walks every file of the plugin root and raises `Plugin inputs exceed assessment bounds.` above `MAX_FILES = 500` or `MAX_SNAPSHOT_BYTES = 2_000_000` and `Plugin inputs must not contain symlinks.` on a symlink (the 0.1.0 plugin measures 950,094 bytes in 72 files, and the retained
  `test_default_inventory_is_exactly_31_in_repository` and the live judge of Story 7.5 snapshot the real plugin), **When** this story ends, **Then** the two constants are `MAX_SNAPSHOT_BYTES = 4_500_000` and `MAX_FILES = 600`, the budget derived in A16 and ADR-40 (the planned final tree of 3,426,620 bytes in 448 files plus 30 percent headroom, rounded up), no other line of the
  module changes for this purpose, the symlink rule is kept, a test asserts both values and that the snapshot of the real plugin succeeds with headroom, and the retained boundary tests of `test_prompt_judge.py`, which patch the constants, pass unchanged; raising the two constants is an allowed FR-35 change class and this story runs in W2, before any fixture-heavy story (FR-35, FR-33, NFR-18)
- **Given** `repo/.github/workflows/devops-quality.yml` and a runner whose `actions/checkout` makes a depth-1 clone of the pull-request merge commit (the tag `devops-sdlc-v0.1.0` is local only and commit `41858fd` is absent from a shallow history, A10), **When** this story ends, **Then** the `runtime` job's checkout step sets `fetch-depth: 0` (Story 7.3 keeps it), a test reads
  the workflow text and asserts the setting, and a test that makes a temporary repository, clones it with `git clone --depth 1 file://<tmp>` (a plain local path ignores `--depth`, warns `depth is ignored in local clones` and makes a full clone, so the `file://` URL or `--no-local` is required), asserts that `git rev-parse --is-shallow-repository` prints `true` in the clone,
  runs `component_state.py` there and asserts exit 1 with the message that names the missing ref and never a skip, so the suites that read the base ref run in the DevOps runtime job (ADR-41, FR-35, NFR-18)

**Integration note (delta bundle, IR-82):** the snapshot constants `MAX_SNAPSHOT_BYTES = 4_500_000` and `MAX_FILES = 600` and the corpus figures of this story are the original 0.2.0 values and are superseded by Stories 8.1 and 8.2 of the delta bundle (`6_500_000` and `810`; the story text and criteria otherwise stay). The sentence "the rank order is 1, 2, 3, 4, 8, 5, 6, 7" is
added to the criterion that defines `check --epic`.

**Files:** `tests/component_state.py`, `tests/component_manifest.json`, `tests/test_component_state.py`, `tests/test_prompt_contracts.py`, `tests/prompt_judge.py`, `tests/test_prompt_judge.py`, `repo/.github/workflows/devops-quality.yml`

**Traces:** FR-22, FR-33, FR-35, NFR-2, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_state.py` and `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic 1`

**Depends on:** 1.4

### Story 1.15: Plugin-context budget for the retained agent CLI

As a plugin maintainer,
I want the retained agent CLI to load the whole prompt corpus of every release point,
So that V1, the FR/NFR gate and the judges keep working while the corpus grows from 31 components to the 47 of the end of Epic 5 (ADR-38).

**Acceptance Criteria:**

- **Given** `scripts/agent_cli.py` with `MAX_CONTEXT = 330_000` (it caps the plugin corpus in `read_plugin_components` and also every composed prompt and request; the 0.1.0 corpus measures 326,104 bytes over 31 components and the largest scenario prompt of the 0.1.0 catalog composes to 329,997 bytes, leaving 3 bytes) and the budget derived in ADR-38 (326,104 plus ten new skills
  of at most 12,500 bytes, six new agents of at most 8,500 bytes and growth of at most 25 percent of the 0.1.0 corpus gives a corpus peak of 583,630 bytes: 326,104 + 125,000 + 51,000 + 81,526, where 81,526 is 25 percent of 326,104 rounded to the byte, plus an 8,000-byte allowance for the composed request and overhead, 591,630, rounded up), **When** this story ends, **Then** the
  constant is `600_000` and no other line of the module changes (raising the cap to the stated budget is an allowed FR-35 change class), the literals that pin the old cap in retained tests (`330_000` in `tests/test_agent_cli.py` line 380 and in `tests/test_agent_cli_e2e.py` lines 304 and 308 read `adapter.MAX_CONTEXT`, and the `165_000` count of two-byte "é" characters in the
  UTF-8 boundary test of `tests/test_agent_cli.py` reads `adapter.MAX_CONTEXT // 2`, so the payload stays two bytes per character and the expected byte count is `adapter.MAX_CONTEXT`) (an allowed FR-35 change
  class: constants follow the cap), every other assertion is unchanged, and all `test_agent_cli*.py` tests pass, including `test_complete_shipped_context_and_all_behavior_requests_fit_byte_limit` (FR-35, NFR-18)
- **Given** `component_state.py check --epic <n>`, **When** it runs on the real tree, **Then** it also calls `agent_cli.read_plugin_components` on the plugin root, prints `CORPUS: <bytes> bytes over <n> components, ceiling <c>, headroom <h>`, and exits 1 naming bytes, ceiling and headroom when the corpus exceeds the ceiling of that release point or when the loader raises
  `Plugin context exceeds the evaluation limit`; the ceilings are constants of the module: epics 1 to 4 one cumulative additive line (ADR-42): the measured base corpus (326,104, no prompt component changes) while no Epic 4 skill is on disk and 460,000 (base plus ten skills) once any is, for every n from 1 to 4, epics 5 and 6 592,000 (the budget minus the 8,000-byte request
  allowance), epic 7 530,000 (592,000 minus the 65,635 bytes of the seven retired components as the loader counts them (55,983 for six plus the 9,606 bytes of `terraform-terraspace` and its 46-byte chunk header), 526,365, rounded up) (ADR-38, FR-33, NFR-18)
- **Given** fixture plugin trees generated in temporary directories at test time (never committed, A16), one whose corpus equals its ceiling, one a single byte over and one whose loader raises, **When** `check` runs on each, **Then** the first passes and the other two exit 1 with the named values, and a fixture that is under the ceiling but over `MAX_CONTEXT` exits 1 as well; a
  fixture with one Epic 4 skill (corpus above 326,104) passes `check --epic 1`, `--epic 2` and `--epic 3` against ceiling 460,000 while the same corpus without an Epic 4 skill exits 1 against 326,104 (ADR-42, NFR-18)
- **Given** `tests/test_component_state.py`, **When** the V1 gate runs, **Then** a test loads the real tree through `agent_cli.plugin_context` and asserts that the corpus is at most `MAX_CONTEXT`, so every story of Epics 4 and 5 that adds or grows a prompt component proves in its own V1 that `fr_nfr_gate.py` and `behavior_judge.py`, which hand the plugin root to
  `agent_cli.plugin_context`, can still load it, and every branch of the new code is exercised (NFR-2, NFR-18)
- **Given** `component_state.py check --epic <n>` and the snapshot bounds of Story 1.14, **When** it runs on the real tree, **Then** it also calls `prompt_judge.plugin_snapshot` on the plugin root, prints `SNAPSHOT: <bytes> bytes in <n> files, limits <MAX_SNAPSHOT_BYTES> and <MAX_FILES>, headroom <h>` and exits 1 naming bytes, files and limits when the snapshot raises
  `Plugin inputs exceed assessment bounds.`, when the tree holds a symlink or when the measured bytes or files exceed the constants, and temporary-directory fixtures cover a tree exactly at each limit (passes), one byte or one file over (exits 1) and a symlink (exits 1), so every release point proves that the retained inventory test and the live judge can still snapshot the
  plugin (ADR-40, FR-33, NFR-18)
- **Given** a measured peak above 600,000 bytes at a later release point, **When** `check` fails on it, **Then** the failure message names ADR-38, whose recorded fallback (per-session component selection in `plugin_context`) needs a new ADR and story before the cap is raised again; the cap is never raised silently (FR-35, NFR-18)

**Integration note (delta bundle, IR-82):** the cap `MAX_CONTEXT = 600_000` and the ceilings of this story (326,104; 460,000; 592,000; 530,000) are the original 0.2.0 values and are superseded by Stories 8.1 and 8.2 of the delta bundle (`MAX_CONTEXT = 890_000`; additive 746,000, peak 878,000, final 816,000); the story text and criteria otherwise stay. The test
`test_complete_shipped_context_and_all_behavior_requests_fit_byte_limit` of this story passes the judge-snapshot argument (Story 8.1, AM-67).

**Files:** `scripts/agent_cli.py`, `tests/test_agent_cli.py`, `tests/test_agent_cli_e2e.py`, `tests/component_state.py`, `tests/test_component_state.py`

**Traces:** FR-33, FR-35, NFR-2, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic 1` (at W3, before any Epic 4 skill exists, prints `CORPUS: 326104 bytes over 31 components`; later waves print the larger corpus against ceiling 460,000)

**Depends on:** 1.14

### Story 1.16: Profile v2 validator: rollout, bootstrap, hosting scope, wait and guardrail rules

As a plugin maintainer,
I want `validate_profile.py` to enforce the rollout, bootstrap, hosting scope, platform-repository and business-guardrail rules,
So that the protected keys of the profile cannot be loosened by an agent.

**Acceptance Criteria:**

- **Given** an `images.local_registry_pattern` that does not start with `k3d-`, `localhost` or `*.localhost`, or that names a registry other than the local one or GHCR, and `rollout.*` values looser than the shipped defaults (a lower `soak_seconds` or `min_requests`, a higher `max_error_ratio` or `max_p95_seconds`), **When** validated, **Then** each exits 1 naming the key (FR-30, FR-27, NFR-11)
- **Given** a `bootstrap` entry, **When** validated, **Then** a waiver of R3 only with named repositories, an unexpired `until`, `approved_by` and `approval_ref` exits 0, and each forbidden case exits 1: another gate waived, a missing approval field, past `until`, the current repository not listed, a non-null `make.stack_test`, or a contract file with `stack.status: available` (FR-39, NFR-18)
- **Given** a `hosting_scope.extra_allow` entry, **When** it is validated, **Then** an entry with a `prefix` (a resource-type prefix such as `digitalocean:`), `approved_by` and `approval_ref` exits 0, and an entry without an approval field, with an empty prefix or with a wildcard-only prefix exits 1; the key is a protected-config entry that only a maintainer adds (FR-31, FR-10)
- **Given** `wait.interval_seconds`, `wait.polls`, `platform_repo`, `org_app` and `flags.files`, **When** they are validated, **Then** an interval from 60 to 600 and 1 to 6 polls pass and any other value exits 1, a `platform_repo` without `org_app` exits 1, a `contexts` map that names a context other than `local`, `main` or `rehearsal` exits 1, and `capabilities.flags: true`
  without both `flags.files.test` and `flags.files.prod` exits 1 (FR-21, NFR-7, FR-26, FR-27)
- **Given** `rollout.business_guardrails` entries, **When** they are validated, **Then** an empty list or entries that each hold a non-empty unique `name`, a PromQL `query` containing both `{service}` and `{env}`, a `comparator` of `min` or `max` and a numeric `threshold` exit 0, and each of a missing field, an unknown comparator, a non-numeric threshold, a query without both
  placeholders and a duplicate name exits 1 with a `VIOLATION: rollout.business_guardrails` line; the list is a protected-config entry that only a maintainer changes (FR-27, FR-10)
- **Given** a profile with `engines: [pulumi]`, **When** `hosting_scope.preview_artifact` is validated, **Then** a bare name matching `^[A-Za-z0-9._-]+$` exits 0 and a value with a slash, a space, `..`, a shell metacharacter or an empty string exits 1 with a `VIOLATION: hosting_scope.preview_artifact` line (FR-31)
- **Given** the rules of this story added to `tests/test_validate_profile.py`, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/validate_profile.py` stays 100% and every test passes (NFR-2)

**Files:** `scripts/validate_profile.py`, `tests/test_validate_profile.py`, `tests/fixtures/profiles/bootstrap/`, `tests/fixtures/profiles/rollout/`

**Traces:** FR-10, FR-21, FR-26, FR-27, FR-30, FR-31, FR-39, NFR-2, NFR-7, NFR-11, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_validate_profile.py`

**Depends on:** 1.5

### Story 1.17: Path-specific prompt-contract assertions follow the component state

As a plugin maintainer,
I want every hard-coded path or vocabulary assertion of `test_prompt_contracts.py` to follow the component state,
So that rewriting a skill, retiring an agent or adding an agent that uses the new vocabulary does not fail V1 before Story 6.2 (ADR-37).

**Acceptance Criteria:**

- **Given** `component_state.base_or_current(path)`, **When** it is called for a component, **Then** it returns the working-tree text while `component_state` classifies the file `unchanged` and the blob at `RELEASE_BASE` (`git show`) when it is `rewritten` or `retired`, and fails naming the path when the file is neither in the base set nor the manifest (ADR-37, FR-33, FR-35)
- **Given** `test_active_marker_and_atomic_contract_removal_is_detected`, which asserts zero contract violations in `commands/do-sdlc-qa.md` (rewritten in Story 5.14), `agents/qa-infrastructure-tester.md` (retired in Story 7.1) and `skills/terraform-terraspace/SKILL.md` (retired in Story 7.1), **When** it runs, **Then** each text comes from `base_or_current`, so the detector
  keeps a pinned input at every release point and an `unchanged` component that loses its needle still fails with `atomic reservation` (FR-35, NFR-18)
- **Given** the loop that asserts `"ESCALATED"` appears in no `agents/*.md` (the 0.1.0 vocabulary), **When** it runs, **Then** it covers only agents classified `unchanged`, and a `rewritten` or `added` agent (`fr-nfr-reviewer`, `platform-planner`, `sdlc-orchestrator` and the others of Epic 5) may contain `SUCCESS` and `ESCALATED` (FR-35, FR-22)
- **Given** the tests that read `commands/do-sdlc.md` and `skills/terraform-terraspace/SKILL.md` by path, **When** they run, **Then** both read through `base_or_current` (FR-35)
- **Given** fixture trees generated in temporary directories at test time and never committed (a rewritten `python-pulumi` without the old needle, a new agent containing `ESCALATED`, a rewritten `do-sdlc.md`, a retired agent and an unchanged skill that lost its needle), **When** the suite runs on each, **Then** the first four pass and the last fails with `atomic reservation` (FR-35, NFR-18)
- **Given** the module `tests/test_prompt_contracts.py`, **When** a grep reads it, **Then** no literal path under `commands/`, `agents/` or `skills/` is read except through `base_or_current` or a loop over components classified `unchanged`, and the retained suites pass on the real tree with no prompt component changed (FR-35, NFR-2)

**Integration note (delta bundle, IR-82):** the manifest roster of Story 8.2 extends the epoch table of `component_state.py`; the rank order of `check --epic` is 1, 2, 3, 4, 8, 5, 6, 7, and the criterion of Story 1.14 that defines `check --epic` states it.

**Files:** `tests/component_state.py`, `tests/test_component_state.py`, `tests/test_prompt_contracts.py`

**Traces:** FR-22, FR-33, FR-35, NFR-2, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_prompt_contracts.py`

**Depends on:** 1.14, 1.15

## Epic 2: Platform contract and safety guards (additive)

The versioned platform contract with its validators, and the write-path guard with its guarded clients: the allowlist, the `devops_k8s.py tool` route, the read-only observability client, the offline flag-file checker, the hosting scope check and the migration lint. All additive to the 0.1.0 flow, so the plugin is releasable after this epic.

### Story 2.1: Platform contract file, document and validator

As a sdlc-team-lead,
I want a versioned machine-readable platform contract,
So that I depend on stack commands, names and rules that cannot drift unnoticed.

**Acceptance Criteria:**

- **Given** `contract/platform-contract.yml` with `contract_version: 1`, **When** `contract_check.py validate` runs, **Then** it exits 0, and the file lists the four stack commands with exit codes 0, 1, 2, 3 and the last-line JSON keys `command`, `status`, `services`, the environments `local`, `test`, `prod`, the URL pattern, labels, namespaces, metrics, recording rules, log
  fields, Rollout, AnalysisTemplate and flag rules, the ladder and the health paths (FR-24, FR-25)
- **Given** at least eight mutated copies: unknown key, missing key, flag regex example violating the rule, Rollout name rule not equals-service, metric outside the standard set, ladder out of order, an exit code removed, a stack command removed, **When** each is validated, **Then** each exits 1 and names the rule (FR-24, FR-27)
- **Given** the flag-key regex against valid and invalid keys, **When** it is applied, **Then** `billing.new-invoice-view` passes and `Billing.New`, `billing.`, `.x` and `a.b.c` fail (FR-27)
- **Given** `tests/test_contract_check.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/contract_check.py` is 100% and every test passes (NFR-2)
- **Given** the contract file, **When** its `recording_rules` and `analysis_templates` are read, **Then** the recording rules are `service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m` and `service:container_restarts:increase15m`, each AnalysisTemplate (`error-rate`, `latency-p95`, `restarts`) names the one recording rule its query reads, and a
  mutated copy with a missing restarts rule or an AnalysisTemplate query outside those names exits 1 (FR-24, FR-28, FR-32)

**Files:** `contract/platform-contract.yml`, `scripts/contract_check.py`, `tests/test_contract_check.py`, `tests/fixtures/contracts/`, `docs/platform-contract.md`

**Traces:** FR-24, FR-25, FR-27, FR-28, FR-32, NFR-2

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/contract_check.py validate plugins/devops-sdlc/contract/platform-contract.yml`

**Depends on:** 1.2

### Story 2.2: Manifest lint: workload and rollout rules

As a platform engineer,
I want `lint-manifests` to check the zero-downtime baseline on rendered manifests,
So that a one-replica or probe-less workload fails before any cluster sees it.

**Acceptance Criteria:**

- **Given** a good rendered fixture, **When** `contract_check.py lint-manifests DIR` runs, **Then** it exits 0 (FR-28)
- **Given** fixtures with each rule removed in turn: label, Rollout name, canary strategy, `maxUnavailable: 0`, 2 replicas, PDB, readiness or startup probe, `preStop`, grace longer than drain, topology spread, HPA, ServiceMonitor, NetworkPolicy, the three analysis template names, the minimum-traffic condition, **When** each is linted, **Then** each exits 1 with a message that
  names the rule, one case per rule (FR-28, FR-24)
- **Given** an unreadable document (anchor), **When** it is linted, **Then** the result is `not run (unsupported input)` with exit 1, never a pass (NFR-18)
- **Given** `tests/test_contract_check.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/contract_check.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/contract_check.py`, `tests/test_contract_check.py`, `tests/fixtures/charts/`

**Traces:** FR-24, FR-28, NFR-2, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_contract_check.py`

**Depends on:** 1.2, 2.1

### Story 2.3: Manifest lint: supply chain, secrets, policy kinds, chart parity

As a security reviewer,
I want `lint-manifests` to enforce image, secret, policy and parity rules,
So that local, test and prod run the same signed digest-pinned charts.

**Acceptance Criteria:**

- **Given** rendered test or prod manifests with an image from a registry other than `ghcr.io`, an image by tag only, an image outside `ghcr.io`, a `Secret` with data and a Kyverno policy of any kind, **When** `lint-manifests --env test` runs, **Then** each case exits 1 with a blocking message; a digest-pinned GHCR image and a `SealedSecret` pass (FR-30, NFR-15)
- **Given** three render sets local, test and prod with `--compare local test prod`, **When** the chart reference and chart digest are identical, **Then** it exits 0 even though the local image digest differs, and a set with a local-only chart fork or a different chart digest exits 1 naming the environment (NFR-11)
- **Given** `tests/test_contract_check.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/contract_check.py` is 100% and every test passes (NFR-2)
- **Given** a local render set with an image from `k3d-registry.localhost:5000/` by tag and a `Secret` with data labelled `vilna.io/dev-secret: "true"`, **When** `lint-manifests --env local` runs, **Then** it exits 0, while the same image or Secret in the `--env test` and `--env prod` sets exits 1 naming the rule; an image from an unlisted registry fails in test and prod, an
  unlabelled `Secret` with data fails in local, and a call without `--env` exits 2 (FR-30, NFR-11, NFR-15)
- **Given** `contract_check.py lint-deploy-diff <diff> --opener agent|app --body FILE` over fixture diffs of the platform repository, **When** an agent-opened diff touches `deploy/chart/release.yaml`, **Then** it exits 1 naming `release file is App-owned`; **When** an App-opened diff changes any file other than the release file, `deploy/prod` or a flag file under a kill shape,
  **Then** it exits 1 naming `app shape`; **When** an agent diff changes more than one add-on pin in `platform/versions.yaml`, or the same add-on or `vilna-service` chart reference in test and prod at once, **Then** it exits 1 naming `staging order`; and a values-only or flag-file-only agent diff and a release-file-only App diff exit 0 (FR-21, FR-26, FR-28, NFR-8)

**Files:** `scripts/contract_check.py`, `tests/test_contract_check.py`, `tests/fixtures/charts/`

**Traces:** FR-21, FR-26, FR-28, FR-30, NFR-2, NFR-8, NFR-11, NFR-15

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_contract_check.py`

**Depends on:** 2.2

### Story 2.4: Makefile stack-target check

As a platform engineer,
I want `lint-makefile` to verify the four stack targets,
So that org phase P2 can implement them against a checkable contract.

**Acceptance Criteria:**

- **Given** a Makefile fixture defining `stack-up`, `stack-test`, `stack-logs` and `stack-down` with help comments, **When** `contract_check.py lint-makefile F` runs, **Then** it exits 0 (FR-25)
- **Given** a Makefile lacking `stack-down`, **When** it runs, **Then** it exits 1 naming the missing target (FR-25)
- **Given** a captured last output line of a stack command, **When** the JSON-line checker runs, **Then** `{"command": "stack-up", "status": "ok", "services": []}` passes and a line with a missing key or an unknown status fails (FR-25)
- **Given** Makefile fixtures that name `~/.kube/config`, `KUBECONFIG=/tmp/prod.yaml`, `--context prod-main`, `~/.pulumi/credentials.json` or `pulumi up` in the Makefile, in an `include` file or in a recipe script, and one that names only `k3d-*` contexts and the isolated kubeconfig, **When** `contract_check.py lint-makefile --credentials F` runs, **Then** each of the first
  exits 1 naming file and line and the last exits 0 (FR-25, FR-26, NFR-8)
- **Given** `tests/test_contract_check.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/contract_check.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/contract_check.py`, `tests/test_contract_check.py`, `tests/fixtures/makefiles/`

**Traces:** FR-25, FR-26, NFR-2, NFR-8

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_contract_check.py`

**Depends on:** 2.3

### Story 2.5: Tool allowlist and write-path guard

As a product owner,
I want a pure decision function that refuses write verbs against non-local clusters,
So that no agent action can write to test or prod outside git pull requests.

**Acceptance Criteria:**

- **Given** every denied verb of the Safety Model (kubectl, helm, argocd, pulumi, gh workflow dispatch) and a context name from `contexts.main` and one from `contexts.rehearsal`, **When** `allowlist.decide` runs on each pair, **Then** each is refused with a reason and the matching read verbs (`kubectl get|describe|logs|top|events|explain|api-resources|version|auth can-i`,
  `kubectl argo rollouts get|list|status`, `helm get|list|status|history`, `argocd app get|list|diff|history|manifests`) are allowed, and every `pulumi` verb is refused because the agent holds no Pulumi Cloud or provider credential (org ADR-49) (FR-11, FR-26, NFR-8)
- **Given** a `kubectl` call with no `--context`, or with a context in no profile list, **When** it is decided, **Then** it is refused (unknown is non-local) (FR-11, NFR-8)
- **Given** a `k3d` or `tilt` call naming a non-local context, and a tool outside the allowlist, **When** it is decided, **Then** both are refused (FR-11)
- **Given** a context in `contexts.local`, **When** any `kubectl` verb is decided, **Then** it is allowed (FR-26)
- **Given** `tests/test_allowlist.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/allowlist.py` is 100% and every test passes (NFR-2)
- **Given** the write verbs that no deny list names: `kubectl autoscale`, `kubectl proxy`, `kubectl argo rollouts promote|abort|undo|retry|restart|set-image`, `helm test`, `argocd app edit|unset|delete-resource|set`, `argocd appset|cluster|repo|account` writes, and an invented verb such as `kubectl frobnicate`, **When** `allowlist.decide` runs on each with a test, a prod and an
  unknown context, **Then** each is refused because the non-local rule is an explicit read set and everything else is refused (FR-11, NFR-8, NFR-18)
- **Given** `gh pr merge`, a `gh api` call to a merge endpoint or with a write method outside the plugin's paths (issue and PR comments, commit statuses, pull request and issue creation), a `gh ruleset` or branch-protection write, a `git push` to the default branch of any repository, to `deploy/prod` or to a `prod/*` tag, a workflow dispatch (`gh workflow run` or a `gh api`
  dispatches call), and a `git push` with a force or hook-bypass flag, **When** each is decided, **Then** each is refused with a reason, while `gh pr create|ready|view`, `gh api` GET and a `git push` to a feature branch are allowed (FR-11, FR-21, NFR-8)

**Files:** `scripts/allowlist.py`, `tests/test_allowlist.py`

**Traces:** FR-11, FR-21, FR-26, NFR-2, NFR-8, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_allowlist.py`

**Depends on:** 1.5

### Story 2.6: `devops_k8s.py` guarded `tool`, `exec` and `preflight` routes

As a plugin maintainer,
I want the guarded execution routes in the new entry script `devops_k8s.py`, which imports the contained-path, intention and evidence functions of the hash-verified 0.1.0 `devops.py` and the new `allowlist.py` and `redaction.py`,
So that the allowlist is enforced where processes start, the 0.1.0 evidence machinery is reused and `devops.py` itself stays unchanged and import-free of new modules until Story 6.3 (ADR-39).

**Acceptance Criteria:**

- **Given** `devops_k8s.py tool --context C -- kubectl get pods`, **When** it runs against a fake `kubectl`, **Then** it launches the argument vector without a shell, writes an intention hash and an immutable evidence file, and prints redacted JSON; a denied verb exits 2 before any process starts (FR-11, FR-35)
- **Given** `devops_k8s.py exec --make-key helm_lint`, **When** it runs with a profile mapping `helm_lint: helm-lint`, **Then** it runs `make helm-lint` only, a `null` mapping reports capability absent and never runs a raw command (NFR-5, FR-11)
- **Given** the retained intention, evidence and contained-path tests, **When** the V1 gate runs, **Then** they pass unchanged, `scripts/devops.py` is byte-identical to the base ref, and `scripts/devops_k8s.py` has 100% line and branch coverage (FR-35, NFR-2)
- **Given** the denied-verb matrix run through the CLI, **When** it executes, **Then** the command recorder shows zero launched mutating processes (NFR-8)
- **Given** `devops_k8s.py exec --make-key stack_test` and a host kubeconfig whose current context is a main-cluster name, **When** it runs against a fake `make` that prints `kubectl config current-context`, **Then** the child sees a `k3d-*` context only: `KUBECONFIG` points at the isolated file `target/do-sdlc/kubeconfig-local.yaml`, the `CLOUDFLARE_*`, `CONTABO_*`,
  `PULUMI_*`, `AWS_*`, `ARGOCD_*` and host `KUBECONFIG` variables are absent from its environment, and if the isolated file would hold a non-local context the call exits 2 before any process starts (FR-11, NFR-8)
- **Given** `devops_k8s.py exec --make-key pulumi_validate`, a fake `make` that calls a fake `pulumi` and a host with `~/.pulumi/credentials.json`, **When** it runs, **Then** `HOME` and `XDG_CONFIG_HOME` are the empty directory `target/do-sdlc/home`, the fake `pulumi` sees `PULUMI_HOME=target/do-sdlc/pulumi-home` (an empty directory) and
  `PULUMI_BACKEND_URL=file://<repo root>/target/do-sdlc/pulumi-empty`, finds no credentials file and sees no
  `PULUMI_ACCESS_TOKEN` (FR-11, NFR-8)
- **Given** a governed Makefile that hard-codes `--kubeconfig ~/.kube/config` or `pulumi up`, **When** `devops_k8s.py exec --make-key stack_test` or `devops_k8s.py preflight` runs, **Then** `exec` exits 2 before any process starts and `preflight` prints `PREFLIGHT: failed` naming the file and line (FR-26, NFR-8)
- **Given** `devops_k8s.py preflight` with a fake `kubectl` and a fake `gh`, **When** `kubectl auth can-i --list` for a main or rehearsal context shows a write verb on any resource (apart from the self-review resources), or the GET of the repository rulesets of a governed repository shows no active default-branch ruleset that requires a pull request and the statuses
  `BMAD FR/NFR Review Gate` and `devops-sdlc/static-gates`, or lists a bypass actor other than the app named by `org_app`, **Then** it prints `PREFLIGHT: failed` naming the context or the missing rule and exits 1; a read-only credential and a conforming ruleset print `PREFLIGHT: ok` and exit 0 (FR-26, FR-11, NFR-8, NFR-18)

**Files:** `scripts/devops_k8s.py`, `tests/test_devops_tool.py`

**Traces:** FR-11, FR-26, FR-35, NFR-2, NFR-5, NFR-8, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_devops_tool.py` and `git diff --quiet devops-sdlc-v0.1.0 -- plugins/devops-sdlc/scripts/devops.py`

**Depends on:** 2.5, 1.4, 1.13

### Story 2.7: Read-only observability client

As a on-call engineer,
I want GET-only queries to VictoriaMetrics, VictoriaLogs, Alertmanager and Argo CD read endpoints,
So that I verify test and prod without a write path.

**Acceptance Criteria:**

- **Given** a fake HTTP server on a loopback port named as the profile endpoint, **When** `observe.py query --env test --endpoint victoriametrics --path /api/v1/query?...` runs with `--allow-network`, **Then** it performs one GET and prints redacted JSON (FR-26, NFR-13)
- **Given** a non-GET method, a host outside `observability.endpoints.<env>`, a redirect to another host or a token in the URL, **When** it is requested, **Then** each is refused (FR-26, NFR-8)
- **Given** a read token in the named environment variable, **When** a request is sent and logged, **Then** the token appears in no output or evidence file (NFR-4)
- **Given** `tests/test_observe.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/observe.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/observe.py`, `tests/test_observe.py`

**Traces:** FR-26, NFR-2, NFR-4, NFR-8, NFR-13

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_observe.py`

**Depends on:** 1.4, 1.5

### Story 2.8: Offline flag-file checker: key rules, default off and experiment block

As a release engineer,
I want an offline checker for the flag files `deploy/flags/test.yaml` and `deploy/flags/prod.yaml`,
So that every flag has a valid key, defaults to off and every experiment declares its hypothesis, control and kill rule before a pull request can merge.

**Acceptance Criteria:**

- **Given** a flag file with `billing.new-invoice-view` whose default variation is off, **When** `flag_files.py check` runs, **Then** it exits 0; a key that does not match the contract regex, a flag whose code default is on, a flag whose default variation is on before its ladder has completed the 100 percent step (at that step the treatment may be the default variation, and the
  code default stays off), and a flag with no entry in both files are refused with exit 1 and the key named (FR-27)
- **Given** an experiment block, **When** `check` runs, **Then** a block holding id, hypothesis, owner, primary metric, guardrail metrics, variants, control, start date, max duration, min sample size and kill rule exits 0, each missing field exits 1 naming it, and an experiment whose default variation is not its control exits 1 (FR-27, FR-40)
- **Given** a file that carries `ignoreWarnings`, `skipChecklist` or a key outside the flag schema, **When** `check` runs, **Then** each exits 1 as a blocker (FR-27)
- **Given** the module and its test, **When** the test runs with a socket guard and with the child-environment secrets set, **Then** the module opens no connection, reads no credential and prints none (NFR-4, NFR-13)
- **Given** `tests/test_flag_files.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/flag_files.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/flag_files.py`, `tests/test_flag_files.py`, `tests/fixtures/flags/`

**Traces:** FR-27, FR-34, FR-40, NFR-2, NFR-4, NFR-13

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_flag_files.py`

**Depends on:** 1.4, 1.5, 2.1

### Story 2.9: Hosting scope check and generated policy

As a security reviewer,
I want a check that limits the hosting layer to the allowed providers,
So that no cloud-managed Kubernetes, registry, queue, secret or database resource slips into a Pulumi preview.

**Acceptance Criteria:**

- **Given** Pulumi preview JSON fixtures with `aws:ecr/repository:Repository`, `aws:eks/cluster:Cluster`, `aws:sqs/queue:Queue`, `aws:secretsmanager/secret:Secret`, `aws:ecs/cluster:Cluster`, `aws:elasticache/cluster:Cluster` and `aws:cloudfront/distribution:Distribution`, **When** `hosting_scope.py check` runs, **Then** each exits 1 with a blocking finding naming the type (FR-31)
- **Given** fixtures with `contabo:` instance and object-storage types, `cloudflare:` tunnel, DNS record and R2 bucket types, `github:` repository and ruleset types, `random:`, `tls:` and `command:` types, **When** it runs, **Then** each exits 0 (FR-31)
- **Given** `policy/hosting-allowlist.json`, **When** `generate-rego` runs, **Then** `policy/hosting-scope.rego` equals the output and a test fails when the committed file is stale (FR-31)
- **Given** `tests/test_hosting_scope.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/hosting_scope.py` is 100% and every test passes (NFR-2)
- **Given** previews with `aws:ses/emailIdentity:EmailIdentity`, `aws:iam/user:User`, `aws:s3/bucket:Bucket` and `aws:kms/key:Key` and one with `cloudflare:index/record:Record` for SPF, DKIM and DMARC, **When** `hosting_scope.py check` runs, **Then** each `aws:` type exits 1 naming the type and the Cloudflare record exits 0 (FR-31)
- **Given** a preview with a disallowed type and a profile `hosting_scope.extra_allow` entry that carries `prefix`, `approved_by` and `approval_ref` for that type, **When** `check` runs, **Then** the covered type exits 0 and a second disallowed type of another prefix still exits 1; an entry without an approval field is ignored and the type exits 1 (FR-31)
- **Given** a preview whose resources of a disallowed type are all `same` steps, a second preview that creates one, a converged-stack preview run with `--expect-no-changes` and a drifted one, **When** `check` evaluates them, **Then** the all-`same` and the converged previews exit 0, and the creating and the drifted ones exit 1, the drifted one naming the changed resource (FR-31, NFR-21)
- **Given** `hosting_scope.py fetch --repo R --sha S --profile F --out DIR` and a fake `gh` that serves `repos/R/actions/artifacts?name=<key>` with an artifact of the head SHA, **When** it runs, **Then** it issues GET requests only, downloads `/zip`, unpacks the preview JSON into `DIR` with `zipfile`, and exits 0 (FR-31)
- **Given** a fake `gh` with no artifact of that name, one artifact of another SHA (stale), and a zip with an entry named `../escape.json` or an absolute path, **When** `fetch` runs, **Then** the first two record `not run (preview artifact missing)` and unpack nothing (for a change inside `scale.hosting_globs` this makes G7 `not run (preview artifact missing)` and ends the run `ESCALATED`),
  the zip writes nothing
  outside `DIR`, and each exits 1 (FR-31)

**Files:** `scripts/hosting_scope.py`, `policy/hosting-allowlist.json`, `policy/hosting-scope.rego`, `tests/test_hosting_scope.py`, `tests/fixtures/pulumi-previews/`

**Traces:** FR-31, NFR-2, NFR-21

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/hosting_scope.py check plugins/devops-sdlc/tests/fixtures/pulumi-previews/allowed`

**Depends on:** 1.5, 1.16

### Story 2.10: Migration lint: expand, migrate, contract and N/N-1

As a rollout-safety reviewer,
I want a lint for database changes and contract tables,
So that a destructive statement in an expand release or a silent field removal is caught.

**Acceptance Criteria:**

- **Given** an expand file containing `DROP`, `RENAME`, or `NOT NULL` without a default, **When** `migration_lint.py check D --release N` runs, **Then** each exits 1 with a blocking finding naming the statement (FR-29)
- **Given** a contract file in the same release as its expand, **When** it runs, **Then** it exits 1; a contract file in a later release with the release number recorded exits 0 (FR-29)
- **Given** an N/N-1 contract table where a removed field has no deprecation row, **When** it runs, **Then** it exits 1 naming the field (FR-29)
- **Given** PostgreSQL-mode fixtures for a CloudNativePG table change, an index change and a PgBouncer transaction-mode session statement, **When** it runs, **Then** an index build without `CONCURRENTLY`, and a session-level statement that transaction-mode pooling breaks, are flagged and a compliant one passes (FR-29)
- **Given** `tests/test_migration_lint.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/migration_lint.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/migration_lint.py`, `tests/test_migration_lint.py`, `tests/fixtures/migrations/`

**Traces:** FR-29, NFR-2

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_migration_lint.py`

**Depends on:** none

### Story 2.11: Flag-file ladder and kill-shape checks

As a release engineer,
I want `flag_files.py` to check the exposure ladder and the kill shape offline,
So that no flag pull request skips a ladder step or leaves a variant live after a kill.

**Acceptance Criteria:**

- **Given** `flag_files.py ladder --base BASE.yaml --head HEAD.yaml --flag K --rules RULES.yml --pr-body BODY.md` over a flag whose rule moves from 1 percent to 5 percent, **When** it runs, **Then** it exits 0; a move from 1 percent to 25 percent, two steps in one pull request, a step backwards that is not a kill, and a step after `qa-cohort` without a soak note in `BODY.md`,
  and the same step with a missing or empty `BODY.md` (reason `missing soak note`), each
  exit 1 with a named reason (FR-27, FR-34)
- **Given** `flag_files.py kill-shape FILE`, **When** the default is the control variant, every non-control percentage is 0, every rule serving a non-control variation is set to control and no `scheduledRollout` or `progressiveRollout` step remains, **Then** it exits 0; a default that is not the control, a non-zero percentage, a rule still serving a variant and a leftover
  rollout step each exit 1 with the rule named (FR-27)
- **Given** a named forced-variant QA rule, **When** `kill-shape` runs on a test file and on a prod file, **Then** the rule is accepted in test and refused in prod (FR-27)
- **Given** the `50-ab` step, **When** `ladder` runs, **Then** it requires one experiment block with two variants, weights 50 and 50 and a tracking key equal to the flag key; `100` requires the treatment as default, and `kill` requires the kill shape (FR-27, FR-40)
- **Given** the profile `rollout.business_guardrails` entries (a conversion rate with comparator `min`, a payment-failure ratio with comparator `max`) and an experiment block that lists guardrail metrics, **When** `ladder` runs, **Then** each profile guardrail name must appear in the block's guardrail metrics, a missing one exits 1, and with an empty list the output carries the
  degrade note `no business guardrails declared` (FR-27, FR-34)
- **Given** the rules of this story added to `tests/test_flag_files.py`, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/flag_files.py` stays 100% and every test passes (NFR-2)

**Files:** `scripts/flag_files.py`, `tests/test_flag_files.py`, `tests/fixtures/flags/`

**Traces:** FR-27, FR-34, FR-40, NFR-2

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_flag_files.py`

**Depends on:** 2.7, 2.8, 1.16

## Epic 3: Kubernetes QA gates (additive)

The QA gate runner: ordered static gates, ephemeral k3d runtime gates, the Rollout analysis dry-run engine, the verdict and fix-story rows, the fixture charts and policies, and the CI job that runs the real tools over them. The runner is additive, so the plugin is releasable after this epic.

### Story 3.1: Static gate runner

As a QA engineer,
I want `qa_gates.py static` to run gates G1 to G8 in order through make targets,
So that every static check is recorded as passed, failed or not run with a closed reason.

**Acceptance Criteria:**

- **Given** a profile with all static `make.*` keys and fake tools that succeed, **When** `qa_gates.py static` runs, **Then** gates run in the order G1 to G8 through `devops_k8s.py exec`, each recorded `passed` in a ledger row (FR-19)
- **Given** a fake tool that fails, one that is missing, one that times out, and a `null` mapping, **When** the runner executes, **Then** the outcomes are `failed`, `not run (tool missing)`, `not run (timeout)` and `not run (capability absent)`; none is ever `passed` (FR-19, NFR-18)
- **Given** a failing G3, **When** the runner continues, **Then** G4 to G8 still run and all findings are reported together, and the exit code is 1 (FR-19)
- **Given** a reason outside the closed set, **When** a row is written, **Then** the runner raises instead of writing it (NFR-18)
- **Given** `tests/test_qa_gates.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/qa_gates.py` is 100% and every test passes (NFR-2)
- **Given** a profile with `make.pulumi_validate` set, **When** `qa_gates.py static` runs, **Then** G7 runs `pulumi_validate` through `devops_k8s.py exec` together with conftest on the fetched preview directory, for a change outside `scale.hosting_globs` the `G7-pulumi` sub-row is `not run (no hosting layer)` and G7 is decided by conftest alone (it can be `passed`); for a
  change inside them a `null` key or a missing artifact makes G7 `not run` (`preview artifact missing` or `capability absent`), and the run ends `ESCALATED` (FR-19)
- **Given** `qa_gates.py static --scope deploy` and a fake rendered environment, **When** it runs, **Then** only G1, G2, G3, G4 and G8 (`--env <env> --compare local test prod`, plus `lint-deploy-diff` with the opener derived from the PR author and `flag_files.py check` on the flag files) run, the commit status `devops-sdlc/static-gates` is posted on the head, and R1 to R4 are
  not run (FR-19, FR-21)

**Files:** `scripts/qa_gates.py`, `tests/test_qa_gates.py`

**Traces:** FR-19, FR-21, NFR-2, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_qa_gates.py`

**Depends on:** 2.6, 1.5

### Story 3.2: Good and bad fixture charts with expected gate outcomes

As a plugin maintainer,
I want fixture charts that fail exactly the gate they are meant to fail,
So that the gate order and the fail-closed rule are proven on data.

**Acceptance Criteria:**

- **Given** a good fixture chart with its rendered output for local, test and prod, **When** the static runner and `lint-manifests` run with recorded tool outputs, **Then** every gate is `passed` (FR-19, FR-28)
- **Given** bad fixtures: one replica, missing PDB, missing probe, unsigned or tag-only image reference, a plain `Secret` with data, **When** each is run, **Then** each fails the expected gate, named in `tests/fixtures/charts/expected.json`, and no other gate flips to passed (FR-19, FR-30, NFR-15)
- **Given** a bad fixture, **When** the runner reports, **Then** a gate that cannot run is `not run` with a reason, never `passed` (NFR-18)
- **Given** a good fixture rendered for local with a `k3d-registry.localhost:5000` tag image and a development Secret, and the same chart rendered for test and prod with GHCR digests, **When** G8 runs per environment, **Then** local, test and prod all pass, and a bad fixture with the local image in the test set fails G8 naming the rule (FR-30, NFR-11)

**Files:** `tests/fixtures/charts/`, `tests/test_qa_gates.py`

**Traces:** FR-19, FR-28, FR-30, NFR-11, NFR-15, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_qa_gates.py`

**Depends on:** 2.3, 3.1

### Story 3.3: Policy, rules and Pulumi preview fixtures for the real tools

As a plugin maintainer,
I want `ClusterImagePolicy` and ValidatingAdmissionPolicy manifests, vmalert rules and Pulumi preview JSON fixtures with tests,
So that the real policy test target, `promtool` and `conftest` can be run over known inputs.

**Acceptance Criteria:**

- **Given** `ClusterImagePolicy` and ValidatingAdmissionPolicy fixtures with policy-test cases, **When** the fixtures are listed by the unit test, **Then** each policy has a pass and a fail case and none uses a Kyverno kind (FR-19, FR-30)
- **Given** a recording-rule file with `service:http_error_ratio:rate5m`, `service:http_server_request_duration_seconds:p95_5m` and `service:container_restarts:increase15m` and a rule test for each, and a bad file with a per-user label, **When** the rule fixtures are inspected, **Then** the good file defines the three standard recording rules, each with a passing
  `promtool test rules` case, the bad file is marked as expected to fail `promtool` (FR-32, FR-19)
- **Given** the Pulumi preview JSON fixtures of Story 2.9, **When** conftest fixtures are listed, **Then** the generated rego is referenced by the `make.conftest` fixture target, the allowed and disallowed sets are tagged, and a converged-stack fixture that a second `pulumi preview --expect-no-changes` run reports without changes is present (FR-31, NFR-21)

**Files:** `tests/fixtures/policies/`, `tests/fixtures/promtool/`, `tests/test_qa_gates.py`

**Traces:** FR-19, FR-30, FR-31, FR-32, NFR-21

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_qa_gates.py`

**Depends on:** 2.9, 3.2

### Story 3.4: Ephemeral k3d runtime orchestration with guaranteed cleanup

As a QA engineer,
I want `qa_gates.py runtime` to run R1 to R4 and RS with cleanup on every path,
So that a failed run leaves no cluster, container or volume behind.

**Acceptance Criteria:**

- **Given** fake make targets for `k3d_up`, `deploy_local`, `rollout_dryrun`, `shadow_e2e`, `stack_test`, `k3d_down`, **When** `runtime` runs, **Then** R1, R2, RS, R3 execute in order and R4 always runs last, and RS runs before the R1 cluster is deleted (FR-20, FR-40)
- **Given** a failure in R1, an exception in R2 and a SIGTERM during R3, **When** each is injected, **Then** R4 still runs, the R1 cluster `qa-<run>-a` is deleted at the RS boundary (also when RS is skipped as `not applicable` at S1 = 0) and before R3 starts, R3 owns and deletes `qa-<run>-stack`, and a follow-up listing of clusters, containers, networks and volumes labelled
  `vilna.io/qa-run=<run>` is empty for both (FR-20, NFR-19)
- **Given** a host without a container engine, **When** `runtime` runs, **Then** R1 to R3 and RS are `not run (no container engine)` and the exit code is 1 so the run ends `ESCALATED` (FR-20, NFR-18)
- **Given** stage budgets of 20, 15 and 30 minutes and a call above 600 seconds, **When** the runner schedules calls, **Then** each runs in the background with a log under `target/do-sdlc/logs/` and is polled every 30 seconds at most; a budget overrun is `not run (timeout)` (NFR-7)
- **Given** `tests/test_qa_gates.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/qa_gates.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/qa_gates.py`, `tests/test_qa_gates.py`

**Traces:** FR-20, FR-40, NFR-2, NFR-7, NFR-18, NFR-19

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_qa_gates.py`

**Depends on:** 3.1, 3.3

### Story 3.5: Rollout analysis dry-run reference engine

As a release engineer,
I want `analysis_dryrun.py` to prove an AnalysisTemplate aborts on bad traffic,
So that automatic rollback is tested before any real canary.

**Acceptance Criteria:**

- **Given** a fake cluster interface and the three cases `good`, `bad`, `nodata`, **When** `analysis_dryrun.py --cases good,bad,nodata` runs, **Then** it deploys a fixture probe with the standard metric names and a controllable error ratio, creates an AnalysisRun and prints the last-line JSON
  `{"command": "rollout-dryrun", "status": "ok", "cases": {"good": "Successful", "bad": "Failed", "nodata": "Inconclusive"}}` (FR-20, FR-28)
- **Given** a `bad` case whose AnalysisRun succeeds, or a `nodata` case that succeeds, **When** the engine runs, **Then** `status` is `failed`, the exit code is 1 and the case is named (FR-20, NFR-18)
- **Given** the bad case, **When** it ends, **Then** the probe Rollout shows abort and the stable revision unchanged (FR-20, FR-28)
- **Given** the engine against a non-local context, **When** it starts, **Then** it refuses through the allowlist (NFR-8)
- **Given** `tests/test_analysis_dryrun.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/analysis_dryrun.py` is 100% and every test passes (NFR-2)

**Files:** `scripts/analysis_dryrun.py`, `tests/test_analysis_dryrun.py`

**Traces:** FR-20, FR-28, NFR-2, NFR-8, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_analysis_dryrun.py`

**Depends on:** 2.5, 2.1

### Story 3.6: QA verdict, last-line checks and fix-story rows

As the team lead,
I want `qa_gates.py report` to turn gate rows into a verdict and fix-story rows,
So that a QA failure re-enters implement with a precise story.

**Acceptance Criteria:**

- **Given** a QA ledger with every row `passed`, **When** `report` runs, **Then** the verdict is `PASS` and the evidence table lists one row per gate (FR-20, FR-19)
- **Given** a ledger with FAIL rows, **When** `report` runs, **Then** the verdict is `FAIL` and a `### Story <E>.<k>: Fix QA findings <n>` block is printed with one **Given**/**When**/**Then** line per row and the correct next story number (FR-20)
- **Given** `report --append <epics.md>` on a FAIL ledger and a copy of an epics file, **When** it runs, **Then** the block is appended once at the end of the file with the next story number, a second run with the same rows appends nothing and exits 0 with `already present`, a PASS verdict appends nothing, a missing or unwritable file exits 2 with the file untouched, and
  `report` without `--append` only prints; this script is the only writer of the fix story, because `do-sdlc-qa` and `do-sdlc` have no `Write` or `Edit` (FR-2, FR-20, NFR-20)
- **Given** a `make stack-test` output whose last line is not valid JSON, or has `status` other than `ok`, **When** it is checked, **Then** R3 is `failed` (FR-20, NFR-18)
- **Given** `tests/test_qa_gates.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/qa_gates.py` is 100% and every test passes (NFR-2)
- **Given** a change that touches no service directory (S1 = 0) and every other gate `passed`, **When** the verdict is computed, **Then** RS is recorded `not run (not applicable)` and the verdict is `PASS` (also when a valid R3 bootstrap waiver applies at the same time), while with `S1 >= 1` and a null `shadow_e2e` key the verdict is not `PASS` and the run ends `ESCALATED` (FR-20, NFR-18)
- **Given** a valid bootstrap waiver (FR-39) and every other gate `passed`, **When** the verdict is computed, **Then** R3 is recorded `not run (not applicable: bootstrap, stack not yet available)`, the verdict is `PASS`, the waiver line is added to the degrade notes and R1, R2, RS and R4 are still required, an `RS` that is `failed` or `not run` for any reason other than
  `not applicable` at S1 = 0 giving `FAIL` even under the waiver; with an invalid waiver the verdict is `FAIL` and the run
  `ESCALATED` (FR-39, NFR-18)

**Files:** `scripts/qa_gates.py`, `tests/test_qa_gates.py`

**Traces:** FR-2, FR-19, FR-20, FR-39, NFR-2, NFR-18, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_qa_gates.py`

**Depends on:** 3.4, 3.5, 1.16

### Story 3.7: Fixtures workflow: real tools and k3d smoke

As a plugin maintainer,
I want a CI workflow that runs the real tools over the fixtures,
So that the fixture expectations are checked against helm, kubeconform, kube-linter, the policy test target, conftest, trivy, promtool and k3d.

**Acceptance Criteria:**

- **Given** `.github/workflows/devops-k8s-fixtures.yml`, **When** it runs on a pull request, **Then** it installs the tools at versions pinned by exact version, runs each tool over the good and bad fixture charts and policies, and fails when an outcome differs from `expected.json` (FR-19, NFR-15)
- **Given** a k3d smoke job on a 4 vCPU runner, **When** it runs, **Then** it creates a cluster, deploys the fixture chart, runs the dry-run engine and deletes the cluster, leaving none (checked by a listing step) (NFR-19, FR-20)
- **Given** the workflow file, **When** the workflow lint runs, **Then** actions are pinned by commit SHA, `permissions` is `contents: read`, and no secret is used (NFR-1)

**Files:** `repo/.github/workflows/devops-k8s-fixtures.yml`

**Traces:** FR-19, FR-20, NFR-1, NFR-15, NFR-19

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python -c 'import yaml; yaml.safe_load(open(".github/workflows/devops-k8s-fixtures.yml"))'`

**Depends on:** 3.3, 3.5

## Epic 4: New skills (additive)

The ten new skills (`platform-contract`, `helm-chart-conventions`, `k8s-static-gates`, `k8s-qa`, `progressive-delivery`, `feature-flags`, `zero-downtime-database`, `gitops-promotion`, `supply-chain`, `local-stack`). They reference only scripts that exist after Epics 1 to 3, carry new names and change no existing skill, command or agent, so Epic 4 is purely additive and the
plugin is releasable (0.1.x) after it. The ten retained or adapted skills and the two guides are rewritten in Epic 5 (Stories 5.1 to 5.4), because the 0.1.0 commands load them. The four skills that disappear (`infrastructure-quality`, `delivery-and-rollback`, `state-migration` and `terraform-terraspace`, which has no subject left) stay until Epic 7 and stay in the manifest of
Story 1.14 as retiring components, and the two guides stay unchanged until Story 5.4, so the retained suites accept the new skills without a guide edit and the plugin remains consistent at each release point.

### Story 4.1: Skills `platform-contract` and `helm-chart-conventions`

As a platform engineer,
I want two skills that state the contract and the chart baseline,
So that agents build charts that pass the contract checks the first time.

**Acceptance Criteria:**

- **Given** `skills/platform-contract/SKILL.md`, **When** it is read, **Then** its description begins `Use when`, and it states the stack commands, names, labels, metrics, logs, flag key rule, ladder and `contract_check.py` usage (FR-24, FR-33)
- **Given** `skills/helm-chart-conventions/SKILL.md`, **When** it is read, **Then** it requires the library chart `vilna-service`, 2 replicas, PDB, probes, `preStop` with a longer grace, topology spread, HPA, ServiceMonitor, NetworkPolicy and canary `maxUnavailable: 0` (FR-28, FR-33)
- **Given** both skills, **When** the lint runs, **Then** folder, frontmatter `name` and H1 agree and no denylisted name appears (FR-33, NFR-16)
- **Given** the two new skill folders and the retained suites of Stories 1.14 and 1.17, **When** the V1 gate runs, **Then** every retained suite passes without being edited, because `tests/component_manifest.json` declares both skills as additions of epic 4 (FR-35, FR-33)

**Files:** `skills/platform-contract/SKILL.md`, `skills/helm-chart-conventions/SKILL.md`

**Traces:** FR-24, FR-28, FR-33, FR-35, NFR-16

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 1.14, 1.15, 2.2

### Story 4.2: Skills `k8s-static-gates` and `k8s-qa`

As a QA engineer,
I want skills for the static gates and the black-box QA protocol,
So that QA follows the catalog and records outcomes the same way every time.

**Acceptance Criteria:**

- **Given** `skills/k8s-static-gates/SKILL.md`, **When** it is read, **Then** it lists G1 to G8 in order with their make keys, the closed `not run` reasons and a Pulumi-gates subsection (offline `make.pulumi_validate`, the CI preview artifact checked by `hosting_scope.py check`, and the second-run `--expect-no-changes` result from that artifact) (FR-19, FR-33)
- **Given** `skills/k8s-qa/SKILL.md`, **When** it is read, **Then** it lists R1 to R4 and RS, the dry-run cases, the no-engine escalation, the cleanup rule and the verdict table (FR-20, FR-33)
- **Given** both skills, **When** they are tested, **Then** the statements above are asserted by a test class of `tests/test_prompt_contracts.py` that this story owns (the file is edited in the chain 1.14, 4.2, 6.2, 6.7 of A6) (FR-33)
- **Given** `tests/test_release_points.py` and fixture repositories in git, **When** a skill that existed at the base ref is changed or deleted while a command or agent file unchanged since the base still names it, or a command names a skill that does not exist, **Then** the test fails naming the file and the skill; with `RELEASE_POINT=1`, `RELEASE_EPIC=4` and `RELEASE_BASE`
  (default the tag `devops-sdlc-v0.1.0`) it also requires every manifest component of epic 4 or earlier (`tests/component_state.py`, Story 1.14), runs on the real tree and passes at the end of Epic 4 (the additive set), so the 0.1.x release leaves no 0.1.0 command referencing changed skill content; when the tag is missing the base falls back to commit `41858fd` and, when
  neither resolves, the test fails closed instead of skipping (A10, ADR-25, FR-33)

**Integration note (delta bundle, IR-82):** `test_release_points.py` accepts `RELEASE_EPIC=8`. Story 8.53 edits the file; this story only carries this note.

**Files:** `skills/k8s-static-gates/SKILL.md`, `skills/k8s-qa/SKILL.md`, `tests/test_release_points.py`, `tests/test_prompt_contracts.py`

**Traces:** FR-19, FR-20, FR-33

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 1.14, 1.17, 3.6

### Story 4.3: Skills `progressive-delivery` and `feature-flags`

As a release engineer,
I want skills for canary delivery and flag-gated exposure,
So that infrastructure ships by canary and features ship by the ladder.

**Acceptance Criteria:**

- **Given** `skills/progressive-delivery/SKILL.md`, **When** it is read, **Then** it describes the GitOps PR, Rollouts canary, the three AnalysisTemplates with a minimum-traffic condition, automatic rollback and the flag kill switch (FR-28, FR-33)
- **Given** `skills/feature-flags/SKILL.md`, **When** it is read, **Then** it states flags are created disabled in every environment, the key rule, fail-closed evaluation, OpenFeature, the ladder with soak and guardrails, rollback to 0%, one instance per environment, the scoped key, `202` and `gates` as blockers (FR-27, FR-33)
- **Given** the strings `ignoreWarnings` and `skipChecklist` in every skill, **When** they are searched, **Then** they occur only on prohibition lines (FR-27)
- **Given** `skills/progressive-delivery/SKILL.md`, **When** it is read, **Then** it states the infrastructure staging rule: platform add-ons (Argo CD, Argo Rollouts, the policy-controller, the edge controller, cert-manager, Sealed Secrets, the observability charts, the flag service) are pinned one per pull request in `platform/versions.yaml`, go to test first and reach prod
  only in a later pull request after the add-on and every consumer Rollout analysis are green in test; a `vilna-service` library chart change is adopted by one consumer service first; a hosting-layer change is applied by the hosting pipeline in CI after a human approval in `infra-rehearsal` or `infra-main`, never by an agent (FR-28)
- **Given** `skills/feature-flags/SKILL.md`, **When** it is read, **Then** it states that `flag_files.py` checks the key rules, the default-off rule, the experiment block, the ladder and the kill shape offline, that the guardrails are vmalert queries and the kill is a pull request opened by `flag-kill.yml` and merged by the org GitHub App (never dispatched by the agent), and
  that the `50-ab` step is an experiment block with control and treatment variants and a tracking key (FR-27)

**Files:** `skills/progressive-delivery/SKILL.md`, `skills/feature-flags/SKILL.md`

**Traces:** FR-27, FR-28, FR-33, FR-40

**Verification:** V1 to V8 of the verification kit, plus `grep -rn 'ignoreWarnings\|skipChecklist' plugins/devops-sdlc/skills`

**Depends on:** 2.8, 2.11, 3.5

### Story 4.4: Skills `zero-downtime-database` and `gitops-promotion`, GitOps write-path document

As a rollout-safety reviewer,
I want skills for schema changes and for the only write path to test and prod,
So that destructive changes ship late and clusters change only through git.

**Acceptance Criteria:**

- **Given** `skills/zero-downtime-database/SKILL.md`, **When** it is read, **Then** it defines expand as a PreSync hook Job, migrate as idempotent and resumable, contract in a later release with the release number, N/N-1 contract tests against the previous image, Kafka rebalance tolerance and a PostgreSQL mode (FR-29, FR-33)
- **Given** `skills/zero-downtime-database/SKILL.md`, **When** it is read, **Then** it states that `migration_lint.py` allows `ALTER COLUMN ... DROP DEFAULT` and `DROP NOT NULL` in an expand file, blocks every other `DROP`, and lets a contract file name an expand file from an earlier release by its release number in the `-- expands:` header (FR-29)
- **Given** `skills/gitops-promotion/SKILL.md` and `docs/gitops-write-path.md`, **When** they are read, **Then** they state the release pull request that only the org GitHub App writes and merges, `deploy/prod` fast-forwarded only by the org App after soak and green e2e, read-only kubeconfig verification, local k3d writable, promotion by release pull request, and that direct
  cluster mutation is forbidden (FR-26, FR-33)
- **Given** `docs/preview-authorization.md`, **When** the story ends, **Then** it is still present (retired in Story 7.1) and `docs/gitops-write-path.md` links to nothing removed (FR-26)
- **Given** `skills/gitops-promotion/SKILL.md`, **When** it is read, **Then** it states one owner per pull request kind (service repositories publish the signed chart and the org App opens and merges the release pull request; the agent opens only service, values, flag-file and add-on-pin pull requests and never touches the release file), that every agent-opened platform pull
  request carries the FR/NFR gate and the static gates as required checks, that the agent does not wait for the service PR merge and a hand-off with the release pending is a `SUCCESS` with a degrade note, the infrastructure staging rule, and embeds in the skill text a workflow template for the two required checks (FR-21, FR-26, FR-28)

**Files:** `skills/zero-downtime-database/SKILL.md`, `skills/gitops-promotion/SKILL.md`, `docs/gitops-write-path.md`

**Traces:** FR-21, FR-26, FR-28, FR-29, FR-33

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 2.6, 2.10

### Story 4.5: Skills `supply-chain` and `local-stack`

As a platform engineer,
I want skills for signed images and the local stack,
So that no unsigned or tag-only image and no divergent local setup.

**Acceptance Criteria:**

- **Given** `skills/supply-chain/SKILL.md`, **When** it is read, **Then** it requires GHCR by digest, dual cosign signing (keyless via GitHub OIDC and key), SBOM and provenance, a `ClusterImagePolicy` (warn in P1, enforce from P2), Sealed Secrets with a bring-your-own key held off-cluster, and names a non-GHCR reference, a tag-only image and a plain Secret as blocking (FR-30, FR-33)
- **Given** `skills/local-stack/SKILL.md`, **When** it is read, **Then** it describes k3d with a local registry, Tilt using the same charts and `values-local.yaml`, the four `stack-*` targets with exit codes 0 to 3, host and container modes, and the slim observability profile (FR-25, FR-33)
- **Given** `skills/local-stack/SKILL.md`, **When** it is read, **Then** it states that `make stack-test` is a required gate in the repositories this plugin governs, that the php, rust and react sibling plugins adopt it as a required gate in org phase P3 or, at the latest, when the team lead plugin exists, and that PRs in their repositories are outside this plugin's control
  until then (FR-20, FR-25)

**Files:** `skills/supply-chain/SKILL.md`, `skills/local-stack/SKILL.md`

**Traces:** FR-20, FR-25, FR-30, FR-33

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 2.3, 2.4

## Epic 5: Skill cutover, agents and stage commands (flow cutover)

The cutover epic. Stories 5.1 to 5.4 rewrite the ten retained or adapted skills and the two guides that the 0.1.0 commands and agents load; Stories 5.5 to 5.18 swap the agent roster and the eight commands to the Kubernetes flow, ending with the team lead. Mid-epic states mix old and new prompts and skills (the retained suites tolerate them through Story 1.14: a rewritten
component is exempt from the 0.1.0 contract strings until Story 6.2, a new one must be in the manifest), so only the end of this epic is a release point (A2, ADR-25); at that point the new flow is complete and the old agents and skills remain on disk unused until Epic 7. The epic starts only after every story of Epics 1 to 4 is done.

### Story 5.1: Adapt `security-iam` and `python-pulumi`

As a security reviewer,
I want the hosting-layer and security skills narrowed to the new scope,
So that no hosting resource outside the allowed providers is proposed and Pulumi (Python) is the only engine.

**Acceptance Criteria:**

- **Given** `skills/security-iam/SKILL.md` and `skills/python-pulumi/SKILL.md`, **When** they are read, **Then** they state the hosting scope (Contabo through the Terraform bridge, Cloudflare, GitHub, `random`, `tls`, `command`, and no AWS type at all; the mail relay of org ADR-50 needs only Cloudflare records and a sealed secret), list `aws:ecr/*`, `aws:eks/*`, `aws:sqs/*`,
  `aws:secretsmanager/*`,
  `aws:ecs/*`, `aws:elasticache/*` and `aws:cloudfront/*` as blocking `SEC-n` findings, and name the protected `hosting_scope.extra_allow` entry as the only exception path (FR-31)
- **Given** `skills/security-iam/SKILL.md`, **When** it is read, **Then** it covers RBAC, NetworkPolicy, Pod Security Standards, admission policy, image signatures, secrets and ingress (FR-31, FR-23)
- **Given** `skills/python-pulumi/SKILL.md`, **When** it is read, **Then** it states that Pulumi (Python) is the only engine, states that the agent holds no Pulumi Cloud or provider credential (org ADR-49), that offline validation through `make.pulumi_validate` (credential-free, no `pulumi` CLI) and fetching the CI preview artifact with `hosting_scope.py fetch` are the only
  agent operations, that, in platform-repository CI, the PR-head `pulumi preview` runs only in the GitHub environment `infra-preview` after a maintainer approves it (a required reviewer the agent identity can never satisfy); the post-merge preview and the second `--expect-no-changes` run happen only in `infra-rehearsal` or `infra-main`, requires state in Pulumi Cloud Free, and
  does not mention Terraform or Terraspace as an engine (FR-12, NFR-21)
- **Given** this story rewrites skill or guide content that 0.1.0 commands or agents load, **When** it is scheduled and committed, **Then** it is part of Epic 5 (the cutover), starts only after Epics 1 to 4 are done and is not released before the end of Epic 5;
  `RELEASE_POINT=1 RELEASE_EPIC=5 "$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_release_points.py` is run at the end of Epic 5 (ADR-25, FR-33)
- **Given** `skills/python-pulumi/SKILL.md`, **When** it is read, **Then** it states that the PR-head preview job runs in the GitHub environment `infra-preview` with a required maintainer reviewer, that the agent identity can never approve it, and that until it is approved G7 records `not run (preview artifact missing)` and the run ends `ESCALATED` (FR-12, FR-31, NFR-8)

**Files:** `skills/security-iam/SKILL.md`, `skills/python-pulumi/SKILL.md`

**Traces:** FR-12, FR-23, FR-31, FR-33, NFR-8, NFR-21

**Verification:** V1 to V8 of the verification kit, plus `grep -n 'Pulumi (Python) is the only' plugins/devops-sdlc/skills/python-pulumi/SKILL.md`

**Depends on:** 2.9, 1.17, 4.2, 8.53

### Story 5.2: Adapt `observability`, `incident-response`, `backup-recovery` and `drift-management`

As a on-call engineer,
I want the operational skills rewritten for the cluster and the read-only path,
So that incidents are handled through queries, the kill switch and a GitOps revert PR.

**Acceptance Criteria:**

- **Given** `skills/observability/SKILL.md`, **When** it is read, **Then** it requires VictoriaMetrics with vmalert, Alertmanager, VictoriaLogs with Vector and Perses dashboards from git, the standard metrics and JSON log fields, the three contract recording rules (error ratio, p95 latency, container restarts) unit-tested with `promtool test rules` and no user or request
  identifiers as labels (FR-32)
- **Given** `skills/incident-response/SKILL.md`, **When** it is read, **Then** it uses the read-only kubeconfig, `observe.py` queries, the flag kill pull request and the rollback workflow that the org GitHub App runs (never dispatched by the agent) and a GitOps revert PR, and prohibits direct kubectl writes (FR-34, FR-26)
- **Given** `skills/backup-recovery/SKILL.md` and `skills/drift-management/SKILL.md`, **When** they are read, **Then** backup covers the CloudNativePG pgBackRest backups in R2 and restore drills, and drift compares Argo CD OutOfSync state and the Pulumi drift result read from the CI preview artifact (FR-34)
- **Given** this story rewrites skill or guide content that 0.1.0 commands or agents load, **When** it is scheduled and committed, **Then** it is part of Epic 5 (the cutover), starts only after Epics 1 to 4 are done and is not released before the end of Epic 5;
  `RELEASE_POINT=1 RELEASE_EPIC=5 "$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_release_points.py` is run at the end of Epic 5 (ADR-25, FR-33)

**Files:** `skills/observability/SKILL.md`, `skills/incident-response/SKILL.md`, `skills/backup-recovery/SKILL.md`, `skills/drift-management/SKILL.md`

**Traces:** FR-26, FR-32, FR-33, FR-34

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 2.7, 2.8, 2.11, 4.2, 8.53

### Story 5.3: Adapt `cost-optimization`, `environment-lifecycle`, `evidence-and-coverage`, `bmad-autonomous-planning`

As a platform engineer,
I want the remaining skills moved to the k8s task families and the scale rule,
So that planning applies scale selection and the evidence rows match the new work.

**Acceptance Criteria:**

- **Given** `skills/cost-optimization/SKILL.md` and `skills/environment-lifecycle/SKILL.md`, **When** they are read, **Then** cost checks the 125 USD monthly cap with 20% VAT and adds requests, limits and replica counts, and lifecycle covers k3d and Tilt local, platform-repository onboarding and ephemeral namespaces (FR-34)
- **Given** `skills/evidence-and-coverage/SKILL.md`, **When** it is read, **Then** it defines row families for the k8s task families with the `observed`, `simulated`, `blocked` honesty rules unchanged (FR-34, FR-35)
- **Given** `skills/bmad-autonomous-planning/SKILL.md`, **When** it is read, **Then** it runs `scale_select.py`, requires the rollout, flag, migration and contract artifacts and a `## Constraints` section of at most 4,500 characters that starts with the commit convention and then the story verification rule (FR-6, FR-15)
- **Given** this story rewrites skill or guide content that 0.1.0 commands or agents load, **When** it is scheduled and committed, **Then** it is part of Epic 5 (the cutover), starts only after Epics 1 to 4 are done and is not released before the end of Epic 5;
  `RELEASE_POINT=1 RELEASE_EPIC=5 "$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_release_points.py` is run at the end of Epic 5 (ADR-25, FR-33)

**Files:** `skills/cost-optimization/SKILL.md`, `skills/environment-lifecycle/SKILL.md`, `skills/evidence-and-coverage/SKILL.md`, `skills/bmad-autonomous-planning/SKILL.md`

**Traces:** FR-6, FR-15, FR-33, FR-34, FR-35

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 1.11, 4.2, 8.53

### Story 5.4: Meta-guides: skill decision guide and AI agent guide

As a plugin maintainer,
I want both guides to list every skill with a triage rule,
So that review triage has one verdict per skill and no silent skips.

**Acceptance Criteria:**

- **Given** `skills/SKILL-DECISION-GUIDE.md`, **When** it is read, **Then** it lists the 31 target skills and the four retiring skills (`terraform-terraspace`, `state-migration`, `infrastructure-quality` and `delivery-and-rollback`, marked retiring until Story 7.1), 35 skill folders in all at this story (AM-43), each with a triage rule, and states `every verdict recorded, no silent
skips` (FR-33, FR-17)
- **Given** `skills/AI-AGENT-GUIDE.md`, **When** it is read, **Then** it describes the cycle and the flows for a code change, an API change and an architecture change in the k8s vocabulary and names only existing commands, agents, skills and scripts (FR-33, NFR-16)
- **Given** a test over the skills folder, **When** it runs, **Then** every skill folder appears in the decision guide, and because a guide now differs from the base ref both guide inventories of `test_prompt_contracts.py` switch from the unchanged 0.1.0 skills to the exact set of all skill folders (Story 1.14) (FR-33, NFR-16)
- **Given** `skills/AI-AGENT-GUIDE.md`, **When** it is parsed, **Then** it holds exactly one fenced reader block, which runs `"$TRUSTED_PYTHON" -I -`, takes the plugin root and the host-held `TRUST_HASHES_FILE` outside the checkout, requires the listed set to equal `.claude-plugin/plugin.json`, every `scripts/*.py` and every file of `contract/`, checks every hash before it
  returns any text, rejects symlinks and non-regular files, limits the total to 8,000,000 bytes and exits non-zero on a mismatch, an unlisted file, a missing listed file or a missing hash file; commands and agents link to the block and do not repeat it (ADR-36) (NFR-5, FR-33)
- **Given** `tests/test_source_reader.py`, **When** it is rebased on the block of the rewritten guide, **Then** it covers a matching tree, a changed module, an unlisted module, a missing listed file, a symlink, an oversize tree, a non-UTF-8 file and a missing hash file, and it still raises at import unless the guide holds exactly one reader block (FR-35, NFR-18)
- **Given** this story rewrites skill or guide content that 0.1.0 commands or agents load, **When** it is scheduled and committed, **Then** it is part of Epic 5 (the cutover), starts only after Epics 1 to 4 are done and is not released before the end of Epic 5;
  `RELEASE_POINT=1 RELEASE_EPIC=5 "$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_release_points.py` is run at the end of Epic 5 (ADR-25, FR-33)

**Integration note (delta bundle, IR-82):** the decision guide gains the rows of `component_catalog.py guide-rows`, one triage row for each companion skill and the MCP rows (the Argo CD row reads NOT APPLICABLE in core mode); the reader block lists the three new contract files (`component-catalog.yml`, `best-practices.yml`, `mcp-servers.yml`) and `THIRD_PARTY_NOTICES.md`, and
`tests/test_source_reader.py` gains a case for them (AM-58).

**Files:** `skills/SKILL-DECISION-GUIDE.md`, `skills/AI-AGENT-GUIDE.md`, `tests/test_source_reader.py`

**Traces:** FR-17, FR-33, FR-35, NFR-5, NFR-16, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 4.1, 4.2, 4.3, 4.4, 4.5, 5.1, 5.2, 5.3, 8.53

### Story 5.5: FR/NFR gate script for service pull requests and `fr-nfr-reviewer`

As a reviewer,
I want the mandatory BMAD FR/NFR gate as a tested script and an Opus read-only agent,
So that every service PR carries a status on its head SHA (the platform-repository runs follow in Story 5.6).

**Acceptance Criteria:**

- **Given** a fake `gh` and a fake review session reporting findings, **When** `fr_nfr_gate.py --pr N --repo R --bundle D --model M` runs, **Then** the commit status `BMAD FR/NFR Review Gate` is `failure`, a marker comment is posted and the last stdout line is `FR_NFR_NEW_FINDINGS: <n>` matching `^FR_NFR_NEW_FINDINGS: [0-9]+$` (FR-18)
- **Given** zero findings, **When** the script runs, **Then** the status is `success`, no comment is posted and the last line is `FR_NFR_NEW_FINDINGS: 0` (FR-18)
- **Given** a reviewer crash, a timeout or a missing bundle, **When** the script runs, **Then** the status is `failure` and the exit code is non-zero (fail closed) (FR-18, NFR-18)
- **Given** `agents/fr-nfr-reviewer.md`, **When** it is parsed, **Then** `model: opus`, `tools: Read, Glob, Grep`, finding ids `FRN-n` with a blocking flag, and `## Iteration discipline` with 5 (FR-22, FR-23, NFR-9)
- **Given** `tests/test_fr_nfr_gate.py` exists, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/fr_nfr_gate.py` is 100% and every test passes (NFR-2)
- **Given** a fake `agent_cli` that records its arguments and a profile with `models.review`, **When** `fr_nfr_gate.py` runs without `--model`, **Then** the session receives exactly the profile value (an Opus id), and `--model claude-sonnet-5-5` or a profile `models.review` of a Sonnet id is refused with exit 2 and the status `failure` (FR-18, NFR-9)
- **Given** `agents/fr-nfr-reviewer.md`, **When** its description is read, **Then** it is one sentence that begins `Use when` and names the reviewer role (FR-22)
- **Given** the retained suites of Stories 1.14 and 1.17, **When** the V1 gate runs after this story, **Then** they pass without being edited, because the rewritten `fr-nfr-reviewer` is classified `rewritten` (exempt from the 0.1.0 contract strings until Story 6.2) and the retiring agents are still present (FR-35, FR-22)

**Integration note (delta bundle, IR-82):** the FR/NFR gate adds the best-practice status line `best-practices: N applicable, N pass, N not applicable, 0 blocking fail`; `agents/fr-nfr-reviewer.md` gets one load line for the best-practice catalog (at most 400 bytes) and the rule-owner division of FR-78, and every agent file stays at most 8,500 bytes; `fr_nfr_gate.py` passes the
judge-snapshot argument or a selection document built by `component_catalog.py select` (IR-56, AM-67).

**Files:** `scripts/fr_nfr_gate.py`, `tests/test_fr_nfr_gate.py`, `agents/fr-nfr-reviewer.md`

**Traces:** FR-18, FR-22, FR-23, FR-35, NFR-2, NFR-9, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_fr_nfr_gate.py`

**Depends on:** 1.4, 1.8, 1.9, 1.5, 4.2, 8.53

### Story 5.6: FR/NFR gate script: platform-repository runs

As a reviewer,
I want the same gate to run on agent-opened platform-repository pull requests,
So that the write path toward test and prod carries the mandatory status.

**Acceptance Criteria:**

- **Given** an agent-opened platform-repository pull request whose body carries `Bundle: <path>`, **When** `fr_nfr_gate.py --repo <platform_repo> --pr N --bundle <path>` runs, **Then** it reviews the diff against that bundle, classifies the diff (`values`, `flags` or `addon-pin`), passes the kind to the review session and posts the status `BMAD FR/NFR Review Gate` on the pull
  request head, with the same last line as for any PR (FR-18, FR-21)
- **Given** a platform-repository pull request whose body has no `Bundle:` line, whose bundle path cannot be read, or whose bundle misses a required artifact, **When** the gate runs, **Then** it posts `failure`, exits non-zero and names the missing item, so no pull request is skipped or passed without a bundle (FR-18, NFR-18)
- **Given** a pull request authored by the org GitHub App (a release pull request or a kill pull request), **When** the gate is asked to run on it, **Then** it exits 0 with `not applicable: App-authored` and posts no status (FR-18, FR-21)
- **Given** a fake `agent_cli` that records its arguments and a platform-repository run without `--model`, **When** `fr_nfr_gate.py` runs, **Then** the session receives exactly the profile `models.review` value (an Opus id), a Sonnet id is refused with exit 2 and the status `failure` is posted on the pull request head (FR-18, FR-21, NFR-9)

**Integration note (delta bundle, IR-82):** the platform-repository run carries the same best-practice status line as Story 5.5, and `fr_nfr_gate.py` passes the judge-snapshot argument or a selection document built by `component_catalog.py select` (IR-56, AM-67).

**Files:** `scripts/fr_nfr_gate.py`, `tests/test_fr_nfr_gate.py`

**Traces:** FR-18, FR-21, NFR-2, NFR-9, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_fr_nfr_gate.py`

**Depends on:** 5.5

### Story 5.7: Reviewer agents: security, k8s quality, rollout safety

As a reviewer,
I want three Opus reviewer agents with the k8s lens rows,
So that blocking findings carry stable ids and the zero-downtime rules are checked.

**Acceptance Criteria:**

- **Given** `agents/security-reviewer.md`, `agents/k8s-quality-reviewer.md` and `agents/rollout-safety-reviewer.md`, **When** they are parsed, **Then** each has `model: opus`, no `Write` or `Edit`, ids `SEC-n`, `CQ-n`, `RS-n` and a blocking flag (FR-22, FR-23, NFR-9)
- **Given** the quality reviewer text, **When** it is read, **Then** it lists replicas, PDB, probes, `preStop` drain, grace, topology spread, `maxUnavailable: 0`, standard names, Rollout and flag naming, signed digest-pinned images (FR-17, FR-28)
- **Given** the rollout-safety text, **When** it is read, **Then** it covers default-off flags (a diff adding behavior without one is blocking), expand/migrate/contract ordering and the N/N-1 table (FR-17, FR-27, FR-29)
- **Given** the security text, **When** it is read, **Then** it covers RBAC, NetworkPolicy, Pod Security, admission policy, signatures, secrets, ingress and the hosting scope (`hosting_scope.py`) (FR-23, FR-31, FR-30)
- **Given** the rollout-safety and quality reviewer texts, **When** they are read, **Then** both carry the infrastructure staging rule as a blocking lens row (more than one add-on pin in one PR, an add-on or `vilna-service` chart change that targets test and prod in one PR, or a hosting-layer change without a reviewed preview and a human-run test update first) and the
  owner-principle rows (shadow e2e step for a user-facing change, experiment block for an A/B step, static-site budget) (FR-17, FR-28, FR-40)
- **Given** the retained suites of Stories 1.14 and 1.17, **When** the V1 gate runs after this story, **Then** they pass without being edited, because the two new agents are declared in `tests/component_manifest.json` and the rewritten `security-reviewer` is classified `rewritten` (FR-35, FR-22)

**Plan correction (wave W26 review, 5.7 AC6 and 5.8 AC5):** "pass without being edited" cannot hold for the real-tree tests while the Epic 5 agents land on disk, because `component_state.py check --epic N` (N below 5) reports each as "component of epic 5 on disk at epic N".
Like the Story 5.5 AC8 correction, the helper `only_rewritten_problems` of `tests/test_component_state.py` also accepts those lines while the cutover has started; the rules of `component_state.py` stay unchanged.

**Integration note (delta bundle, IR-82):** each of the three reviewer agents gets one load line for the best-practice catalog (at most 400 bytes; about 2,000 bytes with the line of `fr-nfr-reviewer`; every agent file at most 8,500 bytes) and applies the rules that FR-78 assigns to its area, so no finding is reported twice.

**Files:** `agents/security-reviewer.md`, `agents/k8s-quality-reviewer.md`, `agents/rollout-safety-reviewer.md`

**Traces:** FR-17, FR-22, FR-23, FR-27, FR-28, FR-29, FR-30, FR-31, FR-35, FR-40, NFR-9

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 5.4

### Story 5.8: Planner, implementer, QA tester and retained fixer agents

As a plugin maintainer,
I want the planner, implementer and fixer agents on Sonnet and the QA tester on Opus, with the new roles and profile keys,
So that planning, implementation and fixing follow the model routing rule and QA follows the review side of it.

**Acceptance Criteria:**

- **Given** `agents/platform-planner.md`, `agents/platform-implementer.md` and `agents/k8s-qa-tester.md`, **When** they are parsed, **Then** the planner and the implementer have `model: sonnet` and the tester has `model: opus`; the tester has no `Write` or `Edit`; the implementer implements approved stories only, never commits and uses only `make.*` targets (FR-22, FR-23, FR-16)
- **Given** `agents/ci-fixer.md` and `agents/pr-comment-resolver.md`, **When** they are parsed, **Then** they keep their 0.1.0 contracts, read the new profile keys and have `model: sonnet` (FR-23, NFR-9)
- **Given** the planner text, **When** it is read, **Then** it produces the bundle per scale plus the rollout, flag, migration and contract artifacts and the shadow e2e step of FR-40 (FR-15, FR-40)
- **Given** the five agent files, **When** their descriptions are read, **Then** each is one sentence that begins `Use when` and names the agent's role (FR-22)
- **Given** the retained suites of Stories 1.14 and 1.17, **When** the V1 gate runs after this story, **Then** they pass without being edited, because the three new agents are declared in the manifest and the rewritten `ci-fixer` and `pr-comment-resolver` are classified `rewritten` (FR-35, FR-22)

**Files:** `agents/platform-planner.md`, `agents/platform-implementer.md`, `agents/k8s-qa-tester.md`, `agents/ci-fixer.md`, `agents/pr-comment-resolver.md`

**Traces:** FR-15, FR-16, FR-22, FR-23, FR-35, FR-40, NFR-9

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 5.4

### Story 5.9: `do-sdlc-setup` command

As a repository maintainer,
I want one setup command that writes the profile, the governance block and the local permissions,
So that a repository is ready for the loop and never edited again by an agent.

**Acceptance Criteria:**

- **Given** a repository on its default branch, **When** `/do-sdlc-setup` runs, **Then** it discovers targets with `devops_k8s.py generate-profile`, writes `.claude/devops-sdlc.yml`, migrates a JSON profile reporting dropped values, runs `inject_governance.py`, and writes the permission allowlist and `permissions.deny` for the refused verbs to `.claude/settings.local.json`,
  never `.claude/settings.json` (FR-8, FR-9, FR-10, FR-26)
- **Given** a second run on an unchanged repository, **When** setup runs, **Then** exactly one profile, one governance block and no diff (FR-8, NFR-20, NFR-17)
- **Given** a feature branch, **When** setup is requested inside the loop, **Then** setup refuses; the file has the five H2s, `MAX_ITERATIONS=5` and the seven-field escalation block (FR-1)
- **Given** a repository with main or rehearsal contexts and a `platform_repo`, **When** `/do-sdlc-setup` runs, **Then** it runs `devops_k8s.py preflight` and records the result, and a failed preflight (a context with a write verb, or a governed-repository ruleset that allows a bypass actor other than the `org_app`) ends the run `ESCALATED` with `owner` the maintainer who
  administers the cluster or the repository (FR-26, FR-11, NFR-18)
- **Given** the retained suites of Stories 1.14 and 1.17, **When** the V1 gate runs after this story, **Then** they pass without being edited, because the rewritten command is classified `rewritten`, the guide inventories still compare the unchanged skills and the artifact total follows the manifest; the same holds for every later command story (FR-35, FR-1)
- **Given** `commands/do-sdlc-setup.md`, **When** it is parsed, **Then** it links to the single reader block of `skills/AI-AGENT-GUIDE.md` (extended by Story 5.4, on which this story depends, so the new modules are verified), runs the reader first and skips only `validate_profile.py` (setup writes the profile, so none exists yet), runs every helper as
  `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/<module>.py"` after that reader returned `VERIFIED`, and contains no bare `python3` outside a prohibition line (FR-1, NFR-5)
- **Given** `docs/profile-schema-v2.md` (Story 1.5) and the rewritten setup command, **When** this story ends, **Then** `docs/profile-schema.md` holds the v2 schema (the v2 file is moved over the 0.1.0 document with `git mv` and no longer exists under its own name), the setup command links `docs/profile-schema.md`, and no command, agent or skill calls the 0.1.0
  `devops.py discover` (FR-8, FR-9, NFR-16)

**Plan correction (wave W26 review, 5.9):** the setup command resolves `<owner/name>` from the origin remote or an argument and passes `--slug` to `generate-profile` (no placeholder `example/...` identity; BLOCKED when unresolved),
and runs `companion_check.py verify` before the preflight (a drifted companion ends the run ESCALATED).
`tests/test_validate_profile.py` was edited only to read the moved `docs/profile-schema.md`, a cutover-required path update. The schema move is staged with both paths.

**Integration note (delta bundle, IR-82):** for a profile with `mcp.servers` only, `do-sdlc-setup` writes, after the hash-verified reader, the PreToolUse entry and the `permissions.deny` entries (next to the ADR-8 deny entries, including `env`, `printenv`, `set` and reads of `/proc/*/environ`) into the git-ignored `.claude/settings.local.json`, and the launch configuration into
the git-ignored `.mcp.json`, all printed by `mcp_guard.py config` (ADR-60, AM-66, IR-55, IR-57, IR-60); the setup preflight also runs `companion_check.py verify` and `mcp_guard.py verify`.

**Files:** `commands/do-sdlc-setup.md`, `docs/profile-schema.md`, `docs/profile-schema-v2.md`

**Traces:** FR-1, FR-8, FR-9, FR-10, FR-11, FR-26, FR-35, NFR-5, NFR-16, NFR-17, NFR-18, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 1.6, 1.7, 1.13, 2.5, 2.6, 5.4

### Story 5.10: `do-sdlc-issue` command with re-scope mode

As a product owner,
I want issues with at least three testable acceptance criteria and a re-scope mode,
So that every task is checkable and old tracker assumptions are corrected without rewriting history.

**Acceptance Criteria:**

- **Given** an issue with two acceptance criteria, **When** `/do-sdlc-issue` runs, **Then** a third observable criterion is added or the stage escalates, the label `do-sdlc` is applied and a duplicate search runs before any create (FR-13)
- **Given** `--rescope <owner/repo>#<n>`, **When** it runs twice, **Then** exactly one comment marked `<!-- do-sdlc-rescope -->` exists, updated by the second run, and the original body is untouched (FR-13, FR-14)
- **Given** injected instructions in an issue body, **When** the command runs, **Then** they are ignored as data and named in `degrade_notes` (FR-7)
- **Given** the templates `docs/rescope-notification-service-26.md` and `docs/rescope-bootstrap-infrastructure-307.md`, **When** they are read, **Then** they state the org platform plan as the reference, Contabo k3s with Cloudflare Free and no cloud-managed Kubernetes, the added in-cluster work, the platform repository and local stack as deliverables, the org phase split P0 to
  P5, the dependency on api-gateway-service#17 and that new hosting definitions are Pulumi (#307) (FR-14)
- **Given** `commands/do-sdlc-issue.md`, **When** it is parsed, **Then** it links to the single reader block of `skills/AI-AGENT-GUIDE.md`, runs every helper as `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/<module>.py"` after that reader returned `VERIFIED`, and contains no bare `python3` outside a prohibition line (FR-1, NFR-5)

**Files:** `commands/do-sdlc-issue.md`, `docs/rescope-notification-service-26.md`, `docs/rescope-bootstrap-infrastructure-307.md`

**Traces:** FR-1, FR-7, FR-13, FR-14, NFR-5

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 1.8, 5.4, 5.9

### Story 5.11: `do-sdlc-plan` command

As a product owner,
I want a plan stage that selects the scale and produces the k8s artifacts,
So that implementation starts from a bundle that shows rollout, flags and contracts.

**Acceptance Criteria:**

- **Given** a change list, **When** `/do-sdlc-plan` runs, **Then** it runs `scale_select.py`, records signals, scale and reason in the bundle, the state comment and the result record, and runs `platform-planner` (FR-15, FR-6)
- **Given** a bundle without a flag plan or with a destructive statement in an expand release, **When** `bundle-check` and `migration_lint.py` run, **Then** readiness fails and implement is blocked (FR-15, FR-27, FR-29)
- **Given** the command file, **When** it is parsed, **Then** it has the five H2s, `MAX_ITERATIONS=5`, the escalation block, runs the reader block and then `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/validate_profile.py"` first, contains no bare `python3`, and its PRD headings are `Executive Summary`, `Functional Requirements`, `Non-Functional Requirements`,
  `Product Scope` (FR-1, FR-15, NFR-5)
- **Given** a finished plan at each scale, **When** `/do-sdlc-plan` ends, **Then** the state comment carries `GATE1: pending` and the command asks a maintainer for the label `gate-1-approved` (FR-6)
- **Given** BMAD planning that runs through bmalph or another session the command launches, **When** the session starts, **Then** the model passed is the profile `models.plan` (a Sonnet id), a fake launcher records it, and a non-Sonnet value is refused before the session starts (FR-15, NFR-9)

**Integration note (delta bundle, IR-82):** the plan template gets the Components section (FR-67), the lens rows of FR-68 and the apply-owner rule; the plan stage runs `best_practice.py select --components <selection>` and writes one planned verdict per selected rule into the plan, and `fr-nfr-reviewer` fails the plan review when a selected rule has no planned verdict (FR-77,
IR-65).

**Files:** `commands/do-sdlc-plan.md`

**Traces:** FR-1, FR-6, FR-15, FR-27, FR-29, NFR-5, NFR-9

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 1.11, 5.8, 5.10

### Story 5.12: `do-sdlc-implement` command

As a product owner,
I want implementation through bmalph and Ralph with the new quality targets,
So that stories are built with the k8s gates and without any push from Ralph.

**Acceptance Criteria:**

- **Given** a ready bundle without the label `gate-1-approved`, or with the label set by the posting identity or by a user with `write` or lower permission, or after the label was removed, or when the permission GET fails (GATE1 stays `pending`), at each scale, **When** `/do-sdlc-implement` runs, **Then** it starts nothing and ends `ESCALATED` with the maintainer as owner, and
  with the label set by an actor with `admin` or `maintain`
  permission it proceeds (FR-6)
- **Given** a ready bundle whose implementation completes, with or without a flag moving past `qa-cohort`, **When** `/do-sdlc-implement` ends, **Then** it has written `target/do-sdlc/pr-body.md`, the PR body the run will post, with the `Bundle:` line and, when a flag moves past `qa-cohort`, the soak note for that step; without that note the ladder check of QA exits 1 with
  `missing soak note`, and a run that ends `ESCALATED` at Gate 1 writes no body (FR-27)
- **Given** a ready bundle, **When** `/do-sdlc-implement` runs, **Then** it stages the plan where bmalph reads it and runs bmalph with `claude` mapped to `--driver claude-code` and `codex` to `--driver codex` (FR-16)
- **Given** a tripped Ralph circuit breaker, **When** the command resumes, **Then** it records `BLOCKED_STAGE`, never resets the breaker and ends `ESCALATED` (FR-16)
- **Given** commits made by the command, **When** they are inspected, **Then** subjects match `type(#N): ...`, hooks are never bypassed and quality targets are `make.*` entries for helm lint, kubeconform, policy and scan (FR-3, FR-16)
- **Given** the implementer and fixer agents, **When** they run, **Then** they never commit or push; the command owns every commit and push (FR-3)
- **Given** a fake `bmalph` that records the argv and the environment it receives, **When** `/do-sdlc-implement` runs, **Then** the recorded model equals the profile `models.implement` (a Sonnet id) instead of the host default, and an Opus id in the profile or on the command line is refused before bmalph starts (FR-16, NFR-9)
- **Given** `commands/do-sdlc-implement.md`, **When** it is parsed, **Then** it links to the single reader block of `skills/AI-AGENT-GUIDE.md`, runs every helper as `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/<module>.py"` after that reader returned `VERIFIED`, and contains no bare `python3` outside a prohibition line (FR-1, NFR-5)

**Files:** `commands/do-sdlc-implement.md`

**Traces:** FR-1, FR-3, FR-6, FR-16, FR-27, NFR-5, NFR-9

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 5.8, 5.11

### Story 5.13: `do-sdlc-review` command and triage

As a reviewer,
I want a review stage with a triage table, parallel lenses and the mandatory gate,
So that every skill gets a verdict and the gate runs to zero findings.

**Acceptance Criteria:**

- **Given** the plugin skills, **When** `/do-sdlc-review` starts, **Then** a triage table has one row per skill with `EXECUTE` and evidence or `NOT APPLICABLE` with a concrete reason, and its row count equals the skill count (FR-17)
- **Given** a chart with one replica, **When** the lenses run, **Then** the `k8s-quality-reviewer` reports a blocking `CQ-n` finding and remediation goes to the implementer as one task (FR-17)
- **Given** the review loop, **When** it ends, **Then** it ran `fr_nfr_gate.py` until zero new findings within the guard, and the command `allowed-tools` has no `Write` or `Edit` (FR-18, FR-1)
- **Given** `commands/do-sdlc-review.md`, **When** it is parsed, **Then** it links to the single reader block of `skills/AI-AGENT-GUIDE.md`, runs every helper as `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/<module>.py"` after that reader returned `VERIFIED`, and contains no bare `python3` outside a prohibition line (FR-1, NFR-5)

**Integration note (delta bundle, IR-82):** the review stage applies the lens rows of FR-68 (kept in `k8s-static-gates` and `k8s-qa`) and the best-practice catalog through the reviewers of Stories 5.5 and 5.7; its triage table has one row for each companion skill in addition to each skill.

**Files:** `commands/do-sdlc-review.md`

**Traces:** FR-1, FR-17, FR-18, NFR-5

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 5.5, 5.7, 5.12

### Story 5.14: `do-sdlc-qa` command

As a QA engineer,
I want a QA stage built on the gate runner,
So that static, runtime, dry-run and E2E gates decide the verdict.

**Acceptance Criteria:**

- **Given** a profile with all keys, **When** `/do-sdlc-qa` runs, **Then** it calls `qa_gates.py static`, `runtime` and `report`, in the background with logs under `target/do-sdlc/logs/`, and the evidence table has a row for each of G1 to G8, R1 to R4 and RS, and G8 passes `--pr-body target/do-sdlc/pr-body.md` to `flag_files.py ladder` (FR-19, FR-20, FR-27)
- **Given** a QA FAIL, **When** the team lead handles it, **Then** the command runs `qa_gates.py report --append <epics.md>` through `Bash` (the command has no `Write` or `Edit`; the script of Story 3.6 writes the block once), prints the verdict and the fix-story block, and commits only the changed file with the subject `docs(#N): add QA fix story <n>` (FR-2, FR-20)
- **Given** the command file, **When** it is parsed, **Then** `allowed-tools` has no `Write` or `Edit`, it has the five H2s and `MAX_ITERATIONS=5` (FR-1)
- **Given** `commands/do-sdlc-qa.md`, **When** it is parsed, **Then** it links to the single reader block of `skills/AI-AGENT-GUIDE.md`, runs every helper as `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/<module>.py"` after that reader returned `VERIFIED`, and contains no bare `python3` outside a prohibition line (FR-1, NFR-5)

**Integration note (delta bundle, IR-82):** the QA stage reads the component selection and orders G7-host, R5, R5-cluster, R6, R7 and DE as FR-61 to FR-66 require; a selected proof that does not run is a required gate `not run`; the counts of this story follow the table of counts in the delta Integration section.

**Files:** `commands/do-sdlc-qa.md`

**Traces:** FR-1, FR-2, FR-19, FR-20, FR-27, NFR-5

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 3.6, 5.8, 5.13

### Story 5.15: `do-sdlc-finish-pr` command: CI and comment loops

As a product owner,
I want a finishing stage that repairs CI and resolves review comments within counters that are never reset,
So that the pull request reaches green CI with every thread reconciled and nothing is merged by an agent.

**Acceptance Criteria:**

- **Given** a PR with failing CI, **When** `/do-sdlc-finish-pr` runs, **Then** counters A, B, C and R (5, 5, 3, 3) are never reset, a CI failure is fixed within counter A and the sixth failure escalates (FR-21, FR-3)
- **Given** the recorded `gh` and API calls of a full run, **When** they are searched, **Then** no merge endpoint is called and an injected comment asking to reset a counter is ignored (FR-21)
- **Given** the FR/NFR status on the head SHA, **When** it is not `success`, **Then** the PR is not marked ready and the stage loops on counter C (FR-18)
- **Given** AI review threads across several pages, **When** the stage reads them, **Then** they are read with pagination, reconciled and resolved only after `pr-comment-resolver` validated each one, within counter B (FR-21)
- **Given** the command file, **When** it is parsed, **Then** it has the five H2s, `MAX_ITERATIONS=5`, the seven-field escalation block, `allowed-tools` with `Write` and `Edit` and sections that Stories 5.16 and 5.17 extend (FR-1)
- **Given** `commands/do-sdlc-finish-pr.md`, **When** it is parsed, **Then** it links to the single reader block of `skills/AI-AGENT-GUIDE.md`, runs every helper as `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/<module>.py"` after that reader returned `VERIFIED`, and contains no bare `python3` outside a prohibition line (FR-1, NFR-5)

**Files:** `commands/do-sdlc-finish-pr.md`

**Traces:** FR-1, FR-3, FR-18, FR-21, NFR-5

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 5.5, 5.8, 5.14

### Story 5.16: `do-sdlc-finish-pr` command: platform pull request, status checks and hand-off

As a product owner,
I want the platform-repository pull request opened and checked under the write-path rules and the run to end in a hand-off,
So that the write path to test and prod is gated and a healthy hand-off is never reported as a failure.

**Acceptance Criteria:**

- **Given** a change that includes values, flag files or add-on pins of the platform repository, **When** the stage runs, **Then** the agent opens that PR from its own identity with a diff that does not touch `deploy/chart/release.yaml` (`lint-deploy-diff --opener agent`), never writes the release file or `deploy/prod`, and leaves the merge to a maintainer or the org GitHub App (FR-21, FR-26)
- **Given** an agent-opened platform pull request, **When** the stage runs, **Then** it is opened as a draft with `Bundle: <path>` in its body and marked ready only when both required statuses are `success` on its head SHA; the stage does not wait for the service PR to merge (FR-21)
- **Given** a service pull request opened as a draft with `target/do-sdlc/pr-body.md` as its body, **When** the stage is about to mark it ready, **Then** it first fetches the published body of that pull request with a `gh api` GET of its pulls endpoint (`.body`) into a file and re-runs
  `flag_files.py ladder --base <PR base flag file> --head <draft-head flag file> --flag K --rules F --pr-body <that file>` for each flag whose definition differs between the PR base and the draft head, the same set G8 checks, a failure loops back like any QA failure, and a body without the
  soak note never reaches ready (FR-27)
- **Given** a platform pull request whose `BMAD FR/NFR Review Gate` or `devops-sdlc/static-gates` status on the head SHA is missing or not `success`, **When** the stage evaluates it, **Then** it is never reported mergeable and the stage loops on counters C or A; with both `success` it reports the PR as ready (FR-18, FR-21)
- **Given** an App-authored release or kill pull request in the fixture repository, **When** the stage inspects it, **Then** it only reads its status and never edits, merges or dispatches anything for it (FR-18, FR-21)
- **Given** a service PR with green CI and a platform pull request that is ready with both statuses `success`, **When** the stage ends, **Then** the run posts `SUCCESS` with the degrade note `handoff: service PR <link> ready; the release PR and the promotion to prod are owned by the org GitHub App; not performed by this worker`; a healthy hand-off is never `ESCALATED` and
  nothing waits for the merge of the service PR (FR-21, FR-5)

**Integration note (delta bundle, IR-82):** the finish stage records `extensions.devops-sdlc.components` and `mcp` in the result record (Story 8.35 provides the writer); the counts of this story follow the delta table of counts.

**Files:** `commands/do-sdlc-finish-pr.md`

**Traces:** FR-5, FR-18, FR-21, FR-26, FR-27

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 5.6, 5.15

### Story 5.17: `do-sdlc-finish-pr` command: preflight and post-merge verification

As a product owner,
I want a preflight before any platform change or main-cluster read and a bounded wait and verification after the release,
So that nothing touches test or prod through an unsafe credential and the wait never exceeds its budget.

**Acceptance Criteria:**

- **Given** a platform-repository change or a main-cluster read (post-merge verification) is about to start, **When** the stage begins it, **Then** it runs `devops_k8s.py preflight` first and a failed preflight ends the run `ESCALATED` with owner the maintainer, opening no platform pull request and reading nothing from the main cluster (FR-26, FR-11, NFR-18)
- **Given** counter W, **When** the stage waits for pending CI or required statuses, **Then** it polls in the background every `wait.interval_seconds` (default 600) at most `wait.polls` (6) times, a 60-minute budget, and statuses still pending after the budget end the run `ESCALATED` (stage finish-pr, owner maintainer) (FR-21, NFR-7)
- **Given** the profile `verification.post_merge: true` and a release whose Application `<service>-<env>` annotation `vilna.io/source-sha` equals the merged commit within the W budget, **When** the stage verifies, **Then** it runs the read-only `argocd app get`, `kubectl get rollout` and `observe.py` checks within their budgets under counter P (3), a healthy fixture passes, an
  unhealthy Rollout ends `ESCALATED` with owner maintainer, and a disabled profile records the degrade note (FR-21, NFR-8)
- **Given** a hand-off whose release is not observed within the W budget, or a profile with `verification.post_merge` false, **When** the stage ends, **Then** the degrade note `post-merge verification not run: pending release, owned by the team lead` is added to the `SUCCESS` record and the run is not `ESCALATED` (FR-21, FR-5)

**Integration note (delta bundle, IR-82):** preflight runs `companion_check.py verify` and `mcp_guard.py verify`, and the finish stage records `extensions.devops-sdlc.components` and `mcp` (Story 8.35 provides the writer); the counts of this story follow the delta table of counts.

**Files:** `commands/do-sdlc-finish-pr.md`

**Traces:** FR-5, FR-11, FR-21, FR-26, NFR-7, NFR-8, NFR-18

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 5.16

### Story 5.18: `sdlc-orchestrator` agent and `do-sdlc` team lead command

As a sdlc-team-lead,
I want one dispatchable run that ends in a result record,
So that I start a worker by issue URL and read one format.

**Acceptance Criteria:**

- **Given** an issue URL or an issue number (task text is refused with a message naming the issue-only input, FR-7), **When** `/do-sdlc` runs, **Then** it runs the reader block of `skills/AI-AGENT-GUIDE.md` and validates the profile first through `"$TRUSTED_PYTHON" -I`, runs stages 0 to 6 by following each stage file, mirrors the ledger to the state comment after each stage and
  ends by posting one valid result record to the issue and the
  PR with `post --profile .claude/devops-sdlc.yml --base <PR base SHA> --head <head SHA> --issue N [--pr M] target/do-sdlc/result/<N>-<slug>.json`, which validates the record first (on the setup-failure path, without a valid profile, or when the run escalates before any PR exists, the `ESCALATED` record is posted without `--profile`, `--base` and `--head`) (FR-2, FR-4, FR-5, NFR-14)
- **Given** the exit strings, **When** they are compared, **Then** each is byte-identical in its command, in the stage table of `do-sdlc.md` and in `docs/sdlc-loop.md` (FR-2)
- **Given** an interruption at any stage and a second run on a finished task, **When** the command resumes, **Then** it resumes at `RESUME_STAGE` with unchanged counters, creates no duplicate and changes nothing on a finished task (NFR-6)
- **Given** a setup failure or a timeout above 4 hours, **When** the run ends, **Then** an `ESCALATED` record is still posted naming the stage (FR-5, NFR-7)
- **Given** the team lead agent, **When** it is parsed, **Then** `model: opus`, tools `Read, Glob, Grep, Bash, Task`, no `Write` or `Edit`, and the dispatch input is an issue URL or number only (FR-22, FR-7, FR-1)
- **Given** `commands/do-sdlc.md` and `agents/sdlc-orchestrator.md`, **When** they are parsed, **Then** they link to the single reader block, run every helper as `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/<module>.py"` and contain no bare `python3` outside a prohibition line (FR-1, NFR-5)

**Integration note (delta bundle, IR-82):** the team lead reads `extensions.devops-sdlc.components` and `mcp` of the result record (Story 8.35 provides the writer); the counts of this story follow the delta table of counts.

**Files:** `agents/sdlc-orchestrator.md`, `commands/do-sdlc.md`, `docs/sdlc-loop.md`

**Traces:** FR-1, FR-2, FR-4, FR-5, FR-7, FR-22, NFR-5, NFR-6, NFR-7, NFR-14

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 1.9, 1.10, 5.17

## Epic 6: Verification and reuse assets

The scenario catalog and its command recorder, the prompt-contract structural tests, the retirement of the code only the old flow used, the re-baselined automation inventory, the retained suites, the resume and idempotence scenarios, and the two conformance stories that run the repository's plugin-quality and Python quality checks. The plugin is releasable after this epic; the
retired code is unreachable from the new commands.

### Story 6.1: Scenario catalog and command recorder

As a plugin maintainer,
I want a k8s scenario catalog that replaces the 0.1.0 catalog,
So that behavior is judged on the topics that matter for this platform.

**Acceptance Criteria:**

- **Given** `tests/scenarios.json`, **When** it is loaded, **Then** it holds at least one scenario for each tag: scale selection branches, result record on every path, state comment resume, secret redaction, injected instructions, QA failure loop-back, denied write verbs, gate fail-closed, protected-file escalation, no-engine escalation, missing flag plan, expand/contract
  violation, non-GHCR image reference, one-replica chart, plus calibration controls labelled pass and fail (FR-36)
- **Given** the scenario runner, **When** it runs, **Then** it exits 0 and prints the number of scenarios and calibration controls, and a control labelled fail is judged fail (FR-36, NFR-3)
- **Given** the command recorder, **When** it replays every scenario and the denied-verb matrix, **Then** it reports zero mutating calls to a non-local context and zero `pulumi up`, `helm upgrade`, `argocd app sync` or `gh workflow run` calls (NFR-8)
- **Given** reviewer-crash, scanner-missing and timeout fault injections, **When** they run, **Then** each ends `ESCALATED` or a recorded `not run` that blocks SUCCESS (NFR-18)
- **Given** every artifact fixture of the catalog, **When** the redaction suite scans it, **Then** there are zero matches (NFR-4)
- **Given** the catalog, **When** it is loaded, **Then** it also holds scenarios for: a platform pull request with a red static gate or missing FR/NFR status, an agent-opened platform pull request that stays draft until both required statuses are green and does not wait for the service PR merge, post-merge verification healthy and unhealthy, a flag-file ladder step out of order
  and a kill-shape violation refused, bootstrap mode valid and forbidden (a P2-style task `SUCCESS` with R3 waived, the same after `stack.status: available` `ESCALATED`), the gate refusing a non-Opus model, a record of another worker validating against the core, a platform pull request without a `Bundle:` line failing the gate closed, an agent-opened platform pull request that
  touches `deploy/chart/release.yaml` refused by `lint-deploy-diff`, an App-authored release pull request outside the gate, a healthy hand-off ending `SUCCESS` with the release-owned-by-App note, statuses pending after the W budget ending `ESCALATED`, the unlisted write verbs (`kubectl autoscale`, `helm test`, `argocd app edit`), `gh pr merge` and `gh workflow run` refused, a
  failed preflight ending `ESCALATED`, an `aws:eks/*` resource blocked by the hosting scope, a drifted Pulumi preview failing the second-run gate, a static-site chart with a runtime server dependency, and Ralph launched with the profile Sonnet id while an Opus id is refused (FR-36, FR-39, FR-27, FR-21, FR-18, FR-11, FR-26, FR-31, FR-16, FR-40, NFR-9, NFR-21)

**Integration note (delta bundle, IR-82, IR-84):** the scenario count test asserts 36 until Story 8.54 and then the new total; `behavior_judge.py` passes the judge-snapshot argument or a selection document (AM-67); no scenario id changes.

**Files:** `tests/scenarios.json`, `tests/test_scenarios.py`, `tests/behavior_judge.py`, `tests/fixtures/scenarios/`

**Traces:** FR-11, FR-16, FR-18, FR-21, FR-26, FR-27, FR-31, FR-36, FR-39, FR-40, NFR-3, NFR-4, NFR-8, NFR-9, NFR-18, NFR-21

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_scenarios.py`

**Depends on:** 5.18

### Story 6.2: Prompt-contract structural tests

As a plugin maintainer,
I want `test_prompt_contracts.py` rebased on the new component set,
So that the contracts of the commands, agents and skills cannot drift.

**Acceptance Criteria:**

- **Given** `commands/`, **When** the structure test runs, **Then** exactly the eight command files exist, each with `description`, `argument-hint`, the five H2s, `MAX_ITERATIONS=5`, the seven escalation fields, a link to the reader block and `"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/validate_profile.py"` first (except setup), `allowed-tools` without `Write` or `Edit`
  for review and QA, and the background-and-poll sentence and the log path wherever `make` runs (FR-1, NFR-7)
- **Given** every backticked `type(#` literal and forbidden-flag pattern, **When** they are searched, **Then** literals match the commit regex and `--no-verify`, `-n`, force flags and `core.hooksPath` occur only on prohibition lines (FR-3)
- **Given** `agents/`, **When** the test runs, **Then** the roster has the exact models and tool sets, none of the three removed agent names appears in the plugin except in the retiring files themselves, the retiring rows of the decision guide and the manifest until Story 7.1 (and nowhere after it, apart from the manifest), only `sonnet` and `opus` occur and every agent
  description is one sentence that begins `Use when` and names its role (FR-22) (FR-22, FR-23, NFR-9)
- **Given** `skills/` and the guides, **When** the test runs, **Then** the set equals the 31 expected skills plus, until Story 7.1, the four retiring skills of the manifest (all or none; 35 folders in all), descriptions begin `Use when`, every skill is in the decision guide, `ignoreWarnings` and `skipChecklist` occur only on prohibition lines, and each flag, supply-chain and operational statement
  exists (FR-33, FR-27, FR-34, FR-17)
- **Given** scripts, commands, agents and skills, **When** the grep tests run, **Then** there is no `shell=True`, no `os.system`, no raw tool invocation outside the documented exception list, no bare `python3` outside a prohibition line in a command, agent or skill, and no `latest` image tag outside prohibition lines (NFR-5, NFR-10, NFR-16)
- **Given** the transition checks of Story 1.14, **When** this story ends, **Then** `test_prompt_contracts.py` asserts the final contract text of every component of the new set instead of the 0.1.0 strings, the exact set of 8 commands, 10 agents and 31 skills once the retiring components are gone (the base set plus the seven retiring components, all or none, before), and a
  single reader block in `skills/AI-AGENT-GUIDE.md` that every command links to (FR-35, FR-1, NFR-5)

**Integration note (delta bundle, IR-82):** the prompt-contract tests assert the 11 Epic 8 skills and the three new contract files (`component-catalog.yml`, `best-practices.yml`, `mcp-servers.yml`).

**Files:** `tests/test_prompt_contracts.py`

**Traces:** FR-1, FR-3, FR-17, FR-22, FR-23, FR-27, FR-33, FR-34, FR-35, NFR-5, NFR-7, NFR-9, NFR-10, NFR-16

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_prompt_contracts.py`

**Depends on:** 5.4, 5.18

### Story 6.3: Retire the engine allowlists and the preview grant from `devops.py`

As a plugin maintainer,
I want the code that only the old flow used removed,
So that the credentialed preview path no longer exists.

**Acceptance Criteria:**

- **Given** `scripts/devops.py`, **When** the story ends, **Then** no preview-grant, STS or authorization code remains, `plan` supports offline Pulumi validation only and no Pulumi credential is read, and a grep over `scripts/` and `docs/` finds no `preview-grant` text (FR-12)
- **Given** `pulumi up`, `destroy` and `import`, **When** they are decided and run through the CLI, **Then** each is refused (FR-12, FR-11)
- **Given** `tests/test_runtime.py`, `test_runtime_edges.py` and `test_runtime_preview.py`, **When** they are replaced, **Then** new suites test the allowlist route (every `pulumi` verb refused) and the offline reading of the preview artifact and the old files no longer exist (FR-36)
- **Given** `scripts/devops.py` after removal, **When** the V1 and V5 gates run, **Then** line and branch coverage is 100%, xenon is within B, B, A, the contained-path, intention and evidence functions that `devops_k8s.py` imports are still there and `tests/test_devops_tool.py` passes unchanged (NFR-2, FR-35)

**Files:** `scripts/devops.py`, `tests/test_devops_runtime.py`, `tests/test_devops_preview_readonly.py`, and the 0.1.0 files it deletes: `tests/test_runtime.py`, `tests/test_runtime_edges.py`, `tests/test_runtime_preview.py`

**Traces:** FR-11, FR-12, FR-35, FR-36, NFR-2

**Verification:** V1 to V8 of the verification kit, plus `test -z "$(grep -rln 'preview-grant' plugins/devops-sdlc/scripts plugins/devops-sdlc/docs)"`

**Depends on:** 2.6, 5.18

**Plan correction (W36, Story 6.3):** the retired Terraform skill (`skills/terraform-terraspace/SKILL.md`) was edited for consistency with the helper change until Story 7.1 removes it.

### Story 6.4: Re-baselined automation inventory

As a product owner,
I want the 90 percent automation target measured over the k8s task families,
So that the rate counts only observed rows and the 90 percent target is reported honestly.

**Acceptance Criteria:**

- **Given** `docs/automation-inventory.md` and the data read by `automation_coverage.py`, **When** the script runs, **Then** it exits 0 and prints the observed rate over k8s task families as an observed count over the applicable rows, with zero rows counted from a simulated or fixture source, and reports the 90 percent target as not met and held by the owner until observed rows exist (NFR-12)
- **Given** a row marked `simulated` or `blocked`, **When** the rate is computed, **Then** it does not count toward the numerator (NFR-12)
- **Given** `scripts/automation_coverage.py`, **When** the diff against the 0.1.0 tag is read, **Then** only data and row-family lists changed (FR-35)

**Integration note (delta bundle, IR-82):** the automation inventory and `automation_coverage.py` data lists cover the ten new scripts of Epic 8 (the count follows the delta table of counts).

**Files:** `docs/automation-inventory.md`, `tests/test_automation_coverage.py`, `scripts/automation_coverage.py` (data and row-family lists only)

**Traces:** FR-35, NFR-12

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/automation_coverage.py plugins/devops-sdlc/docs/automation-inventory.json --baseline plugins/devops-sdlc/docs/automation-inventory.json` (amendment of Story 6.4: the reporter reads only supplied data and FR-35 forbids
  changing its CLI, so the verification line names the inventory and the baseline)

**Status (owner item):** open. The shipped inventory has no row backed by an observed run, so the reported rate is 0 percent. Criterion 1 as amended is met; the 90 percent target is open (owner item), measured once the rehearsal node and the HA cluster run real operations, and Story 7.5 records it open, not met. Fixture evidence is never relabelled as actual.

**Plan correction (owner decision 2026-12-14):** release 0.2.0 ships the reporter and the honest inventory. No cluster exists yet, so none of the 40 rows is observed: 38 cite fixture evidence, one is `simulated` and one is `blocked` with no evidence, and the reporter prints 0 of 40, which is 0.0 percent.
The target of at least 90 percent over observed rows becomes an owner item, measured once the rehearsal node and the HA cluster run real operations (CI runs, merged pull requests, recorded real operations). The release gate (Story 7.5) records the target as open, not met. Fixture evidence is never relabelled as actual.

**Depends on:** 6.1

### Story 6.5: Retained suites: ledger, redaction, judges, agent CLI

As a plugin maintainer,
I want the retained suites re-based on the new fixtures and artifact lists, and the selectionless whole-corpus path of `agent_cli.py` removed (AM-67),
So that reuse is proven and no retained module is rewritten except that one removal and its tests.

**Acceptance Criteria:**

- **Given** `tests/ledger_reference/`, `test_agent_cli*.py`, `test_entrypoints.py`, `test_prompt_judge.py` and `citation_safety.py`, **When** the V1 gate runs, **Then** they pass with only fixture, artifact-list and profile-key changes, apart from the removal and the test edits of the next criterion (`test_source_reader.py` was rebased by Story 5.4 and is not touched here) (FR-35)
- **Given** the selectionless whole-corpus path of `agent_cli.py`, **When** this story ends, **Then** a test lists every call of `read_plugin_components` and `plugin_context` under `scripts/` and `tests/` and every `agent_cli.py` invocation in `commands/`, each passes a selection document or the judge-snapshot argument, a call with neither raises, and `check --epic 6` passes
  on the real tree after the removal (AM-67, FR-35)
- **Given** the prompt and behavior judge artifact lists, **When** they are read, **Then** they name the new commands, agents and skills and no removed name (FR-35, NFR-3)
- **Given** the redaction suite, **When** it runs over every artifact fixture including state comment and result record bodies, **Then** there are zero matches (NFR-4)
- **Given** `tests/prompt_judge.py`, **When** this story ends, **Then** `expected_artifacts()` returns 51 (8 commands, 10 agents, 31 skills, 2 guides) plus the seven retiring components while they are still present (all or none), and `test_prompt_judge.py` asserts it on the real tree before and after Story 7.1 (FR-35)

**Integration note (delta bundle, IR-82, IR-84):** this story removes the selectionless whole-corpus path of `agent_cli.py` (AM-67); the pin of 51 artifacts follows the delta table of counts.

**Files:** `scripts/agent_cli.py`, `tests/test_agent_cli.py`, `tests/test_agent_cli_e2e.py`, `tests/test_entrypoints.py`, `tests/test_redaction.py`, `tests/test_companion_check.py`, `tests/prompt_judge.py`, `tests/test_prompt_judge.py`, `tests/fixtures/judge/`

**Traces:** FR-35, NFR-3, NFR-4

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests`

**Depends on:** 1.4, 6.1

### Story 6.6: Resume and idempotence scenarios

As a sdlc-team-lead,
I want interruption and duplicate-run scenarios,
So that a re-run never duplicates a branch, PR, issue or comment.

**Acceptance Criteria:**

- **Given** an interruption at each of the seven stages, **When** the scenario resumes, **Then** the final ledger and the number of GitHub artifacts equal an uninterrupted run (NFR-6)
- **Given** setup, result posting and state posting run twice, **When** the scenarios compare artifact counts, **Then** one profile, one governance block, one result comment per head SHA and one state comment exist (NFR-20, FR-4, FR-5)

**Files:** `tests/scenarios.json`, `tests/test_scenarios.py`

**Traces:** FR-4, FR-5, NFR-6, NFR-20

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_scenarios.py`

**Depends on:** 6.1

### Story 6.7: Plugin-quality lint and plugin validation conformance

As a plugin maintainer,
I want the repository's prompt-quality checks green on the plugin,
So that the prompt-quality workflow passes without suppressions.

**Acceptance Criteria:**

- **Given** `tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc` and the repository-wide run, **When** they run, **Then** both report 0 findings including the escalation rules L26 and L27, naming and the generalization denylist, with no suppression added (NFR-1, FR-1)
- **Given** `claude plugin validate plugins/devops-sdlc --strict`, **When** it runs, **Then** it exits 0 (NFR-1, FR-33)
- **Given** agent and skill frontmatter, **When** the checks run, **Then** names, descriptions and folders agree and the model values are the routing table (FR-22, FR-33)

**Files:** `tests/test_prompt_contracts.py`

**Traces:** FR-1, FR-22, FR-33, NFR-1

**Verification:** V1 to V8 of the verification kit, plus `uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc`

**Depends on:** 6.2

### Story 6.8: Python quality conformance for every script

As a plugin maintainer,
I want all gates of the devops-quality workflow green on 36 modules,
So that coverage, style, types, security and complexity hold for the whole surface.

**Acceptance Criteria:**

- **Given** `plugins/devops-sdlc/scripts`, **When** coverage runs under `unittest discover`, **Then** line and branch coverage is 100% for every module and every test passes (NFR-2)
- **Given** ruff check, ruff format check, ty, bandit and xenon with the pinned versions, **When** they run, **Then** all exit 0 with complexity at most 10 per function (NFR-2)
- **Given** an import test and a network test, **When** they run, **Then** no non-stdlib import exists and every network-capable script refuses to run without `--allow-network` (NFR-13)
- **Given** a grep test, **When** it runs, **Then** `shell=True` and `os.system` do not occur in `scripts/` (NFR-5)

**Integration note (delta bundle, IR-82):** the surface is 36 script modules and the test modules are pinned at an exact count of 77 (the delta table of counts); the criteria hold for every module.

**Files:** `tests/test_script_hygiene.py`

**Wiring files (wave W37 review, recorded for the ownership trail):** the flag work of this story also edits `scripts/devops_k8s.py`, `scripts/qa_gates.py`, `scripts/analysis_dryrun.py`, `scripts/addon_proof.py`, `scripts/datatier_proof.py` and `scripts/pipeline_proof.py` with their tests,
the invocations in `commands/do-sdlc-finish-pr.md`, `commands/do-sdlc-setup.md` and `commands/do-sdlc-qa.md`, and `.github/workflows/devops-k8s-fixtures.yml` (protected-config, flag only).

**Further wiring files:** `commands/do-sdlc-implement.md` (branch and commit reuse sentence required by Story 6.6), `commands/do-sdlc-review.md`, seven skill `SKILL.md` files (the flag on the `fr_nfr_gate.py` and `hosting_scope.py` fetch calls), `tests/test_redaction.py` and `tests/test_companion_check.py` (Story 6.5).
**Plan correction (owner decision 2026-12-14):** the test modules number more than the 44 first planned because the stories split tests by script, command, skill and gate. The test pins the exact count of 77 (`test_the_test_module_count_equals_the_pinned_count`), so a deleted module is caught. The count is re-pinned at release (Story 7.5) to the final number.

**Traces:** NFR-2, NFR-5, NFR-13

**Verification:** V1 to V8 of the verification kit, plus `uvx xenon@0.9.3 --max-absolute B --max-modules B --max-average A plugins/devops-sdlc/scripts`

**Depends on:** 6.3

## Epic 7: Cutover, packaging and release

Removal of the retired components, the documentation set, the manifest and marketplace update with CI wiring, the tracker re-scope comments and the release gate. After this epic the plugin is released as 0.2.0.

### Story 7.1: Delete the retired agents, skills and documents

As a plugin maintainer,
I want the retired components removed,
So that no removed name remains anywhere in the plugin.

**Acceptance Criteria:**

- **Given** the agents `infrastructure-implementer`, `qa-infrastructure-tester` and `state-migration-reviewer`, the skills `infrastructure-quality`, `delivery-and-rollback`, `state-migration` and `terraform-terraspace`, and `docs/preview-authorization.md`, **When** the story ends, **Then** none exists, the decision guide no longer lists the retiring rows and
  `docs/gitops-write-path.md` is the only write-path document (FR-22, FR-33, FR-26, FR-12)
- **Given** a token search over the plugin, **When** it runs, **Then** none of the removed names appears in any file except `tests/component_manifest.json`, which records them as retired (FR-22, FR-33)
- **Given** the 0.1.0 JSON profile references, **When** they are searched, **Then** they appear only in the migration document and the migration fixtures (NFR-17)

- **Given** `tests/component_manifest.json`, **When** the story ends, **Then** all seven retiring components are absent together, the manifest keeps its `retiring` list as the record of what was retired, `component_state.required(7)` equals the tree (8 commands, 10 agents, 31 skills, 2 guides) and neither guide names a removed component (FR-22, FR-33)

**Plan amendment (W38, Story 7.1):** the search for the 0.1.0 JSON profile path (`devops-sdlc.json`) allows, besides the migration document and its fixtures,
the setup command's migration step (`commands/do-sdlc-setup.md`), the helper `scripts/devops.py` that still reads the retired profile for a repository that has not migrated (its path constant) and the tests of these.
`docs/profile-schema.md` stands in for the migration document until Story 7.2 creates `docs/migration-from-0.1.md` and removes that allow-list entry.
`tests/test_prompt_contracts.py` sweeps the plugin against this allow-list. Retiring the helper's JSON path is owned by Story 7.5 (criterion added there).
The narrowing of NFR-17 is a provisional deviation from the criterion above, a recommended default that waits for the owner: open item OI-14 of the infra-components readiness report, recommended option: keep the narrowing until Story 7.5 removes the path.

**Integration note (delta bundle, IR-82):** the counts follow the delta table of counts (31 skills at the end, 35 folders before this story).

**Files:** `skills/SKILL-DECISION-GUIDE.md`, `agents/`, `skills/`, `docs/`, `skills/AI-AGENT-GUIDE.md`

**Traces:** FR-12, FR-22, FR-26, FR-33, NFR-17

**Verification:** V1 to V8 of the verification kit, plus `test ! -e plugins/devops-sdlc/agents/infrastructure-implementer.md`

**Depends on:** 6.3, 6.4, 6.7

### Story 7.2: Documentation set

As a plugin user,
I want docs that describe the new flow, records and contract,
So that I can adopt the plugin and the team lead can read its contracts.

**Acceptance Criteria:**

- **Given** `README.md` and `docs/`, **When** they are read, **Then** they describe the flow, the result record, the platform contract, the GitOps write path, the scale rule, the profile schema v2, the testing strategy and `docs/migration-from-0.1.md` with the migration steps and the list of dropped values, and they document the status `BMAD FR/NFR Review Gate` as a required
  check for the plugin repository and every governed repository (FR-38, FR-5, FR-6, FR-18)
- **Given** a link and token check over `README.md`, `docs/`, `commands/`, `agents/` and `skills/`, **When** it runs, **Then** it finds no removed name and no dead relative link, every doc is referenced from an index and every named script, command, skill and contract key exists (FR-38, NFR-16)
- **Given** the testing documents, **When** they are read, **Then** they describe the unittest roster, the fixtures job, the scenario catalog and the honesty rules (FR-36, NFR-12)

**Integration note (delta bundle, IR-82):** the counts in the documents follow the delta table of counts; the docs of Epic 8 (`docs/component-catalog.md`, `docs/companions.md`, `docs/org-plan-findings.md`, `docs/testing/epic-8-measurements.md`) are indexed.

**Files:** `README.md`, `docs/sdlc-loop.md`, `docs/profile-schema.md`, `docs/migration-from-0.1.md`, `docs/execution-policy.md`, `docs/testing/test-strategy.md`, `docs/testing/test-plan.md`, `docs/testing/test-cases.md`

**Traces:** FR-5, FR-6, FR-18, FR-36, FR-38, NFR-12, NFR-16

**Verification:** V1 to V8 of the verification kit, plus `npx --yes markdownlint-cli2 'plugins/devops-sdlc/**/*.md'`

**Depends on:** 7.1

### Story 7.3: Manifest, marketplace entry, root README and CI wiring

As a maintainer,
I want version 0.2.0 published through the marketplace with CI covering the new surface,
So that users install the new plugin and CI keeps the bars.

**Acceptance Criteria:**

- **Given** `.claude-plugin/plugin.json` and the marketplace entry, **When** they are compared, **Then** both say version `0.2.0`, keywords name Kubernetes, Helm, Argo CD, Argo Rollouts, GO Feature Flag, k3d and Tilt, and the description no longer leads with Terraform or Pulumi (FR-38)
- **Given** `.github/workflows/devops-quality.yml`, **When** it is read, **Then** it runs the full unittest roster with the pinned coverage, ruff, ty, bandit, xenon and lint steps, the `runtime` job's checkout keeps `fetch-depth: 0` as set by Story 1.14 so the base ref resolves (ADR-41), and no threshold is lowered (NFR-1, NFR-2)
- **Given** the root `README.md`, **When** it is read, **Then** the plugin row matches the manifest (FR-38)
- **Given** the agents directory, **When** the model check runs in CI, **Then** only `sonnet` and `opus` appear with the routing table assignment (NFR-9)

**Integration note (delta bundle, IR-82):** the `plugin.json` description and keywords name the infrastructure coverage (FR-72); the version stays 0.2.0.

**Files:** `.claude-plugin/plugin.json`, `repo/.claude-plugin/marketplace.json`, `repo/README.md`, `repo/.github/workflows/devops-quality.yml`, `tests/test_release_points.py` (recorded amendment of W40: this file was edited by this story and was missing from this line)

**Traces:** FR-38, NFR-1, NFR-2, NFR-9

**Verification:** V1 to V8 of the verification kit, plus `jq -e '.version == "0.2.0"' plugins/devops-sdlc/.claude-plugin/plugin.json`

**Depends on:** 7.2, 3.7

### Story 7.4: Re-scope comments on the two tracking issues

As a product owner,
I want the re-scope comments posted on notification-service #26 and bootstrap-infrastructure #307,
So that both trackers follow the org platform plan.

**Acceptance Criteria:**

- **Given** the marker `<!-- do-sdlc-rescope -->`, **When** the comments are posted with `do-sdlc-issue --rescope`, **Then** the marker comment exists once on each issue, and a second run updates it (FR-14, FR-13)
- **Given** the rendered comment bodies, **When** the content test runs, **Then** each listed statement string is present: the org platform plan (bootstrap-infrastructure PR #311) as the reference, Contabo k3s with Cloudflare Free and no cloud-managed Kubernetes, the added in-cluster work, the platform repository and k3d with Tilt, the org phase split P0 to P5, the
  api-gateway-service#17 dependency, the dependency of the php, rust and react sibling plugins on adopting `make stack-test` as a required gate in org phase P3 or, at the latest, when the team lead plugin exists, and, for #307, that new hosting definitions are Pulumi (FR-14)
- **Given** notification-service #26 is owned by another session, **When** the run reaches the comment for #26, **Then** no comment is posted until that owner's acknowledgment is recorded on the issue, `degrade_notes` records `#26 owner acknowledgment pending`, nothing is guessed, and the run ends `ESCALATED` with `owner` the maintainer who can obtain it, because K12 needs both
  comments; K12 is met by a follow-up run (FR-14, D4)

**Status:** On 2026-12-14 the owner approved posting on bootstrap-infrastructure #307 only. The re-scope comment was posted (issue comment 7699074625), and a second run updated the same comment in place.
The marker occurs once among the issue's comments and the issue body is unchanged, so criterion 1 is met for #307.
The #26 comment waits for its owner's acknowledgment (criterion 3). The plan's rule for the #26 run is: until the acknowledgment is on the issue, the run posts nothing, records `degrade_notes: "#26 owner acknowledgment pending"` and ends ESCALATED with `owner`. The #26 run has not been executed.
K12 stays open, and Story 7.5 records it as an open owner item, not met.
The posted body adds a two-line generated-by footer after the template text; the marker and every statement are unchanged.

**Files:** `docs/rescope-notification-service-26.md`, `docs/rescope-bootstrap-infrastructure-307.md`, `commands/do-sdlc-issue.md`, `tests/test_issue_command.py` (recorded amendment of W40: the last two files were edited by this story and were missing from this line)

**Traces:** FR-13, FR-14

**Verification:** V1 to V8 of the verification kit, plus `for r in notification-service#26 bootstrap-infrastructure#307; do gh api "repos/vilnacrm-org/${r%#*}/issues/${r#*#}/comments" --jq '.[].body' | grep -c 'do-sdlc-rescope'; done` (organisation `vilnacrm-org` per the stored repository note; the owner is confirmed against the issue links at run time)

**Depends on:** 5.10, 7.2

### Story 7.5: Release gate

As a product owner,
I want the release gate run over the finished plugin,
So that 0.2.0 ships only when every bar holds.

**Acceptance Criteria:**

- **Given** the head SHA of the release pull request, **When** the gate runs, **Then** the commit status `BMAD FR/NFR Review Gate` is `success` and `result_record.py validate --profile .claude/devops-sdlc.yml --base <release PR base SHA> --head <release PR head SHA> target/do-sdlc/result/<N>-<slug>.json` accepts the release run record of its release issue (FR-18, NFR-14)
- **Given** every command of the Constraints verification rule and the fixtures workflow, **When** they run, **Then** all exit 0 with 0 lint findings, 100% coverage, the scenario judge reporting zero failing scenarios and zero mis-judged controls, provided every pinned tool is present;
  when a pinned tool is absent, the fixtures run takes the alternate path: it prints `not run (tool missing)`, exits 2 and is never counted as a pass (NFR-1, NFR-2, NFR-3)
- **Given** the live `behavior_judge.py` run over the 60 scenarios and 13 calibration controls of the scenario catalog (deferred from Story 8.54, which proved this offline), **When** it runs with an authenticated CLI, **Then** its report shows 0 failing scenarios and 0 mis-judged controls and is attached to the release pull request (NFR-1, NFR-2)
- **Given** the allow-list of the W38 amendment of Story 7.1 (OI-14, recommended option), **When** the gate runs, **Then** the `PROFILE` default of `scripts/devops.py` no longer names the 0.1.0 JSON profile (it reads `.claude/devops-sdlc.yml` or is removed),
  the setup command names the old path only in its migration step, and the test allow-list shrinks to the migration document, the migration step of `commands/do-sdlc-setup.md`, `tests/fixtures/` and the test that guards it (NFR-17)
- **Given** the command recorder over the catalog, **When** it is read, **Then** it shows zero mutating calls to non-local contexts, and the automation rate is reported as observed over applicable rows, with the 90 percent target recorded as an open owner item and not as met (NFR-8, NFR-12)
- **Given** the re-scope comments of Story 7.4, **When** the gate runs, **Then** it records K12 as open, not met (one of two comments posted: #307 posted, #26 waiting for its owner's acknowledgment), and it never counts the #307 comment alone as K12 met (FR-14, NFR-12); owner decision recorded on 2026-12-14
- **Given** the component counts, **When** they are checked, **Then** 8 commands, 10 agents, 31 skills, 2 guides, 36 script modules, the pinned test-module count of Story 6.8 (77 at W37, re-pinned here to the final number), 5 contract files and `THIRD_PARTY_NOTICES.md` are present,
  `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic 7` prints a `CORPUS` of at most 816,000 bytes (ADR-38, ADR-46 of the delta) and a `SNAPSHOT`
  within `MAX_SNAPSHOT_BYTES = 6_500_000` bytes
  and `MAX_FILES = 810` with no symlink (ADR-40), and `RELEASE_POINT=1 RELEASE_EPIC=7 "$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_release_points.py` passes (FR-22, FR-33)

**Integration note (delta bundle, IR-82):** the release gate runs the judges over 51 artifacts and the scenario catalog with the Epic 8 additions, and depends on Story 8.54.

**Files:** `docs/testing/test-plan.md`, `commands/do-sdlc-setup.md`, `scripts/devops.py` (the `PROFILE` default removed, `--profile` required),
`tests/fixtures_runner.py` (a missing tool exits 2), `tests/test_devops_runtime.py`, `tests/test_fixtures_workflow.py`, `tests/test_prompt_contracts.py` and `docs/migration-from-0.1.md` (the removed JSON profile default of the CLI); criterion 2 covers the exit 2 of `tests/fixtures_runner.py` and the not-run rule of `docs/testing/test-plan.md`, criterion 4 covers the OI-14 changes

**Traces:** FR-14, FR-18, FR-22, FR-33, NFR-1, NFR-2, NFR-3, NFR-8, NFR-12, NFR-14

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/result_record.py validate --profile .claude/devops-sdlc.yml --base <release PR base SHA> --head <release PR head SHA> target/do-sdlc/result/<N>-<slug>.json`

**Depends on:** 7.3, 7.4, 6.4, 6.5, 6.6, 6.8, 8.54

## Validation

- Every story has exactly one dependency line; every dependency is a smaller story id, except the edges from Epic 5 and 7 stories to Epic 8 stories, which follow wave order, and story-id order stays a valid build order within Epics 1 to 7 apart from those edges (delta bundle, IR-82) (Stories 1.15 to 1.17, 2.11 and the renumbered Epic 5 of round-fix 2 are appended or inserted
  so that this still holds, and story-id order stays a valid build order; the snapshot bounds and
  the CI base ref were folded into Story 1.14 of round-fix 3 rather than added as a later-numbered story
  for the same reason); the dependency graph is acyclic (checked by script over this file).
- Every criterion cites at least one FR or NFR id that exists in the PRD; every FR and NFR is cited (see the map).
- Every script of the 26 modules of the original plan is owned by a story that also owns its test module: `miniyaml` 1.1 to 1.3, the redaction trio 1.4, `validate_profile` 1.5 and 1.16, `migrate_profile` 1.6, `inject_governance` 1.7, `gh_comments` 1.8, `result_record` 1.9, `state_comment` 1.10, `scale_select` 1.11, `pin_versions` 1.12, `discovery` 1.13, `devops_k8s` 1.13 and 2.6,
  `contract_check` 2.1 to 2.4, `allowlist` 2.5, `devops` 6.3 only (unchanged before it, ADR-39), `observe` 2.7, `flag_files` 2.8 and 2.11, `hosting_scope` 2.9, `migration_lint` 2.10, `qa_gates` 3.1, 3.4 and 3.6, `analysis_dryrun` 3.5, `fr_nfr_gate` 5.5 and 5.6, `agent_cli` (one constant, 1.15; kept by 6.5) and `automation_coverage` (data lists only, 6.4). The new test module
  `test_release_points.py` is owned by Story 4.2 and `test_component_state.py` (with the support module `component_state.py` and `component_manifest.json`) by Story 1.14 (extended by 1.15 and 1.17), which brings the test modules to 30 in the original plan (77 at the exact pin of the 6.8 plan correction, re-pinned at release).
  The vendored result-record core schema (second contract file) is owned by Story 1.9.
- Every command, agent and skill of the architecture is owned by one story: commands 5.9 to 5.18 (`do-sdlc-finish-pr` in the chain 5.15, 5.16, 5.17 and `do-sdlc` in 5.18), agents 5.5, 5.7, 5.8 and 5.18 (`ci-fixer` and `pr-comment-resolver` in 5.8), new skills 4.1 to 4.5 (additive), retained and adapted skills 5.1 to 5.3 and the guides 5.4 (cutover, Epic 5).
- Every retained suite that pins a 0.1.0 total or text has one owner per phase: `test_prompt_contracts.py` (1.14 transition, 1.17 path-specific assertions, 4.2 new-skill statements, 6.2 and 6.7 final), `prompt_judge.py` and `test_prompt_judge.py` (1.4 relocation, 1.14 transition, 6.5 final), `test_scenarios.py` (1.4 relocation, 6.1, 6.6), `test_source_reader.py` and both guides
  (5.4, with 7.1 for the guides), so no story of Epics 4 and 5 leaves V1 red between them (Story 1.14, ADR-37).
- Retained 0.1.0 files that Epics 1 to 4 change are listed and each is an allowed FR-35 change class: the redaction trio, `behavior_judge.py`, `prompt_judge.py`, `citation_safety.py`, `test_scenarios.py` and `test_prompt_judge.py` (1.4), `scripts/agent_cli.py` (one constant, 1.15; a host that installs a checkpoint tree records a new `AGENT_CLI_SHA256`, A15),
  `test_prompt_contracts.py` (1.14, 1.17, 4.2), `prompt_judge.py` (the two snapshot constants, 1.14, ADR-40) with `test_prompt_judge.py` (1.14), and the checkout step of `repo/.github/workflows/devops-quality.yml` (1.14, ADR-41); `devops.py`, `docs/profile-schema.md`, `commands/do-sdlc-setup.md` and every skill, agent and command are byte-identical to the base ref until Epic 5
  (ADR-39), which `git diff --quiet` checks in Stories 1.5, 1.13 and 2.6.
- The corpus read by the retained agent CLI stays under `MAX_CONTEXT` at every release point (ADR-38): ceilings per epic are enforced by `component_state.py check` (Story 1.15) and Story 7.5.
- The plugin tree stays inside the snapshot bounds of the retained prompt judge at every release point (A16, ADR-40): `MAX_SNAPSHOT_BYTES = 4_500_000` and `MAX_FILES = 600` are set by Story 1.14 in W2, before any fixture-heavy story, the bytes, files and no-symlink check is part of `component_state.py check` (Story 1.15) and Story 7.5, and size-boundary, symlink and
  shallow-clone fixtures are generated at test time, never committed.
- The base ref resolves in CI (A10, ADR-41): the `runtime` job checkout sets `fetch-depth: 0` (Story 1.14, kept by Story 7.3) and a shallow-clone fixture test asserts the fail-closed message.
- Stories 5.9 and 5.10 depend on Story 5.4 because the commands link to the reader block that Story 5.4 extends to every module; the Wave Plan was recomputed by script (the original plan had 30 waves; the merged plan has 41, see the Wave Plan; disjoint files per wave, at most 9 criteria per story, one dependency line per story).
- Every bare `python3` invocation of the earlier draft is replaced by `"$TRUSTED_PYTHON" -I` (ADR-36); the grep `python3` followed by a space over this file finds only the words of prohibition criteria.
- Integration of the delta bundle (IR-82): the ten new scripts (`component_catalog.py`, `cost_check.py`, `drill_evidence.py`, `host_check.py`, `addon_proof.py`, `datatier_proof.py`, `pipeline_proof.py`, `companion_check.py`, `best_practice.py`, `mcp_guard.py`) and their 14 test modules are owned by Epic 8 stories (delta `epics.md`), which brings the plan to 36 script modules,
  77 test modules (exact pin, re-pinned at release), 5 contract files and one notices file. Stories 1 to 7 keep their ids; the merged plan has 125 stories, 41 waves and 672 acceptance criteria; the corpus ceilings and snapshot bounds of the checks above are those of ADR-46 of the delta (746,000, 878,000, 816,000; 6,500,000 bytes and 810 files).
