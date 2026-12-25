---
stepsCompleted:
  [
    step-01-validate-prerequisites,
    step-02-design-epics,
    step-03-create-stories,
    step-04-final-validation,
  ]
inputDocuments:
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/prd.md
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/architecture.md
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/research.md
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/research-external-plugins.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/epics.md (format reference and base bundle)
workflowType: "epics-stories"
project_name: "devops-sdlc"
date: 2026-12-12
author: BMAD scrum master agent (bmad-create-epics-and-stories), autonomous run for the product owner's surrogate
mode: autonomous (C menus answered by the surrogate; every decision recorded as an Assumption)
---

# Epics and Stories: Infrastructure Components for the `devops-sdlc` Plugin (delta bundle, Epic 8)

## Overview

This document decomposes the delta PRD (FR-41 to FR-84, NFR-22 to NFR-38, amendments AM-30 to AM-41 and AM-59 to AM-67) and the delta architecture (ADR-46 to ADR-60, AM-42 to AM-58, AM-66 and AM-67, which wins over the PRD where it names an amendment) into one new epic, Epic 8, with 54 stories, 11 new execution
waves of the merged plan and 307 acceptance criteria. Paths are relative to `plugins/devops-sdlc/` unless prefixed `repo`. 'ADR-n', 'AM-n' and 'AS-n' are the delta architecture's; 'A1' to 'A16' are the assumptions of the 0.2.0 epics file, and 'org ADR-n' names an id of the organisation plan.

The 0.2.0 bundle (`specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/`, 71 stories, 7 epics, 30 waves, 365 criteria (the baseline of 359 plus six added later: one to Story 6.5 by IR-84 and the rest to Stories 1.2, 4.4 and 7.5)) is not edited by this file; the integration edits below are applied to it in the same change.
Its 71 story ids never change. The section 'Integration with the 0.2.0 epics' lists the exact edits to that bundle, which this change applies, and every
Epic 8 story names the 0.2.0 stories that it depends on.

> Assumption A17 (Epic 8 is additive): Epic 8 adds new scripts, new test modules, new contract files, new skill folders and additive sections of six Epic 4 skills. It changes only the allowed 0.2.0 FR-35 change classes of the retained code (the cap constant, the selection by skill, the judge-snapshot argument and the transition path of `agent_cli.py`, which are the change
> class of PRD AM-59 and AM-67 and architecture AM-45 and ADR-46; the two snapshot constants
> of `prompt_judge.py`; the Epic 8 additions to files that Epics 1 to 4 created) and edits no command, agent, guide or Epic 5 skill, because those do not exist before Epic 5 (A6). Epic 8 therefore joins the 0.1.x additive line and ends on a release point with no
> tag and no version bump: `plugin.json` stays at 0.1.0 until Story 7.3.

> Assumption A18 (epoch order): `component_state.py check --epic n` ranks the epochs 1, 2, 3, 4, 8, 5, 6, 7. Epic 8 is numbered after Epic 7 because ids continue, and it runs after Epic 4 and before Epic 5 (PRD FR-72). Story 8.2 encodes the order. `required(8)` is `required(4)` plus the eleven new
> skills. The check at Epics 1 to 4 tolerates the Epic 8 skills once they are on disk, as ADR-42 does for Epic 4. `check --epic 8` is used only at the landing Story 8.53, because it would fail before the last of the eleven skills exists; every other Epic 8 story ends
> with V9 (`check --epic 4`), except the tail Story 8.54, which runs after Epic 5 and 6 components are on disk and uses the `--epic 7` form of V9 (IR-64).

> Assumption A19 (single writer and files that do not exist yet): A6 holds: a file has one writer per wave and a chain of stories writes it in order. Epic 8 may edit only files that exist before it starts. The guides (Story 5.4), the agents (5.5 to 5.8), the commands (5.9 to 5.18), the Epic 5 ADAPT
> skills, `fr_nfr_gate.py` and `tests/scenarios.json` (6.1) are created later. Their required changes are therefore written as acceptance-criteria additions to the named 0.2.0 stories in the Integration section, and the scenario catalog
> additions are the tail Story 8.54, which depends on Story 6.6.

> Assumption A20 (size of a story): A story is sized to pass the full plugin CI alone: V1 with 100 percent branch coverage of every script that it touches, V2 to V8, and the structural tests. An engineer-day is one focused working day of one engineer, including the CI run and review, with no waiting
> for outside parties. A skill story is bounded by the byte bound of the architecture, so no skill story writes more than 34,000 bytes of text, and a story has at most 9 acceptance criteria, the limit of the 0.2.0 bundle (Story 8.2 has 9; every other Epic 8 story has at most 8).

> Assumption A21 (adapting outside content): A skill story that adapts outside text first reads the SKILL.md bodies of its sources, then records the rubric result (research-external-plugins.md) and the verdict. It copies only from a source whose licence is on the allow-list (MIT, Apache-2.0,
> BSD-2-Clause, BSD-3-Clause, ISC). A source under MPL-2.0 or CC-BY-4.0 is a link only without a written reason. Each adapted block gets a header comment with the source URL, the commit SHA, the licence and the change; the notice text is written once, by
> Story 8.50, so no chain of writers runs through the skills.

> Assumption A22 (offline unit tests): No unit test of Epic 8 needs the network. Fixtures are generated at test time (A16 of the base bundle); the stored fixtures are the CRD schemas of Story 8.14, the recorded runner outputs of Stories 8.16 to 8.19 and a few small profile directories, together
> under 120 files and 600,000 bytes (NFR-29). Steps that need the network, such as taking the commit and tree hash of Story 8.29, are named in the story and are not part of any test.

> Assumption A23 (open items of the PRD answered): The PRD's `?` items take the recommended option. The data-state field of FR-41 is stored as `data_state` in the catalog, because the architecture already uses `state` for the lifecycle (defined, after-spike, deferred); the PRD text is amended in place (AM-65, finding F-1). The Perses kinds are added to the G2 families only if
> the chart renders them; the Vector test tool pin is confirmed in Story 8.19 or deferred in `degrade_notes`. The Cloudflare MCP server may have no container image; Story
> 8.33 then records the deferral (finding F-3).

> Assumption A24 (no hook in the plugin tree): The 0.2.0 tree and bundle contain no `hooks/` folder and no PreToolUse entry, and the retained `agent_cli.validate_plugin_manifest` refuses a plugin root that holds `hooks`, `.mcp.json`, `.lsp.json` or `monitors`. Epic 8 therefore ships no hook file (ADR-60, AM-66). Story 8.30 adds `mcp_guard.py config`, which prints the PreToolUse entry,
> the project `.mcp.json` and the deny entries; Story 8.34 adds the `mcp-check` route to `devops_k8s.py`; the integration edit of Story 5.9 makes `do-sdlc-setup` write the three outputs into the git-ignored `.claude/settings.local.json` and `.mcp.json` (finding F-2). Until setup has run no server is started, so nothing is unguarded.
> Amendment (2026-12-24): the plugin now ships one hook, the `SessionStart` hook that prints the safety rules (ADR-60, amendment). It is no guard and no PreToolUse entry; the rest of A24 holds.

## Verification Kit

Every story ends with V1 to V8 of the 0.2.0 verification kit from the repository root. Epic 8 adds one more item, and each story adds its own command.

| Id  | Command                                                                                                                                                                                                                                                                  |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| V9  | `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic N`, where N is the epic of the release point of the wave: 4 before the Epic 5 cutover, then 5, 6 or 7, and 7 from W38 on (the additive-line check with the Epic 8 skills tolerated; Story 8.53 alone uses `--epic 8`); it prints `CORPUS`, the bytes of each skill and `SNAPSHOT` against the bounds of ADR-46 |

Stories 8.1 and 8.2 end with V1 to V8 only, because V9 is changed by them.

V9 with `--epic 4` applies only before the Epic 5 cutover. From the Epic 5 cutover, each wave runs V9 with the `--epic` of its own release point (5, 6 or 7), as the row above defines, and the waves from W38 (Story 7.1) onward, W40 (Stories 7.3 and 7.4) included, run `check --epic 7`, because the components retired by Epic 7 are missing from the Epic 4 roster and `--epic 4` exits 1 by design.

## Epic List

The 0.2.0 epic list is kept. One epic is added:

- **8 Infrastructure component skills, best practices, companions and MCP**: User outcome: the 37 infrastructure components of the organisation plan are covered by eleven new skills and six extended skills, a component catalog with selection, ten new scripts with 14 test modules, proofs for the
  host, the add-ons, the data tier, the observability pipeline and the drills, a best-practice catalog with its reviewer rules, one pinned companion, and three pinned MCP servers behind a guard; Stories: 8.1 to 8.54; FRs and NFRs: FR-41 to FR-84, NFR-22 to NFR-38; Release point: yes, 0.1.x (additive,
  Stories 8.1 to 8.53), with the tail Story 8.54 in W39, inside the Epic 7 line (Story 7.5 depends on it)

## Wave Plan

Epic 8 has 11 waves when its dependencies on the 0.2.0 stories are taken as met (the waves are named E1 to E11). Stories of one wave have disjoint files, and where two stories share a file a dependency orders them (checked by the generator of this file and restated in Validation). Story 8.54 is
outside the table because it depends on Story 6.6.

| Wave | Stories                                                          |
| ---- | ---------------------------------------------------------------- |
| E1   | 8.1, 8.3, 8.10                                                   |
| E2   | 8.2, 8.4, 8.11, 8.12, 8.13                                       |
| E3   | 8.5, 8.28, 8.30                                                  |
| E4   | 8.6, 8.29, 8.31                                                  |
| E5   | 8.7, 8.8, 8.9, 8.23, 8.24, 8.32                                  |
| E6   | 8.14, 8.16, 8.21, 8.22, 8.25, 8.33, 8.35, 8.45, 8.46, 8.47, 8.48 |
| E7   | 8.15, 8.17, 8.18, 8.19, 8.26, 8.34                               |
| E8   | 8.20, 8.27, 8.36, 8.41, 8.42, 8.43, 8.44                         |
| E9   | 8.37, 8.39, 8.40, 8.49, 8.52                                     |
| E10  | 8.38, 8.50, 8.51                                                 |
| E11  | 8.53                                                             |

Merged with the 0.2.0 plan the order is W1 to W12 of 0.2.0 unchanged, then the 11 Epic 8 waves as W13 to W23, then the 0.2.0 waves W13 to W30 renumbered W24 to W41, with Story 8.54 added to W39, after Story 7.1 (W38). The merged plan has 41 waves.

| Merged wave | Stories                                                          |
| ----------- | ---------------------------------------------------------------- |
| W1          | 1.1, 1.4, 1.7, 2.10                                              |
| W2          | 1.2, 1.8, 1.14                                                   |
| W3          | 1.3, 1.5, 1.10, 1.15, 2.1                                        |
| W4          | 1.6, 1.9, 1.11, 1.12, 1.16, 1.17, 2.2, 2.5, 2.7, 2.8             |
| W5          | 1.13, 2.3, 2.9, 2.11, 3.5, 4.1                                   |
| W6          | 2.4, 2.6, 4.3                                                    |
| W7          | 3.1, 4.4, 4.5                                                    |
| W8          | 3.2                                                              |
| W9          | 3.3                                                              |
| W10         | 3.4, 3.7                                                         |
| W11         | 3.6                                                              |
| W12         | 4.2                                                              |
| W13         | 8.1, 8.3, 8.10                                                   |
| W14         | 8.2, 8.4, 8.11, 8.12, 8.13                                       |
| W15         | 8.5, 8.28, 8.30                                                  |
| W16         | 8.6, 8.29, 8.31                                                  |
| W17         | 8.7, 8.8, 8.9, 8.23, 8.24, 8.32                                  |
| W18         | 8.14, 8.16, 8.21, 8.22, 8.25, 8.33, 8.35, 8.45, 8.46, 8.47, 8.48 |
| W19         | 8.15, 8.17, 8.18, 8.19, 8.26, 8.34                               |
| W20         | 8.20, 8.27, 8.36, 8.41, 8.42, 8.43, 8.44                         |
| W21         | 8.37, 8.39, 8.40, 8.49, 8.52                                     |
| W22         | 8.38, 8.50, 8.51                                                 |
| W23         | 8.53                                                             |
| W24         | 5.1, 5.2, 5.3, 5.5                                               |
| W25         | 5.4, 5.6                                                         |
| W26         | 5.7, 5.8, 5.9                                                    |
| W27         | 5.10                                                             |
| W28         | 5.11                                                             |
| W29         | 5.12                                                             |
| W30         | 5.13                                                             |
| W31         | 5.14                                                             |
| W32         | 5.15                                                             |
| W33         | 5.16                                                             |
| W34         | 5.17                                                             |
| W35         | 5.18                                                             |
| W36         | 6.1, 6.2, 6.3                                                    |
| W37         | 6.4, 6.5, 6.6, 6.7, 6.8                                          |
| W38         | 7.1                                                              |
| W39         | 7.2, 8.54                                                        |
| W40         | 7.3, 7.4                                                         |
| W41         | 7.5                                                              |

## Architecture deliverable map

| Deliverable                                                                                                                                                         | Stories                                                                              |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| Catalog file and `component_catalog.py` (validate, show, guide-rows, select, budget)                                                                                | 8.5, 8.6, 8.7                                                                        |
| ADR-46 bounds: `agent_cli.py` cap and selection reader, `component_state.py` roster, ceilings and `budget`, `prompt_judge.py` snapshot constants, manifest          | 8.1, 8.2                                                                             |
| Profile keys (catalog, proof, drill, cost, runner, companions, best practices, MCP)                                                                                 | 8.3, 8.4                                                                             |
| Structural tests: coverage, apply rules, version literals, org findings                                                                                             | 8.8, 8.51                                                                            |
| Version pinning of components and allowlist forms                                                                                                                   | 8.9, 8.10                                                                            |
| Proof scripts `host_check`, `cost_check`, `drill_evidence`, `addon_proof`, `datatier_proof`, `pipeline_proof`                                                       | 8.11, 8.12, 8.13, 8.16, 8.17, 8.18, 8.19                                             |
| QA rows G2 families, G7-host, R5, R5-cluster, R6, R7, DE, cost, order and budget                                                                                    | 8.14, 8.15, 8.20                                                                     |
| Fixtures workflow jobs and the runner-fit measurement                                                                                                               | 8.17, 8.52, 8.53                                                                     |
| `contract_check`, `scale_select`, `discovery` extensions                                                                                                            | 8.21, 8.22, 8.23                                                                     |
| `best-practices.yml`, `best_practice.py` and the reviewer-facing skill                                                                                              | 8.24, 8.25, 8.26, 8.27                                                               |
| fr-nfr-reviewer change and the reviewer division (agent files and `fr_nfr_gate.py`)                                                                                 | 8.24 (the script); the agent text is an addition to Stories 5.5 to 5.7 (Integration) |
| `companion_check.py`, the `companions` list and the X-17 pin                                                                                                        | 8.28, 8.29                                                                           |
| `mcp-servers.yml`, `mcp_guard.py` (instances, `config`, `hook`), the three server pins, the `mcp-check` route, the setup edit of Story 5.9 and the refusal scenario | 8.30, 8.31, 8.32, 8.33, 8.34, 8.54                                                   |
| Run record extensions                                                                                                                                               | 8.35                                                                                 |
| Eleven new skills                                                                                                                                                   | 8.27, 8.36, 8.37, 8.38, 8.39, 8.40 (two), 8.41, 8.42, 8.43, 8.44                     |
| Six extended Epic 4 skills                                                                                                                                          | 8.42 (feature-flags), 8.45, 8.46 (two), 8.47, 8.48                                   |
| `k8s-static-gates` and `k8s-qa` additions                                                                                                                           | 8.49                                                                                 |
| `THIRD_PARTY_NOTICES.md` and the notices test                                                                                                                       | 8.50                                                                                 |
| Docs `component-catalog.md`, `org-plan-findings.md`, `companions.md`, `epic-8-measurements.md`                                                                      | 8.29, 8.51, 8.53                                                                     |
| Scenario catalog additions, pinned counts and the Epic 8 landing                                                                                                    | 8.53, 8.54                                                                           |

## Adapted-source review map

Each source is reviewed against the rubric of `research-external-plugins.md` in the story that adapts it (FR-84). The licence of each source is confirmed in that story from the licence file of the pinned commit and is not assumed here.

| Source                                                                                           | Verdict (research)                                             | Review story           |
| ------------------------------------------------------------------------------------------------ | -------------------------------------------------------------- | ---------------------- |
| X-07 Pulumi agent-skills                                                                         | ADAPT                                                          | 8.36, 8.39             |
| X-09 cloudflare-one                                                                              | ADAPT                                                          | 8.39                   |
| X-12 grafana k6                                                                                  | ADAPT                                                          | 8.42                   |
| X-13 VictoriaMetrics                                                                             | ADAPT                                                          | 8.41                   |
| X-18 nitinjain999 platform-skills (cluster-upgrade, backup-dr, helmchart, supply-chain, rollout) | ADAPT                                                          | 8.38, 8.45, 8.46, 8.47 |
| X-21 laurigates OpenFeature and GO Feature Flag                                                  | ADAPT                                                          | 8.42                   |
| X-22 Tilt                                                                                        | REFERENCE (last activity not verified, gate M); no text copied | 8.48                   |
| X-17 LukasNiessen kubernetes-skill                                                               | ADOPT as companion (tier T0); the checklist is also adapted    | 8.29, 8.45             |
| X-25 Argo CD MCP server                                                                          | pinned under the guard                                         | 8.31                   |
| X-26 Kubernetes MCP server                                                                       | pinned under the guard                                         | 8.32                   |
| X-10 Cloudflare MCP server                                                                       | pinned under the guard, or deferred                            | 8.33                   |

## FR and NFR Coverage Map

Every FR from FR-41 to FR-84 and every NFR from NFR-22 to NFR-38 is traced by at least one story. The map is computed from the Traces line of each story.

| Requirement | Stories                                                                                                                     |
| ----------- | --------------------------------------------------------------------------------------------------------------------------- |
| FR-41       | 8.5, 8.6, 8.51                                                                                                              |
| FR-42       | 8.5, 8.8, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48, 8.53                                |
| FR-43       | 8.6, 8.8, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48                                      |
| FR-44       | 8.8, 8.10, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48                                     |
| FR-45       | 8.7, 8.8, 8.9, 8.16, 8.21, 8.40, 8.41, 8.45, 8.48                                                                           |
| FR-46       | 8.3, 8.12, 8.15, 8.22, 8.36, 8.37                                                                                           |
| FR-47       | 8.8                                                                                                                         |
| FR-48       | 8.8, 8.21, 8.38, 8.43, 8.46                                                                                                 |
| FR-49       | 8.6, 8.8, 8.36, 8.38, 8.39, 8.43, 8.44, 8.47                                                                                |
| FR-50       | 8.8, 8.41, 8.42, 8.44                                                                                                       |
| FR-51       | 8.8, 8.39, 8.47                                                                                                             |
| FR-52       | 8.8, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48                                           |
| FR-53       | 8.36                                                                                                                        |
| FR-54       | 8.37, 8.38                                                                                                                  |
| FR-55       | 8.39, 8.40                                                                                                                  |
| FR-56       | 8.40, 8.45, 8.46                                                                                                            |
| FR-57       | 8.47                                                                                                                        |
| FR-58       | 8.41, 8.42                                                                                                                  |
| FR-59       | 8.43, 8.44                                                                                                                  |
| FR-60       | 8.45, 8.46, 8.48                                                                                                            |
| FR-61       | 8.3, 8.5, 8.6, 8.14, 8.15, 8.21, 8.49                                                                                       |
| FR-62       | 8.3, 8.10, 8.11, 8.15, 8.37, 8.49                                                                                           |
| FR-63       | 8.3, 8.6, 8.16, 8.17, 8.49, 8.52                                                                                            |
| FR-64       | 8.18, 8.43, 8.44, 8.49, 8.52                                                                                                |
| FR-65       | 8.19, 8.41, 8.42, 8.49, 8.52                                                                                                |
| FR-66       | 8.3, 8.6, 8.10, 8.13, 8.18, 8.20, 8.38, 8.43, 8.49                                                                          |
| FR-67       | 8.3, 8.7, 8.20, 8.21, 8.22, 8.23, 8.35                                                                                      |
| FR-68       | 8.5, 8.8, 8.27, 8.28, 8.49                                                                                                  |
| FR-69       | 8.1, 8.2                                                                                                                    |
| FR-70       | 8.3, 8.6, 8.7, 8.40, 8.44, 8.51                                                                                             |
| FR-71       | 8.44, 8.54                                                                                                                  |
| FR-72       | 8.2, 8.3, 8.4, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48, 8.50, 8.51, 8.53               |
| FR-73       | 8.4, 8.23, 8.28, 8.29                                                                                                       |
| FR-74       | 8.29, 8.36, 8.38, 8.39, 8.41, 8.42, 8.45, 8.46, 8.47, 8.48, 8.50                                                            |
| FR-75       | 8.1, 8.28, 8.29, 8.34, 8.54                                                                                                 |
| FR-76       | 8.4, 8.24, 8.25, 8.26, 8.27                                                                                                 |
| FR-77       | 8.24, 8.25, 8.27, 8.35, 8.54                                                                                                |
| FR-78       | 8.24, 8.25, 8.26, 8.27                                                                                                      |
| FR-79       | 8.4, 8.30, 8.31, 8.32, 8.33, 8.34                                                                                           |
| FR-80       | 8.30, 8.31, 8.32, 8.33, 8.34, 8.49                                                                                          |
| FR-81       | 8.4, 8.10, 8.23, 8.30, 8.31, 8.32, 8.33, 8.34, 8.35                                                                         |
| FR-82       | 8.30, 8.34, 8.35                                                                                                            |
| FR-83       | 8.30, 8.31, 8.32, 8.33, 8.34, 8.54                                                                                          |
| FR-84       | 8.4, 8.28, 8.29, 8.30, 8.31, 8.32, 8.33, 8.36, 8.38, 8.39, 8.41, 8.42, 8.45, 8.46, 8.47, 8.48, 8.50                         |
| NFR-22      | 8.5, 8.6, 8.14, 8.24, 8.25, 8.26, 8.30, 8.53                                                                                |
| NFR-23      | 8.2, 8.8, 8.27, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48, 8.49                          |
| NFR-24      | 8.5, 8.6, 8.8, 8.9, 8.25, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48, 8.49, 8.52          |
| NFR-25      | 8.8, 8.10, 8.11, 8.13, 8.27, 8.34, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48, 8.51, 8.54 |
| NFR-26      | 8.1, 8.2, 8.34, 8.53, 8.54                                                                                                  |
| NFR-27      | 8.3, 8.7, 8.16, 8.17, 8.19, 8.20, 8.52                                                                                      |
| NFR-28      | 8.11, 8.14, 8.15, 8.16, 8.18, 8.19, 8.20, 8.52                                                                              |
| NFR-29      | 8.2, 8.14, 8.53                                                                                                             |
| NFR-30      | 8.3, 8.12, 8.15                                                                                                             |
| NFR-31      | 8.3, 8.13                                                                                                                   |
| NFR-32      | 8.3, 8.5, 8.7, 8.9, 8.11, 8.12, 8.13, 8.15, 8.17, 8.18, 8.19, 8.20, 8.21, 8.22, 8.23, 8.24, 8.28, 8.30, 8.35                |
| NFR-33      | 8.3, 8.7, 8.13, 8.23, 8.40                                                                                                  |
| NFR-34      | 8.1, 8.2, 8.17, 8.27, 8.36, 8.37, 8.38, 8.39, 8.40, 8.41, 8.42, 8.43, 8.44, 8.45, 8.46, 8.47, 8.48, 8.49, 8.53              |
| NFR-35      | 8.28, 8.30, 8.33                                                                                                            |
| NFR-36      | 8.24, 8.26                                                                                                                  |
| NFR-37      | 8.1, 8.2, 8.53                                                                                                              |
| NFR-38      | 8.4, 8.10, 8.28, 8.30, 8.31, 8.32, 8.33, 8.34, 8.35, 8.36, 8.38, 8.39, 8.41, 8.42, 8.45, 8.46, 8.47, 8.48, 8.50             |

## Epic 8: Infrastructure component skills, best practices, companions and MCP

Goal: the plugin knows the 37 components of the organisation plan, selects the owning skill for a change, proves a change with the right rows, applies a catalog of best-practice rules at review, uses one pinned companion in interactive sessions only, and can use three pinned MCP servers that read
shared targets and write only to the local context. The plugin authors and verifies; CI, Argo CD, the organisation GitHub App or a human applies (AM-42).

The stories are in dependency order inside these groups: Budget (8.1, 8.2), Profile (8.3, 8.4), Catalog (8.5 to 8.10), Proofs (8.11 to 8.23), Best practices (8.24 to 8.27), Companions (8.28, 8.29), MCP (8.30 to 8.35), Skills (8.36 to 8.49) and Close-out (8.50 to 8.54).

### Story 8.1: Agent CLI: raised corpus cap and selection by skill (ADR-46)

As a plugin maintainer,
I want the retained agent CLI to read the whole corpus up to a raised cap for the judge snapshot and to read only the skills a session selects,
So that the 37-component corpus fits the judge snapshot while no working session comes near the context window.

**Acceptance Criteria:**

- **Given** `scripts/agent_cli.py` with `MAX_CONTEXT = 600_000` and the ADR-46 derivation (the peak ceiling 878,000 plus an allowance of 8,000 bytes for chunk headers and the stage prompt, rounded up), **When** this story ends, **Then** the constant is `890_000`, no other constant of the module
  changes, the whole-corpus read is reachable only through an explicit judge-snapshot argument or the transition path of the third criterion and is capped at that value, and every retained test that pins the old cap reads `adapter.MAX_CONTEXT` (raising the cap is an allowed 0.2.0 FR-35 change class) (FR-69, NFR-34)
- **Given** a selection document (a JSON object that names the stage command, the agent file, the guides and the skill folders that a run selected), **When** `read_plugin_components` is called with it, **Then** it reads the fixed part and exactly the selected skill files, the byte count of every
  unselected skill is 0 (a fixture run with one selected skill proves it) and an unknown skill name exits 1 with the name in the message (NFR-37)
- **Given** a call that passes a selection document, **When** the composed request that `agent_cli.py` builds for the session (the selected files with their chunk headers plus every prompt text appended to them) is above the session ceiling of 540,000 bytes, **Then** the call is refused with a message that names ADR-46 and the per-session ceiling; a fixture whose composed
  request is exactly 540,000 bytes passes, one of 540,001 bytes fails (also when the selected files alone are below 540,000 and the appended prompt text pushes the request over), and a tree of 890,000 bytes passes on the judge-snapshot path while 890,001
  fails both (NFR-37, NFR-34)
- **Given** a call that passes neither a selection nor the judge-snapshot argument (the transition path of ADR-46 Statement 4, AM-67), **When** the corpus is above 540,000 bytes, **Then** the whole-corpus read stays capped at `MAX_CONTEXT`, the retained tests `test_complete_shipped_context_and_all_behavior_requests_fit_byte_limit` and the Story 1.15 test pass the judge-snapshot argument,
  and a fixture tree of 627,604 bytes (the Epic 8 worst case at W20) loads for every retained caller: the retained e2e test, the Story 1.15 test and the 0.1.0 `do-sdlc-qa` evaluation path (NFR-34, NFR-26)
- **Given** a fixture tree with a companion directory beside the plugin root, **When** the explicit-context prompt is built, **Then** the prompt holds 0 bytes of the companion directory, because the reader reads only the plugin's own `commands/`, `agents/` and `skills/` files (FR-75)
- **Given** the changed module, **When** this story is committed, **Then** the commit message states that `AGENT_CLI_SHA256` has a second new record after Story 1.15 (R-25), `.claude-plugin/plugin.json` and its manifest hash are unchanged (0.1.x checkpoint rules, A15), and branch coverage of
  `scripts/agent_cli.py` stays 100% over the new branches (NFR-34)
- **Given** `tests/test_agent_cli.py` and `tests/test_agent_cli_e2e.py`, **When** the V1 gate runs, **Then** `test_complete_shipped_context_and_all_behavior_requests_fit_byte_limit` and every other retained test pass with the changed constant and the new selection tests (NFR-34)

**Files:** `scripts/agent_cli.py`, `tests/test_agent_cli.py`, `tests/test_agent_cli_e2e.py`

**Traces:** FR-69, FR-75, NFR-26, NFR-34, NFR-37

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p 'test_agent_cli*.py'`

**Depends on:** 1.15

### Story 8.2: Component state: Epic 8 roster, ceilings, per-file bounds, `budget` and snapshot bounds (ADR-46)

As a plugin maintainer,
I want `component_state.py` and the prompt judge to know the Epic 8 components, the raised ceilings and the per-session budget,
So that every Epic 8 story proves in its own V1 that the corpus, each skill and the snapshot stay inside the bounds that ADR-46 records.

**Acceptance Criteria:**

- **Given** `tests/component_manifest.json` and the rule that a story which adds a component edits no shared file (A6), **When** this story ends, **Then** the manifest declares once the eleven new skills of Epic 8 with their per-file bounds (`contabo-hosting` 25,000, `k3s-cluster` 17,000,
  `cluster-operations` 22,000, `cloudflare-edge` 23,000, `edge-gateway` 12,500, `gitops-platform` 14,000, `observability-stack` 24,000, `alert-path` 15,500, `postgres-platform` 18,000, `messaging-and-cache` 12,500, `infrastructure-best-practices` 7,000), the new file bounds of the six extended
  skills (`helm-chart-conventions` 34,000, `progressive-delivery` 25,500, `feature-flags` 20,500, `supply-chain` 32,500, `local-stack` 20,000, `gitops-promotion` 17,000) and the Epic 8 scripts, test modules, contract files and notices file as deliverables (FR-72, NFR-23)
- **Given** the epoch order of the manifest, **When** `required(n)` and `check --epic n` run, **Then** Epic 8 ranks after Epic 4 and before Epic 5 (the order is 1, 2, 3, 4, 8, 5, 6, 7), `required(8)` equals `required(4)` plus the eleven skills, `required(5)` to `required(7)` include them, the eleven
  skills are tolerated at `--epic` 1 to 4 once on disk (ADR-42), and `check --epic 8` exits 1 when a manifest component of Epic 5, 6 or 7 is on disk (FR-72, NFR-26)
- **Given** `component_state.py check` and `budget`, **When** they read the plugin root, **Then** they call `agent_cli.read_plugin_components` with the judge-snapshot argument, and a fixture tree of 627,604 bytes passes `check --epic 4` (ADR-46 Statement 4, AM-67) (NFR-34, NFR-26)
- **Given** the corpus ceilings of Story 1.15, **When** `check` runs on a fixture tree, **Then** the additive line is 460,000 while only Epic 4 deliverables are on disk and 746,000 once any Epic 8 deliverable of the manifest is on disk (the first is `scripts/component_catalog.py`, Story 8.5, W15), with the per-file bound of each extended Epic 4 skill raised to its new bound
  from that point; a fixture with an extended Epic 4 skill of 34,000 bytes and no new skill folder passes `check --epic 4` (IR-61); the peak of Epics 5 and 6 is 878,000, the final ceiling is 816,000, `MAX_CONTEXT` read from
  `agent_cli.py` equals 890,000, a tree exactly at a ceiling passes, one byte over exits 1 naming ADR-46, bytes, ceiling and headroom, and a test pins each constant to the ADR-46 figure (FR-69, NFR-34)
- **Given** a skill on disk that is larger than its bound, **When** `check --epic 8` runs, **Then** it prints `CORPUS`, the bytes of each skill, `SNAPSHOT` and the corpus tokens at 5.1, 4.0 and 3.0 bytes per token, and exits 1 naming the skill and its bound when one byte is over (a generated fixture
  proves it) (NFR-23, NFR-34)
- **Given** `component_state.py budget --role <agent> --selection <file>`, **When** it runs on fixture selections, **Then** it prints the bytes of the composed request (the selection plus the prompt text given with `--prompt-file`, a missing prompt file exits 2), the tokens at 3.0, 4.0 and 5.1 bytes per token and the share of the window (`EXPLICIT_CONTEXT_TOKENS = 300_000` is a
  constant of the module), exits 1 above
  540,000 bytes, 0 at exactly 540,000, 1 at 540,001 and 2 on a usage error; a worst-case Enterprise run over two layers (about 225,000 bytes) passes and the whole corpus (890,000 bytes) fails (NFR-37)
- **Given** `tests/prompt_judge.py` with `MAX_SNAPSHOT_BYTES = 4_500_000`, `MAX_FILES = 600` and `expected_artifacts()`, **When** this story ends, **Then** the constants are `6_500_000` and `810` and no other line of the module changes for this purpose, the test of Story 1.14 that pins the two old
  values pins the new ones, and `expected_artifacts()` returns the 0.2.0 total plus one for each Epic 8 skill present, 51 once all eleven are on disk (an allowed 0.2.0 FR-35 change class) (NFR-34, FR-72)
- **Given** the fixture economy rule, **When** `check --epic 8` counts the files and bytes of the Epic 8 fixture globs of the manifest, **Then** it exits 1 above 120 files or 600,000 bytes of stored fixtures and prints both counts (NFR-29)
- **Given** `tests/test_component_state.py`, **When** the V1 gate runs, **Then** every branch of the new code is exercised on fixture trees generated at test time and never committed (A16), and every test passes (NFR-34)

**Files:** `tests/component_state.py`, `tests/component_manifest.json`, `tests/test_component_state.py`, `tests/prompt_judge.py`, `tests/test_prompt_judge.py`

**Traces:** FR-69, FR-72, NFR-23, NFR-26, NFR-29, NFR-34, NFR-37

**Verification:** V1 to V8 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_state.py` and `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic 4`

**Depends on:** 8.1, 1.17

### Story 8.3: Profile v2 validator: catalog, proof, drill, cost and make keys

As a plugin maintainer,
I want `validate_profile.py` to enforce the Epic 8 keys for schema families, conditional gates, phases, drills, cost and runner,
So that an agent cannot loosen a proof, a drill age or the cost cap by editing the profile.

**Acceptance Criteria:**

- **Given** `quality.crd_families` entries (name, group, kinds, `schema_dir`, resolution date), **When** the profile is validated, **Then** a profile that adds a family passes, one that removes a default family, names a `schema_dir` with `..` or an absolute path, or lacks the date exits 1 naming the
  key (the key is tighten-only) (FR-61)
- **Given** `quality.conditional_gates` and `quality.max_qa_minutes`, **When** they are validated, **Then** the default gate list is `[G7-host, R5, R5-cluster, R6, R7, DE]`, a gate may be added and never removed, `max_qa_minutes` defaults to 150 and a higher value exits 1 (NFR-27, FR-67)
- **Given** `components.phase`, `components.decisions`, `components.org_ids_file` and `components.non_component_globs`, **When** they are validated, **Then** a phase outside P0 to P4, a decision path with `..`, an org id file outside the repository and a glob that does not compile each exit 1 naming
  the key (NFR-33, FR-70)
- **Given** `drills.<name>` entries, **When** they are validated, **Then** only the six drill names `pitr-restore`, `node-loss`, `etcd-restore`, `state-export-restore`, `destroy-and-recreate` and `full-rebuild` are accepted, each record holds an `artifact` that is a bare name that matches `^[A-Za-z0-9._-]+$`, a `max_age_days`
  that is a positive integer that may only tighten the floors of the org plan and a `required_from` that is a phase, a drill may hold several records (the manual record from P1 and the weekly record from P3 of `pitr-restore`) and `components` lists catalog ids; each violation exits 1 naming the key (FR-66, NFR-31)
- **Given** the `cost` block and the `runner` block, **When** they are validated, **Then** `cap_usd_incl_vat` above 125 exits 1, `scenario` must be `worst` (a displayed-price scenario exits 1), the price table needs a server price, a second-region fee and an exchange rate, and `runner.vcpu` and
  `runner.memory_gb` are positive numbers (NFR-30, FR-46)
- **Given** the new `make.*` keys `host_static`, `addon_proof`, `datatier_proof`, `pipeline_proof` and `drill_evidence`, **When** they are validated, **Then** a target name passes and a raw command (a space, a shell metacharacter or a path) in its place exits 1; `schema_version` stays 2 (NFR-32,
  FR-62, FR-63)
- **Given** `docs/profile-schema-v2.md` and `tests/test_validate_profile.py`, **When** the V1 gate runs, **Then** the document lists each new key with its rule, and line and branch coverage of `scripts/validate_profile.py` stays 100% (FR-72)

**Files:** `scripts/validate_profile.py`, `tests/test_validate_profile.py`, `tests/fixtures/profiles/infra/`, `docs/profile-schema-v2.md`

**Traces:** FR-46, FR-61, FR-62, FR-63, FR-66, FR-67, FR-70, FR-72, NFR-27, NFR-30, NFR-31, NFR-32, NFR-33

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_validate_profile.py`

**Depends on:** 1.16

### Story 8.4: Profile v2 validator: companions, best-practice and MCP keys

As a plugin maintainer,
I want `validate_profile.py` to reject unsafe companion pins, any best-practice waiver and any literal credential in an MCP declaration,
So that outside content and MCP servers cannot enter a repository without a pin, a review record and a variable name instead of a secret.

**Acceptance Criteria:**

- **Given** a `companions` list, **When** the profile is validated, **Then** an entry with `name`, an HTTPS `source`, a 40-hex `commit`, a 64-hex `tree_sha256`, an allow-list `licence`, `skills_allow`, `tier` T0, `reviewed_on` and `reviewed_by` passes, and each of a tag, a branch, a short
  hash, a missing field, a tier T1 or T2, a licence off the list (MPL-2.0 and CC-BY-4.0 pass only with a written `licence_reason`) and any of the keys `hooks`, `mcp` and `bin` exits 1 naming the entry and the key (FR-73, FR-84)
- **Given** the `best_practices` block, **When** it is validated, **Then** `catalog` must equal `contract/best-practices.yml`, `min_blocking_severity` is a known severity, and `waivers` must be an empty list (a non-empty list exits 1 because no waiver exists) (FR-76, NFR-38)
- **Given** `mcp.servers` entries, **When** they are validated, **Then** `id` is one of `argocd`, `kubernetes` and `cloudflare`, `context` is a subset of `local`, `rehearsal`, `main` and `cloudflare-account`, `credential_env` holds variable names that match `^[A-Z][A-Z0-9_]*$`, `credential_path` is `proxy`, and an unknown id, a `credential_path` other than `proxy` (`launcher` is deferred), a
  path to a credential file and a literal token pattern in any `mcp` key each exit 1 naming the key and never echoing the value (FR-79, FR-81, NFR-38)
- **Given** a profile that lists no companion and no MCP server, **When** it is validated, **Then** it passes unchanged and nothing is started, so the keys stay optional (schema version 2) (FR-79)
- **Given** `docs/profile-schema-v2.md` and the validator tests, **When** the V1 gate runs, **Then** the document describes the three blocks and line and branch coverage of `scripts/validate_profile.py` stays 100% (FR-72)

**Files:** `scripts/validate_profile.py`, `tests/test_validate_profile.py`, `tests/fixtures/profiles/companions/`, `tests/fixtures/profiles/mcp/`, `docs/profile-schema-v2.md`

**Traces:** FR-72, FR-73, FR-76, FR-79, FR-81, FR-84, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_validate_profile.py`

**Depends on:** 8.3

### Story 8.5: `component_catalog.py`: schema, `validate`, `show` and `guide-rows`

As a plugin maintainer,
I want a stdlib script that reads and validates the component catalog,
So that every later skill and test has one checked source of component facts.

**Acceptance Criteria:**

- **Given** the catalog schema of ADR-47 (`catalog_version`, `crd_families`, `non_component_globs` and one entry per component with the keys of the schema table), **When** `validate` reads a generated catalog, **Then** an unknown key and a missing key exit 1 naming the entry, an entry may not hold a
  version-shaped literal in any field, and the shipped file uses the restricted YAML reader of Story 1.2 with no new parser or dependency (FR-41, NFR-24)
- **Given** generated catalogs mutated at test time (at least twelve cases, none committed), **When** `validate` runs on each, **Then** each exits 1 with the offending id in the message: a missing component, an extra component, two entries for one id, an `owning_skill` that is not in the roster of
  the manifest, an `owning_skill` whose folder is missing under `--require-skills`, an empty `proof`, an `H` need without `apply_owner`, an `H` owner of `agent`, a `-` need without a reason, a glob that matches nothing in the fixture layout, a glob that matches a `non_component_globs` path and a
  `kinds` entry that no family lists (FR-41, FR-61)
- **Given** the closed proof set (G1 to G8, `G7-pulumi`, `G7-host`, R1 to R4, RS, R5, `R5-cluster`, R6, R7, DE and the drill names of the profile `drills` map), **When** a proof or drill name is outside it, **Then** `validate` exits 1 naming it, and a generated catalog in which a component has only
  `H` needs except N9 passes, as do an empty `after_spike` and an empty `kinds` (FR-41, FR-42)
- **Given** `validate --org-export FILE`, **When** an entry cites an org id that the file does not list, **Then** it exits 1 naming the id, and an entry that cites only listed ids passes (NFR-22)
- **Given** `show C-nn` and `guide-rows`, **When** they run, **Then** `show` prints the catalog fields of one component only (no procedure text) and exits 1 for an unknown id, and `guide-rows` prints one decision-guide triage row for each owning skill with its component ids, derived from the folder
  roster and never from a literal count (FR-41, FR-68)
- **Given** the exit codes, **When** any subcommand is called wrongly, **Then** 0 means valid, 1 invalid and 2 a usage error, `validate` prints `VALID: <n> components, <m> layers` on success, and the module is stdlib only, takes an argument vector and never uses a shell (NFR-32)
- **Given** `tests/test_component_catalog.py`, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/component_catalog.py` is 100% and every test passes (NFR-32)

**Files:** `scripts/component_catalog.py`, `tests/test_component_catalog.py`

**Traces:** FR-41, FR-42, FR-61, FR-68, NFR-22, NFR-24, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_catalog.py`

**Depends on:** 8.2, 8.3, 1.2

### Story 8.6: Shipped component catalog: 37 components in 8 layers and the org id list

As a plugin maintainer,
I want `contract/component-catalog.yml` with one entry for each of C-01 to C-37 and the list of org ids it cites,
So that the machine-readable form of the research matrix exists and cannot drift from it.

**Acceptance Criteria:**

- **Given** the shipped catalog, **When** `component_catalog.py validate` runs on it, **Then** it prints `VALID: 37 components, 8 layers` (L1 4, L2 5, L3 6, L4 4, L5 3, L6 6, L7 5, L8 4), every id from C-01 to C-37 appears once, each entry has exactly one owning skill of the architecture table and
  the file holds no version literal (FR-41, NFR-22, NFR-24)
- **Given** the need matrix of `research.md`, **When** the catalog needs are counted, **Then** they equal the matrix cell for cell: 331 applicable need lines and 39 `-` cells (N3 14, N6 24, N8 1), every `-` has a reason, every `H` need has an apply owner from `ci`, `argo-cd`, `org-app`, `human` and
  `local`, and a test fails when one cell differs (FR-41, FR-43)
- **Given** the `proof`, `drills` and `addons` fields, **When** they are read, **Then** `proof` equals the architecture table (for example C-08 lists `G7-host`, `R5-cluster` and `DE etcd-restore`), the drills map to C-03 (`full-rebuild`, `state-export-restore`), C-05 (`node-loss`), C-06
  (`destroy-and-recreate`), C-08 (`etcd-restore`), C-29 and C-31 (`pitr-restore`), and `addons` lists the `versions.yaml` keys that select R5 for C-11, C-14 to C-17, C-19 to C-21, C-23 and C-25 to C-27 (C-14 and C-23 are the two that the PRD range missed), the data-tier components use R6 for install
  and upgrade, and the field is empty for C-01 to C-06, C-08, C-10, C-12, C-13 and C-22 (FR-41, FR-63, FR-66)
- **Given** the five components with an undecided choice, **When** their entries are read, **Then** C-14 (edge spike E26), C-31 (backup plugin E31), C-03 (state home S39.4), C-04 (mail relay S39.5) and C-23 (flag relay P0 decision) have `state: after-spike` and a decision record id, and every other
  component is `defined`; the PRD data-state meaning (`none`, `rebuilt-from-git`, `backed-up`, `accepted-loss`) is held in the field `data_state` because the architecture uses `state` for the lifecycle (FR-70, FR-49)
- **Given** `crd_families` and `non_component_globs`, **When** they are read, **Then** the twelve default G2 families (the seven 0.2.0 families, widened, and Argo CD, cert-manager, system-upgrade-controller, the VictoriaMetrics operator and Perses) and the docs, tests and workflow globs that belong
  to no component are present, and the globs follow the repository layout of the org plan with `tentative_globs` where the layout is not yet fixed (R-27; see the build amendment of Story 8.6) (FR-61, FR-41)
- **Given** `tests/fixtures/org-plan-ids.txt` copied from the org plan export recorded in `research.md`, **When** `validate --org-export` runs on the catalog, **Then** it exits 0 with no unknown id (FR, ADR, epic and story ids), and a copy of the catalog with one invented story id exits 1 naming it
  (NFR-22)
- **Given** `tests/test_component_catalog.py` and `tests/test_org_findings.py`, **When** the V1 gate runs, **Then** the shipped-file tests, the matrix equality test and the org id test pass (NFR-22)

**Files:** `contract/component-catalog.yml`, `scripts/component_catalog.py` (amendment), `tests/fixtures/org-plan-ids.txt`, `tests/test_component_catalog.py`, `tests/test_org_findings.py`

**Traces:** FR-41, FR-43, FR-49, FR-61, FR-63, FR-66, FR-70, NFR-22, NFR-24

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_catalog.py` and `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/component_catalog.py validate plugins/devops-sdlc/contract/component-catalog.yml`

**Depends on:** 8.5

### Story 8.7: `component_catalog.py`: `select`, `budget` and decision records

As a platform engineer,
I want the catalog to map a diff to components, proofs, owning skills and open decisions,
So that a platform-repository run loads only the skills it needs and stops on an undecided spike.

**Acceptance Criteria:**

- **Given** `select --diff BASE..HEAD` or `--changes FILE` on diff fixtures built in temporary git repositories, **When** it runs, **Then** it prints sorted, deterministic JSON with the selected components, for each its owning skill, applicable needs, apply owners, required proofs and drills, human
  steps and `after_spike` entries, and the paths that match no component and are not on the allow list (`unowned`), and exits 1 when `unowned` is not empty (FR-67)
- **Given** a diff of `platform/addons/cert-manager/values.yaml`, **When** `select` runs, **Then** it selects C-15 with the catalog proofs G2 and R5; a docs-only diff selects nothing and says `no component`; a path matched by two components selects both; a deleted file selects the component it
  belonged to by reading the base ref (FR-67)
- **Given** base and head `platform/versions.yaml`, **When** a pin key changed, **Then** the catalog `addons` field maps the key to its components plus C-17, two changed add-on pins select both components, and the one-add-on refusal is left to `lint-deploy-diff` (Story 8.21) (FR-45, FR-67)
- **Given** `--hints C-nn,...`, **When** a hint is given, **Then** it is added to the selection, the diff wins on a conflict, and an unknown id exits 2 (FR-67)
- **Given** a selected component with `state: after-spike` and `components.decisions`, **When** the decision record file is missing or lacks a `Status: accepted` line, **Then** the output marks the component `blocked_by_spike` with the spike named and the maintainer as owner, a change that does not
  depend on the choice is not blocked, and the same input with the record present is not blocked; two runs give identical output (FR-70, NFR-33)
- **Given** `budget --selection FILE`, **When** it sums the QA budgets of the selected proofs (G1 to G8 15, R1 20, R2 15, RS 15, R5 25 per add-on, `R5-cluster` 40, R6 25 per proof, R7 12, R3 30, R4 5, DE 2 minutes), **Then** it exits 0 within `quality.max_qa_minutes` and 1 above it with the
  instruction to split the pull request, and the worst case of all rows is about 202 minutes (NFR-27, FR-67; the budget constants give 204 in the code, traced in the Story 8.7 amendment)
- **Given** `tests/test_component_catalog.py`, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/component_catalog.py` stays 100% (NFR-32)

**Files:** `scripts/component_catalog.py`, `tests/test_component_catalog.py`

**Traces:** FR-45, FR-67, FR-70, NFR-27, NFR-32, NFR-33

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_catalog.py`

**Depends on:** 8.6, 1.12

### Story 8.8: Structural tests: component coverage, apply rules and version literals

As a plugin maintainer,
I want three structural tests over the skills and the catalog,
So that a skill cannot drift from the catalog, tell an agent to apply, or copy a version number.

**Acceptance Criteria:**

- **Given** the catalog and the skill folders, **When** `test_component_coverage.py` runs, **Then** every owning skill has one section `### C-nn <name>` per owned component with one line for each of N1 to N10 (`N<k> (Y):`, `N<k> (H):` or `N<k> (-): <reason>`), one `Apply owner:` line and one
  `Proof:` line equal to the catalog, no skill is a second owner, a component skill that owns nothing fails, and a skill that is retiring owns no component (FR-42)
- **Given** fixture skills generated at test time, **When** the test runs on each, **Then** a second owner, a missing section (after Story 8.53), a missing `Proof:` line, an empty `N5` line, a `-` need that the catalog marks `Y` (and the reverse) and a need line with prose but no path, rule and evidence each fail
  naming the component, and an `H` line for N1 of C-05 that names the first-boot script and CI as owner passes (FR-42, FR-43)
- **Given** the statement patterns of FR-47 to FR-52, **When** the test runs on fixtures, **Then** an N4 line must name a read-only source and no write verb, an N5 line must name the previous-pin rule and the revert path, every `backed-up` component has the five items of N6, C-33 may not claim a
  backup, an N7 line names a rule or dashboard path and a signal, every N9 table row has an owner role, every N8 line states the secret form (a SealedSecret or a variable name, never a value), the token scope, the network policy and the supply-chain rule of FR-51, and a fixture that breaks one rule fails naming it (FR-47, FR-48, FR-49, FR-50, FR-51, FR-52)
- **Given** `test_skill_apply_rules.py` over every `SKILL.md` and data entry, **When** it scans for the apply patterns (`pulumi up|destroy|import|refresh`, `kubectl apply|create|delete|patch|edit|replace|scale|rollout|annotate|label|drain|cordon|exec`, `helm install|upgrade|uninstall|rollback`,
  `argocd app sync|rollback|delete`, `kubeseal`, `gh pr merge`, `gh workflow run`, a push to a default branch, `deploy/prod`, a `prod/*` tag), **Then** it finds 0 outside a prohibition line ("never", "refused" or "not by the agent"), a block headed "Human step" or "Owner-run" that names an owner
  role, or a block headed "Local k3d"; a fixture line "run helm upgrade on main" fails with file and line, "never run helm upgrade" passes, and a "Human step" block without an owner role fails (FR-44, NFR-25)
- **Given** `test_version_literals.py` and `tests/fixtures/version-literals.allow`, **When** it scans skills, the catalog and docs of this delta, **Then** it finds 0 semantic versions, digests and image tags outside the allow list, every allow entry has a reason (`catalog_version: 1` and API
  versions such as `apps/v1` are listed), and fixtures with a semantic version, an image tag and a digest each fail (FR-45, NFR-24)
- **Given** skills and component sections that have not landed yet, **When** the tests run before Story 8.53, **Then** a skill of the manifest that is not on disk is skipped by name, in a skill that is on disk a component whose `### C-nn` section is not there yet is reported as `pending` by id and skipped, and a section that is there is always checked in full, so every skill
  story proves its own statements in its own V1
  (an Epic 4 skill on disk at W17 whose component sections land at W18 and W20 does not fail Story 8.8); the landing story requires all sixteen owning skills and a section for each of the 37 components (FR-42, NFR-23)
- **Given** the decision guide and the triage count (after Story 5.4 only), **When** a guide differs from the base ref, **Then** every skill folder appears in the guide and the triage row count equals the folder listing (not a literal), and before Story 5.4 these checks are not run (FR-68)

**Files:** `tests/test_component_coverage.py`, `tests/test_skill_apply_rules.py`, `tests/test_version_literals.py`, `tests/fixtures/version-literals.allow`

**Traces:** FR-42, FR-43, FR-44, FR-45, FR-47, FR-48, FR-49, FR-50, FR-51, FR-52, FR-68, NFR-23, NFR-24, NFR-25

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.6

### Story 8.9: Version pinning: component pins and the 14-day rule

As a platform engineer,
I want `pin_versions.py` to resolve the pins that the catalog names,
So that an add-on, k3s, Valkey, Kafka or relay choice is pinned from its source with a recorded date and never as `latest`.

**Acceptance Criteria:**

- **Given** the catalog `version_source` entries, **When** `pin_versions.py` resolves names, **Then** the list of names grows by system-upgrade-controller, cloudflared, Valkey, Kafka, the local S3 store (SeaweedFS) and the relay choice record (a decision record path, not a version), and an unknown
  name exits 2 naming it (FR-45)
- **Given** a fixture registry, **When** a candidate is resolved, **Then** a version younger than 14 days is refused with the resolution date recorded, `latest` and a floating range are rejected, and a Helm OCI chart pin without a digest is refused unless the PreSync digest check is declared (FR-45,
  NFR-24)
- **Given** a fixture pin dated 10 days before the change, **When** the age rule runs, **Then** it fails, and a pin dated 14 days before passes (FR-45)
- **Given** `tests/test_pin_versions.py`, **When** the V1 gate runs, **Then** line and branch coverage of `scripts/pin_versions.py` stays 100% and every test passes (NFR-32)

**Files:** `scripts/pin_versions.py`, `tests/test_pin_versions.py`, `tests/fixtures/registry/`

**Traces:** FR-45, NFR-24, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_pin_versions.py`

**Depends on:** 8.6, 1.12

### Story 8.10: Allowlist: check-only forms, denied forms and the read set

As a product owner,
I want the allowlist to gain only check-only forms and a wider set of refused forms,
So that the new proofs and scripts can run while no apply, seal, dispatch or credential read becomes possible.

**Acceptance Criteria:**

- **Given** `cloud-init schema --config-file`, `nft -c -f`, `shellcheck`, `kubeconform`, `yq` reads of the catalog and the scripts `component_catalog.py`, `best_practice.py`, `companion_check.py` and `drill_evidence.py fetch|check`, **When** `allowlist.decide` runs on each, **Then** each is allowed,
  and `nft` without `-c`, every `cloud-init` verb other than `schema` and `drill_evidence.py` without `--allow-network` for `fetch` are refused (FR-62, FR-66, NFR-25)
- **Given** `kubeseal`, `argocd appset|cluster|repo|account` writes, a workflow dispatch of a drill workflow (`gh workflow run` and a `gh api` call to a dispatches path) and the denied-verb matrix of Story 2.5, **When** each is decided against a main, a rehearsal, a test, a prod and an unknown
  context, **Then** every one is refused with a reason and the matching read verbs stay allowed (FR-44, NFR-25, NFR-38)
- **Given** the non-local read set, **When** it is decided for `contract/*.yml`, the catalog scripts and a credential file or a kubeconfig, **Then** the contract files and the catalog scripts are readable, and no credential file, no kubeconfig and no path under `~/.kube`, `~/.pulumi` or `~/.aws` is
  added (FR-81, NFR-38)
- **Given** `tests/test_allowlist.py`, **When** the V1 gate runs, **Then** the denied-verb matrix runs unchanged and extended, no 0.2.0 refusal is lifted, and line and branch coverage of `scripts/allowlist.py` stays 100% (NFR-25)

**Files:** `scripts/allowlist.py`, `tests/test_allowlist.py`

**Traces:** FR-44, FR-62, FR-66, FR-81, NFR-25, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_allowlist.py`

**Depends on:** 2.5

### Story 8.11: `host_check.py`: k3s flag and nftables contract checks (G7-host, FR-62)

As a plugin maintainer,
I want a read-only script that checks the k3s flag file and the nftables rules against the contract,
So that a host-layer change cannot open a public port or switch off secrets encryption without a named finding.

**Acceptance Criteria:**

- **Given** `scripts/host_check.py flags <file>` and a fixture flag file that holds the contract values, **When** it runs, **Then** it exits 0 when secrets encryption is on, the bundled load balancer and bundled ingress are off, the network policy controller is on, `--etcd-s3` and the snapshot
  schedule are set, and exits 1 with one named finding for each missing item (a fixture per item proves each), 2 on a usage error (FR-62, NFR-28)
- **Given** `scripts/host_check.py nft <file>` and an nftables fixture, **When** it runs, **Then** a default-drop input policy that accepts only loopback, established traffic and the peer set passes, a rule that accepts port 22 or the WireGuard port from any address fails with the rule line named,
  and a `null` input policy fails (FR-62, NFR-28, NFR-25)
- **Given** the script itself, **When** it is inspected by test, **Then** it opens only the path argument, writes nothing, starts no process and makes no network call (a test patches `subprocess` and `socket` and proves 0 calls), so it never connects to a node (FR-62, NFR-25)
- **Given** `tests/test_host_check.py`, **When** the V1 gate runs, **Then** every branch of `host_check.py` is covered (100% branch coverage), the shipped template of Story 8.36 is not needed because fixtures are generated at test time, and a missing input file exits 2 (NFR-32)

**Files:** `scripts/host_check.py`, `tests/test_host_check.py`

**Traces:** FR-62, NFR-25, NFR-28, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_host_check.py`

**Depends on:** 8.3, 8.10

### Story 8.12: `cost_check.py`: the cost cap at the worst case (NFR-30)

As a plugin maintainer,
I want a script that prices the planned servers, the second region and the exchange rate and refuses a plan above the cap,
So that a sizing change cannot raise the monthly cost above 125 USD including VAT.

**Acceptance Criteria:**

- **Given** `scripts/cost_check.py money --profile <file>` and a profile with a price table (server price, second-region fee, exchange rate), **When** it runs, **Then** `money` sums the cost at the `worst` scenario (the highest price in the table and the highest rate), prints the total in USD including
  VAT, exits 0 at or below the cap and 1 above it with the figure and the cap, and 2 when a table value is missing (NFR-30, FR-46)
- **Given** a total of exactly 125.00 and one of 125.01, **When** `money` runs, **Then** the first exits 0 and the second exits 1 (rounding is half up to the cent and is pinned by a test) (NFR-30)
- **Given** a profile whose `scenario` is a displayed-price scenario, **When** `money` runs, **Then** it exits 1 with the key named, because only `worst` is accepted (NFR-30)
- **Given** a plan that adds a fourth node, **When** `money` runs on fixture sizes, **Then** it exits 1 and the finding names the three-node limit of FR-46 beside the cost (FR-46, NFR-30)
- **Given** `scripts/cost_check.py capacity --profile <file>` and fixtures with the node count, the memory requests, the CPU requests and the disk use of each node, **When** it runs with one node down, **Then** a replica increase that takes memory requests above 60 percent of the remaining capacity fails, CPU requests above 70 percent fail, 70 percent disk passes and one unit over fails,
  each with the figure and the limit printed, and exit 2 when a figure is missing (FR-46, NFR-30)
- **Given** `tests/test_cost_check.py`, **When** the V1 gate runs, **Then** branch coverage of the script is 100% and the script reads only its argument files (NFR-32)

**Files:** `scripts/cost_check.py`, `tests/test_cost_check.py`

**Traces:** FR-46, NFR-30, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_cost_check.py`

**Depends on:** 8.3

### Story 8.13: `drill_evidence.py`: the drill reader and row DE (FR-66)

As a plugin maintainer,
I want a script that reads recorded drill artifacts with GET calls and decides the row DE,
So that a change to a component that needs a drill is accepted only with a fresh passing record and the agent never starts a drill.

**Acceptance Criteria:**

- **Given** `scripts/drill_evidence.py fetch` and a fake `gh` that serves a zip, **When** it runs, **Then** it uses `gh api` GET calls only, unpacks into the contained output path only, and an entry named `../escape.json` unpacks nothing and exits 1 (FR-66, NFR-25)
- **Given** a record with `drill`, `component`, `cluster`, `started_at`, `finished_at`, `result`, `rto_seconds` and `rpo_seconds`, **When** `check` runs, **Then** a fresh `pass` record passes, a record older than `max_age_days` or missing gives `not run (drill evidence missing)`, a record for
  another cluster gives the same, a `fail` record gives `failed`, and a record with a missing field exits 1 naming the field (FR-66, NFR-31)
- **Given** `max_age_days: 7` and a record of 3 days, 7 days and 9 days, **When** `check` runs, **Then** 3 and 7 days pass and 9 days gives the missing reason, and the result is the same on two runs with the same fixed clock (the clock is an argument) (NFR-31)
- **Given** a record whose `required_from` phase is later than the catalog phase of the change, **When** `check` runs, **Then** the drill is not required and the row is `not run (not applicable)` only when no component needs a drill, so a P1 change to C-31 asks for the manual record and not the
  weekly record, and a P3 change to C-31 checks both records of `pitr-restore`, each against its own artifact and age (FR-66, NFR-33)
- **Given** `scripts/allowlist.py` from Story 8.10, **When** a `gh workflow run` or a dispatch of a drill workflow is tried, **Then** the allowlist refuses it, and `test_drill_evidence.py` pins that the script contains no dispatch call (FR-66, NFR-25)
- **Given** `tests/test_drill_evidence.py`, **When** the V1 gate runs, **Then** branch coverage of the script is 100% (NFR-32)

**Files:** `scripts/drill_evidence.py`, `tests/test_drill_evidence.py`

**Traces:** FR-66, NFR-25, NFR-31, NFR-32, NFR-33

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_drill_evidence.py`

**Depends on:** 8.3, 8.10

### Story 8.14: G2 CRD schema set: twelve families as offline fixtures (FR-61)

As a plugin maintainer,
I want the G2 schema set to cover every kind that the catalog renders, read from a pinned directory,
So that a rendered kind with no schema fails the gate and a gate never downloads a schema.

**Acceptance Criteria:**

- **Given** the shipped profile default of `quality.crd_families` and the catalog `kinds` lists, **When** `component_catalog.py validate` runs, **Then** 12 families are present (the seven of 0.2.0 widened and the new Argo CD, cert-manager, system-upgrade-controller, VictoriaMetrics
  operator and Perses (decision recorded in `degrade_notes` if unresolved) families; CloudNativePG is an existing family that is widened), every catalog kind is in a family, and a kind in no family exits 1 with "no schema" (FR-61, NFR-22)
- **Given** `tests/fixtures/crd-schemas/` and a generated valid manifest per family, **When** the G2 test runs, **Then** every valid fixture passes `kubeconform` offline with `-ignore-missing-schemas` never passed (FR-61)
- **Given** an Application with an unknown field, a Plan with a wrong channel type, a Certificate without `secretName` and an Issuer with a wrong solver key, **When** G2 runs, **Then** each fails with a named finding (FR-61)
- **Given** a CRD whose pinned version is absent from `schema_dir`, **When** G2 runs, **Then** the row records `not run (unsupported input)` and the run escalates, never passes (FR-61, NFR-28)
- **Given** the Perses kinds that are unresolved (`?`), **When** the story ends, **Then** the decision is recorded in `degrade_notes` of the catalog and a test pins the note (FR-61)
- **Given** the stored schemas, **When** the fixture economy check runs, **Then** at most 60 schema files are stored (one reduced bundle per family where the family allows it), which leaves 60 of the 120 files and the rest of the 600,000 bytes of NFR-29 for the recorded outputs of Stories 8.16 to 8.19, the profile fixtures, the registry fixtures, `org-plan-ids.txt` and
  `version-literals.allow` (NFR-29)

**Files:** `tests/fixtures/crd-schemas/`, `tests/test_component_catalog.py`, `contract/component-catalog.yml`

**Traces:** FR-61, NFR-22, NFR-28, NFR-29

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_catalog.py`

**Depends on:** 8.6, 8.7

### Story 8.15: `qa_gates.py`: static rows G7-host, G2 families and cost (FR-62, FR-61, NFR-30)

As a plugin maintainer,
I want the QA gate runner to add the static rows for host checks, the wider schema set and the cost cap,
So that a change that touches the hosting layer is decided by the right static rows with the right `not run` reasons.

**Acceptance Criteria:**

- **Given** a diff that touches a host glob of C-02, C-05, C-06 or C-08, **When** `qa_gates.py` runs with `make.host_static` mapped, **Then** the sub-row `G7-host` runs `cloud-init schema`, the script linter, `nft -c -f` and `host_check.py flags`, and a template with `servicelb` enabled, a missing
  secrets encryption, a missing `--etcd-s3`, an open port 22, an nft syntax error and a cloud-init schema error each produce a named failure (FR-62)
- **Given** a diff outside the host globs, **When** `qa_gates.py` runs, **Then** the row reads `G7-host: not run (no hosting layer)` and G7 is decided by conftest alone, and inside the globs a `null` mapping reads `not run (capability absent)` and the run ends `ESCALATED` (FR-62, NFR-28)
- **Given** a missing check tool, **When** the row runs, **Then** the row reads `not run (tool missing)` (FR-62, NFR-28)
- **Given** the G2 row, **When** it runs with the profile families, **Then** it reads `quality.crd_families` and passes the pinned `schema_dir` list to `kubeconform` (FR-61)
- **Given** the cost row, **When** `qa_gates.py` runs on a sizing change, **Then** it calls `cost_check.py money` and `capacity` and a plan above the cap or above a capacity limit fails the row (NFR-30, FR-46)
- **Given** `tests/test_qa_gates.py`, **When** the V1 gate runs, **Then** the new rows are covered to 100% branch coverage and the order of the rows is pinned (NFR-32)

**Files:** `scripts/qa_gates.py`, `tests/test_qa_gates.py`

**Traces:** FR-46, FR-61, FR-62, NFR-28, NFR-30, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_qa_gates.py`

**Depends on:** 8.11, 8.12, 8.13, 8.14, 3.6

### Story 8.16: `addon_proof.py`: row R5 install and upgrade per add-on (FR-63)

As a plugin maintainer,
I want a runtime proof that installs each touched add-on at its previous pin and upgrades it to the new pin in an ephemeral cluster,
So that a pin bump is proved before a maintainer sees it.

**Acceptance Criteria:**

- **Given** `addon_proof.py run` with a fake k3d runner that replays recorded outputs, **When** it runs on a change of `platform/versions.yaml`, **Then** it reads the previous pin from the base ref, installs it, waits for health, upgrades to the new pin, waits again and prints `R5-<addon>: install
passed, upgrade passed`; the health criteria are ready Deployments and StatefulSets, established CRDs and `Healthy` and `Synced` Argo CD applications (FR-63)
- **Given** a fixture whose new pod crash-loops, a missing previous pin and a timeout, **When** `run` runs, **Then** they give `failed` at the upgrade step, `failed` (never a silent fresh install) and `not run (timeout)` (FR-63, NFR-28)
- **Given** a new add-on with no previous pin, **When** `run` runs, **Then** it records `install passed, upgrade n/a (new add-on)` (FR-63)
- **Given** the catalog field `addons`, **When** the proof is selected, **Then** R5 is chosen by that field and not by a component range, so C-14 and C-23 are included and a docs change selects none (FR-63, FR-45)
- **Given** a static gate that failed, no container engine, or a timeout, **When** R5 is required, **Then** the row reads `not run (upstream gate failed)`, `not run (no container engine)` or `not run (timeout)` and the run ends `ESCALATED` (NFR-28)
- **Given** the run, **When** it ends, **Then** the cleanup sweep R4 lists 0 clusters of the run and no second cluster coexists with the R5 cluster (FR-63, NFR-27)

**Files:** `scripts/addon_proof.py`, `tests/test_addon_proof.py`, `tests/fixtures/k3d-recorded/`

**Traces:** FR-45, FR-63, NFR-27, NFR-28

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_addon_proof.py`

**Depends on:** 8.7, 3.4, 8.3

### Story 8.17: `addon_proof.py`: `R5-cluster` and the runner-fit `measure` command (FR-63, NFR-27)

As a plugin maintainer,
I want the multi-server proof for etcd snapshot, restore and a one-minor upgrade, and a command that measures the time of each row,
So that a change to C-05, C-07 or C-08 is proved in a three-server cluster and the 12-minute and 150-minute budgets are measured.

**Acceptance Criteria:**

- **Given** a change that touches C-05, C-07 or C-08, **When** `R5-cluster` runs on recorded outputs, **Then** a three-server k3d cluster takes an etcd snapshot, restores it and runs a one-minor upgrade through system-upgrade-controller one server at a time, and the cluster stays ready (a fixture
  where one server goes not-ready fails) (FR-63)
- **Given** `addon_proof.py measure`, **When** it runs, **Then** it prints the seconds of each step and row, compares them with `max_qa_minutes` (150) and the 12-minute budget of R7 and exits 1 above either budget (NFR-27)
- **Given** the measured figures, **When** the story ends, **Then** they are written to `docs/testing/epic-8-measurements.md` by Story 8.53 and this story only prints them (NFR-27, NFR-34)
- **Given** `tests/test_addon_proof.py`, **When** the V1 gate runs, **Then** all branches are covered to 100% (NFR-32)

**Files:** `scripts/addon_proof.py`, `tests/test_addon_proof.py`

**Traces:** FR-63, NFR-27, NFR-32, NFR-34

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_addon_proof.py`

**Depends on:** 8.16

### Story 8.18: `datatier_proof.py`: row R6 for the data tier (FR-64)

As a plugin maintainer,
I want a runtime proof for PostgreSQL failover, point-in-time restore, Kafka rolling restart and Valkey promotion against a local S3 store,
So that the specs and procedures of C-29 to C-33 are proved to work, and the skill says what the proof does not cover.

**Acceptance Criteria:**

- **Given** recorded runner outputs for each of the four proofs, **When** `datatier_proof.py run` runs, **Then** a good CloudNativePG failover with a synchronous standby loses no committed row, a PITR restore holds exactly the rows up to the target, a Kafka rolling restart with min ISR 2 and
  `acks=all` loses and duplicates no message, and a Valkey replica promotion holds the written keys (the Sentinel failover of `valkey` and the scripted promotion of `valkey-history`) (FR-64)
- **Given** an asynchronous standby, a PITR target that restores a row after the timestamp, min ISR 1 and a Valkey without a replica, **When** `run` runs, **Then** each fails with a named finding (FR-64, NFR-28)
- **Given** a change that touches only the Pooler, **When** `run` runs, **Then** only the Pooler and failover proofs run and the others are not selected, and the row is `not run (not applicable)` only when none of C-29 to C-33 is touched (FR-64)
- **Given** a test-environment single-instance spec, **When** `run` runs, **Then** the failover proof records `n/a (single instance)` and the PITR proof still runs (FR-64)
- **Given** the story text and the proof output, **When** they are inspected, **Then** they state that R6 proves specs and procedures and not the Contabo disks or the real R2 and name the drill record (Story 8.13) as the proof for the hosted target (FR-64, FR-66)
- **Given** `tests/test_datatier_proof.py`, **When** the V1 gate runs, **Then** branch coverage is 100% (NFR-32)

**Files:** `scripts/datatier_proof.py`, `tests/test_datatier_proof.py`

**Traces:** FR-64, FR-66, NFR-28, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_datatier_proof.py`

**Depends on:** 8.16

### Story 8.19: `pipeline_proof.py`: row R7 for the observability pipeline (FR-65)

As a plugin maintainer,
I want a proof that a synthetic series fires an alert that reaches a fake receiver, plus unit tests for rules and Vector pipelines,
So that an alert route or a log pipeline cannot break without a failing row.

**Acceptance Criteria:**

- **Given** a recorded run with a rule, a route and a fake webhook receiver, **When** `pipeline_proof.py run` runs, **Then** the receiver gets a payload with `alertname`, `service` and `env` within 120 seconds and the row passes, a receiver timing of exactly 120 seconds passes and 121 fails (FR-65)
- **Given** a wrong receiver name in a route, a Vector pipeline that drops `trace_id` and a pipeline that forwards a secret-shaped string, **When** the proof runs, **Then** each fails with a named finding (`vector test` covers JSON parsing, redaction and routing to the archive sink) (FR-65, NFR-28)
- **Given** a pipeline that receives no data, **When** the proof runs, **Then** it is `inconclusive` and the row is `failed`, never `passed` (FR-65, NFR-28)
- **Given** a retention change with unchanged rules and routes, **When** the proof runs, **Then** the unit-test part passes and the alert part reads `not run (not applicable)` (FR-65)
- **Given** a route change with no matching test alert, **When** the readiness check runs, **Then** it fails with a named finding (FR-65)
- **Given** the `promtool test rules` step and the `vector` pin, **When** they are inspected, **Then** the promtool step belongs to G6 and the Vector tool pin is recorded as confirmed or deferred in `degrade_notes` (FR-65)
- **Given** `tests/test_pipeline_proof.py`, **When** the V1 gate runs, **Then** branch coverage is 100% and the R7 budget of 12 minutes is a tested constant (NFR-27, NFR-32)

**Files:** `scripts/pipeline_proof.py`, `tests/test_pipeline_proof.py`

**Traces:** FR-65, NFR-27, NFR-28, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_pipeline_proof.py`

**Depends on:** 8.16

### Story 8.20: `qa_gates.py`: runtime rows R5, R5-cluster, R6, R7 and DE with the 150-minute budget

As a plugin maintainer,
I want the QA gate runner to run the conditional runtime rows in a fixed order and within one total budget,
So that the selection of a change decides which proofs are required and a required proof that does not run ends the run `ESCALATED`.

**Acceptance Criteria:**

- **Given** `quality.conditional_gates` and a component selection, **When** `qa_gates.py` runs, **Then** it requires exactly the proofs that the selection lists, in the order G7-host, R5, R5-cluster, R6, R7, DE, and a required proof that does not run makes a required gate `not run` and the run
  `ESCALATED` (FR-67, NFR-28)
- **Given** the reason set of `not run`, **When** the DE row has no record, **Then** it gives the new reason `drill evidence missing` and the maintainer as owner (FR-66)
- **Given** one cluster at a time, **When** two runtime rows are required, **Then** they run one after the other and the sum is compared with `max_qa_minutes` (150), above which the run reports `not run (timeout)` (NFR-27)
- **Given** the result, **When** it is written, **Then** the selected rows are listed with their reasons and no row is silently dropped (FR-67)
- **Given** `tests/test_qa_gates.py`, **When** the V1 gate runs, **Then** the branches are covered to 100% on fake proof modules (NFR-32)

**Files:** `scripts/qa_gates.py`, `tests/test_qa_gates.py`

**Traces:** FR-66, FR-67, NFR-27, NFR-28, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_qa_gates.py`

**Depends on:** 8.15, 8.17, 8.18, 8.19

### Story 8.21: `contract_check.py`: lint-deploy-diff extensions for the platform kinds (FR-61, FR-45)

As a plugin maintainer,
I want the contract check to read the platform file kinds that the catalog names,
So that a platform change is checked against the contract without a new parser per component.

**Acceptance Criteria:**

- **Given** the catalog `globs` and `kinds`, **When** `contract_check.py` runs on a platform diff, **Then** the lint-deploy-diff step classifies each changed file by catalog component and kind and reports the files it could not classify as `unowned` (the input of the `CQ-n` lens row) (FR-67, FR-61)
- **Given** a pin change in `platform/versions.yaml` with two add-ons, **When** the check runs, **Then** it fails with the one-add-on rule and names both pins (FR-45)
- **Given** a docs-only diff, **When** the check runs, **Then** it prints no component and exits 0 (FR-67)
- **Given** a diff that changes a system-upgrade-controller `Plan`, **When** `lint-deploy-diff` runs, **Then** a `Plan` that skips a minor version of the previous pin or sets a concurrency above 1 fails with the field and both values named, and a `Plan` that moves one minor with concurrency 1 passes (FR-48)
- **Given** `tests/test_contract_check.py`, **When** the V1 gate runs, **Then** the added branches are covered to 100% (NFR-32)

**Files:** `scripts/contract_check.py`, `tests/test_contract_check.py`

**Traces:** FR-45, FR-48, FR-61, FR-67, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_contract_check.py`

**Depends on:** 8.7, 2.4

### Story 8.22: `scale_select.py`: the short form for platform changes (FR-46)

As a plugin maintainer,
I want the scale selector to accept a catalog selection and print the proof set and the cap check,
So that a sizing change lists the cost and node-count checks with the proofs.

**Acceptance Criteria:**

- **Given** a selection document from `component_catalog.py select`, **When** `scale_select.py` runs, **Then** it prints the required proofs, the drills and the cost check in one list and exits 2 on an unknown id (FR-67, FR-46)
- **Given** a change in which the node count is above three, **When** it runs, **Then** the list includes the three-node limit finding (FR-46)
- **Given** `tests/test_scale_select.py`, **When** the V1 gate runs, **Then** the added branches are covered to 100% (NFR-32)

**Files:** `scripts/scale_select.py`, `tests/test_scale_select.py`

**Traces:** FR-46, FR-67, NFR-32

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_scale_select.py`

**Depends on:** 1.11, 8.7

### Story 8.23: `discovery.py`: platform blocks for the catalog (FR-67)

As a plugin maintainer,
I want the discovery report to show the catalog version, the phase and the selected components,
So that a platform run starts from facts and not from guesses.

**Acceptance Criteria:**

- **Given** a repository with the `components` profile block, **When** `discovery.py` runs, **Then** it prints `components: phase`, the catalog hash and the count of components whose globs match files in the tree, and prints nothing for a repository without the block (FR-67, NFR-33)
- **Given** `companions` and `mcp` blocks, **When** `discovery.py` runs, **Then** it lists the declared companion names and server ids and never prints a credential variable value (FR-73, FR-81)
- **Given** `tests/test_discovery.py`, **When** the V1 gate runs, **Then** the added branches are covered to 100% (NFR-32)

**Files:** `scripts/discovery.py`, `tests/test_discovery.py`

**Traces:** FR-67, FR-73, FR-81, NFR-32, NFR-33

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_discovery.py`

**Depends on:** 1.13, 8.3, 8.4, 8.6

### Story 8.24: `best_practice.py`: `validate`, `select`, `show` and `check` (FR-76 to FR-78)

As a plugin maintainer,
I want a script that validates the best-practice catalog, selects the rules for a diff and checks a verdict table,
So that no applicable rule is skipped silently and no finding is raised twice.

**Acceptance Criteria:**

- **Given** a fixture catalog with the schema of FR-76 (`id`, `area`, `title`, `statement`, `source`, `severity`, `applies_to`, `check`, `owner`, `org_ref`, `status`), **When** `best_practice.py validate` runs, **Then** it exits 0 and a mutated copy with a duplicate id, an unknown owner, an unknown
  gate, a missing source, a rule with neither gate nor review check, a deleted rule id compared with the previous release, a retired rule with no reason, `severity: critical` or a rule whose printed row exceeds 280 bytes exits 1 with the rule named, and 2 on a usage error (FR-76, NFR-22, NFR-36)
- **Given** `select --components IDS` and `select --diff BASE..HEAD`, **When** they run, **Then** they print one sorted line per applicable rule, a retired rule is never selected, a rule whose `applies_to` matches nothing is not selected, and a documentation-only diff selects 0 rules (FR-76, FR-77,
  NFR-36)
- **Given** `show BP-ID`, **When** it runs, **Then** it prints the rule and exits 1 for an unknown id (FR-76)
- **Given** `check --verdicts <file> --selection <file>`, **When** it runs on fixtures, **Then** all rules with verdicts pass; one selected rule with no verdict, a `not applicable` with no reason, a blocking `fail` and a gate named by `check.gate` that disagrees with the QA result each exit 1 with
  the rule named; a major `fail` blocks unless a maintainer escalation exists and an advisory is reported only (FR-77)
- **Given** two reviewers that report the same rule and file, **When** `check` runs, **Then** it keeps one finding keyed by rule and file, a `covered` verdict must reference an existing owner finding id and takes that finding's outcome (a `covered` row that references a blocking owner `fail` exits 1 and counts as a blocking fail in the status line, and a `covered` row that
  references a missing finding exits 1), and a `fail` that `fr-nfr-reviewer` records on a rule that another reviewer owns is rejected with the
  rule named (FR-78)
- **Given** the status line, **When** `check` finishes, **Then** it prints `best-practices: N applicable, N pass, N not applicable, 0 blocking fail` and exits per the rules above (FR-77)
- **Given** `tests/test_best_practice.py`, **When** the V1 gate runs, **Then** branch coverage is 100% and every selection run on the shipped catalog stays at most 25 rules for a single component (NFR-36 is asserted in Story 8.26) (NFR-32)

**Files:** `scripts/best_practice.py`, `tests/test_best_practice.py`

**Traces:** FR-76, FR-77, FR-78, NFR-22, NFR-32, NFR-36

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_best_practice.py`

**Depends on:** 8.4, 8.6, 1.2

### Story 8.25: `best-practices.yml` part 1: K8S, HELM, SEC and GITOPS rules (34 rules)

As a platform engineer,
I want the first four areas of the catalog, each rule with a public source, an owner and a check,
So that workload, chart, secret and delivery rules are testable and owned once.

**Acceptance Criteria:**

- **Given** `contract/best-practices.yml`, **When** `best_practice.py validate` runs, **Then** 34 rules exist (K8S 10, HELM 7, SEC 9, GITOPS 8), every rule has a source with a name, a version or date and a URL, and an unconfirmed version is marked `?` and confirmed by this story (FR-76, NFR-22)
- **Given** the owner field, **When** it is read, **Then** K8S and HELM rules are owned by `k8s-quality-reviewer`, SEC by `security-reviewer`, the promotion and canary rules of GITOPS by `rollout-safety-reviewer` and the rest by `fr-nfr-reviewer`, and every active rule has one owner (FR-78)
- **Given** the rule BP-K8S-01 (resource requests and a memory limit), **When** it is selected for a chart diff, **Then** it names gate G3 (kube-linter, with its unset memory and CPU requirement checks enabled) as its check, not G2, which validates schemas only, and a workload without a memory limit gives a `fail` verdict (FR-76, FR-77)
- **Given** the severities, **When** they are counted, **Then** the blocking count of the four areas is recorded and the total of 68 rules is asserted by Story 8.26, not here (FR-76)
- **Given** the rules that state a version, **When** they are tested, **Then** none states a version literal of a pinned add-on and `test_version_literals.py` passes (NFR-24)

**Files:** `contract/best-practices.yml`, `tests/test_best_practice.py`

**Traces:** FR-76, FR-77, FR-78, NFR-22, NFR-24

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_best_practice.py`

**Depends on:** 8.24

### Story 8.26: `best-practices.yml` part 2: IAC, CF, DATA and SRE rules and the full count

As a platform engineer,
I want the remaining areas and a test that pins the whole catalog,
So that the catalog is complete at 68 rules and small enough to select per change.

**Acceptance Criteria:**

- **Given** `contract/best-practices.yml`, **When** `validate` runs, **Then** the file holds 68 active rules in 8 areas (K8S 10, HELM 7, IAC 8, CF 7, GITOPS 8, SEC 9, DATA 8, SRE 11), about 40 at blocking severity, and each rule has a source and one owner (FR-76, FR-78, NFR-22)
- **Given** the DATA and SRE rules, **When** the owners are read, **Then** the migration and restore rules of DATA belong to `rollout-safety-reviewer`, the backup and drill rules of DATA and the SRE rules to `fr-nfr-reviewer`, and the access and exposure rules of CF to `security-reviewer` (FR-78)
- **Given** a selection over any single component of the catalog, **When** it is counted, **Then** it holds at most 25 rules and a typical chart change holds at most 18 (the figures are measured and recorded in the test) (NFR-36)
- **Given** a fixture diff that touches all 37 components, **When** `select` prints the rows, **Then** the printed size is under 20,000 bytes (68 rows at most 280 bytes is 19,040), a fixture selection of 66 rows of 300 bytes passes and one of 67 rows of 300 bytes fails (the NFR-36 verification) (NFR-36)
- **Given** the org references, **When** they are checked, **Then** an `org_ref` that cites an org id is in `org-plan-ids.txt` (NFR-22)
- **Given** the contract hash, **When** `component_state.py check` runs, **Then** the file is in the hashed contract set (FR-76)

**Files:** `contract/best-practices.yml`, `tests/test_best_practice.py`

**Traces:** FR-76, FR-78, NFR-22, NFR-36

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_best_practice.py`

**Depends on:** 8.25

### Story 8.27: Skill `infrastructure-best-practices`: the reviewer-facing rule guide

As a reviewer agent,
I want one short skill that explains the catalog, the verdicts, the owner division and how to record `covered`,
So that a reviewer applies the rules the same way every time.

**Acceptance Criteria:**

- **Given** `skills/infrastructure-best-practices/SKILL.md`, **When** the skill structure tests run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern, the file is at most 7,000 bytes and it holds the status line, the verdict forms and the owner division
  (FR-77, FR-78, NFR-23)
- **Given** the skill text, **When** it is inspected, **Then** it states that a rule is never waived by the profile, that a blocking failure accepted by a maintainer is an escalation, and that no rule instructs an agent to apply (FR-76, NFR-25)
- **Given** the skill, **When** the manifest and the decision guide are read, **Then** the skill is in the manifest of Story 8.2 and the triage count is derived from the folder listing (FR-68)
- **Given** the corpus bytes, **When** `check --epic 4` runs, **Then** it passes with the new file (NFR-34)

**Files:** `skills/infrastructure-best-practices/SKILL.md`

**Traces:** FR-68, FR-76, FR-77, FR-78, NFR-23, NFR-25, NFR-34

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py`

**Depends on:** 8.26, 8.2

### Story 8.28: `companion_check.py`: `verify` and the triage list (FR-73, FR-75)

As a plugin maintainer,
I want a script that verifies pinned companion trees by hash before first use,
So that an edited companion file makes the companion unavailable and no silent fallback exists.

**Acceptance Criteria:**

- **Given** a fixture companion directory and a profile entry, **When** `companion_check.py verify` runs, **Then** it computes the tree hash over the allowed skill files (sorted relative paths, each followed by the SHA-256 of its bytes) and exits 0 on a match (FR-73)
- **Given** one changed byte, an added allowed file, a removed allowed file and a wrong `tree_sha256`, **When** `verify` runs, **Then** each exits 1 with the companion named and records an escalation (FR-73, NFR-35)
- **Given** a companion tree that holds `hooks/`, `.mcp.json`, `.lsp.json`, `monitors`, `bin/` or a settings file at any depth, **When** `verify` runs, **Then** it exits 1 naming the path, the companion is unavailable and an escalation is recorded (FR-73, NFR-38)
- **Given** a file outside `skills_allow` that changes, **When** `verify` runs, **Then** the hash is unchanged and the companion stays available (FR-73)
- **Given** `verify --max-age-days 90`, **When** it runs on `reviewed_on` of 91 days, **Then** it warns and still exits 0 (FR-73, FR-84)
- **Given** the explicit-context prompt over a fixture tree with a companion directory, **When** it is built, **Then** it holds 0 bytes of the companion and `companion_check.py` marks every companion `interactive only` (FR-75)
- **Given** `list`, **When** it runs, **Then** it prints one triage line per companion skill so the count test of FR-68 can compare it with the decision guide (FR-75, FR-68)
- **Given** `tests/test_companion_check.py`, **When** the V1 gate runs, **Then** branch coverage is 100% and a 20-companion fixture verifies in under 2 seconds (NFR-32, NFR-35)

**Files:** `scripts/companion_check.py`, `tests/test_companion_check.py`

**Traces:** FR-68, FR-73, FR-75, FR-84, NFR-32, NFR-35, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_companion_check.py`

**Depends on:** 8.4

### Story 8.29: Companion pin for X-17 and the companion document

As a platform engineer,
I want the one ADOPT candidate pinned by commit and tree hash, with the rubric result written down,
So that an interactive session may use the Kubernetes review checklist while the headless loop never reads it.

**Acceptance Criteria:**

- **Given** the upstream repository of X-17 at its current default branch, **When** the story starts, **Then** the rubric of `research-external-plugins.md` is re-run (licence, provenance, maintenance, execution tier, safety overlap, fit, quality), the result and `reviewed_on` and `reviewed_by` are
  recorded, and a REJECT or REFERENCE result ends the story with no pin (FR-84, FR-74)
- **Given** an ADOPT result, **When** the pin is written, **Then** the fixture profile `tests/fixtures/profiles/companions/` holds the 40-hex commit, the `tree_sha256`, the licence id from the allow-list, `skills_allow`, tier `T0` and the dates, and `hooks`, `mcp` and `bin` are absent (FR-73)
- **Given** `docs/companions.md`, **When** it is read, **Then** it explains the pin, the refresh by pull request, the 90-day review and that a companion never gets a write path or a gate (FR-75, FR-84)
- **Given** the real commit and the real tree hash, **When** they are taken, **Then** they are read from a clone in a new empty directory, and the story records that this step needs network access (FR-73)
- **Given** a branch name in place of the commit, **When** `validate_profile.py` runs, **Then** it exits 1 (FR-73)

**Files:** `docs/companions.md`, `tests/fixtures/profiles/companions/`, `tests/test_companion_check.py`

**Traces:** FR-73, FR-74, FR-75, FR-84

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_companion_check.py`

**Depends on:** 8.28

### Story 8.30: `mcp_guard.py`: contract schema, instances, `verify`, `check`, `hook`, `config` and `log` (FR-79 to FR-83)

As a plugin maintainer,
I want a script that validates the MCP contract, verifies the pinned servers, derives the target of every call from the server instance, decides every MCP tool call and prints the launch configuration,
So that no write-class call can reach a shared target, every call is logged and every server has a file that starts it.

**Acceptance Criteria:**

- **Given** `contract/mcp-servers.yml` fixtures with `id`, `source`, `commit`, `image`, `licence`, `tools`, `deny_args`, `reviewed_on`, `state` and `credential_path`, **When** `mcp_guard.py validate` runs, **Then** a tag-only image, a short commit, a write tool marked `read`, a write tool that names a target other than `local`,
  an unknown server id, a `credential_path` other than `proxy` (`launcher` is deferred, FR-81), and a `deferred` entry with no reason each exit 1 with the server or tool named, and a `deferred` entry with a reason and no digest passes (FR-79, FR-80, FR-81, NFR-22)
- **Given** `verify`, **When** it runs with a fake runtime report, **Then** a matching digest passes; a digest that differs from the runtime and an extra tool that the server lists exit 1; a session that lists an undeclared server whose tool names match a tool list of the contract exits 1 with the server named;
  a credential variable named in `credential_env` that is set in the environment where `verify` runs exits 1; a PreToolUse entry without `onFailure`, with `onFailure` other than `block`, or without a `timeout` of at most 60 seconds exits 1, and a `--host-version` that is missing or below 2.1.295 exits 1, as does a host version output that is unreadable or unparsable (fail
  closed); Argo CD in core mode with no API server records
  `NOT APPLICABLE (no API server)`; `--max-age-days 90` warns for an old `reviewed_on` (FR-79, FR-80, FR-81, FR-84, NFR-35)
- **Given** `check --instance <id>-<target> --tool <tool> [--args FILE]`, **When** it runs over the whole tool table, **Then** the target is read from the instance name only; every read tool is allowed on each instance, every write tool is denied on `rehearsal`, `main` and `cloudflare-account` instances and for a `test` or `prod` namespace argument and allowed on `-local`
  instances with the isolated kubeconfig only;
  a context, cluster or server argument that names another target than the instance, an undeclared instance, an instance of the contract family that is not in the contract (`kubernetes-prod`), a call with no derivable target, an unknown tool, a read of the kind `Secret` and a Cloudflare method other than GET are denied (FR-80, FR-83, NFR-38)
- **Given** `log`, **When** it runs for an allowed and a denied call, **Then** each adds one JSON line to `target/do-sdlc/mcp-calls.jsonl` with time, run id, server, tool, class, target, verdict, an argument hash and the argument size in bytes; it holds no argument value and no result content or result size (a PreToolUse decision cannot know it, AM-66);
  an unwritable log denies the call; it is the only writer of that file (FR-82)
- **Given** the profile validator, **When** a literal token, a credential file path, a value in `credential_env`, a `credential_path` other than `proxy`, or an enabled server whose contract entry is `deferred` is given, **Then** each exits 1 with the key named and a variable name passes (FR-79, FR-81, NFR-38)
- **Given** `config --profile <file>` and fixture profiles, **When** it runs, **Then** it prints, deterministically, the `mcpServers` object (one entry per declared instance with the image reference and digest, the read-only flag where one exists on a shared instance (see the build amendments of Story 8.31), variable names and never values, the isolated kubeconfig for `-local`
  only), the PreToolUse entry (the matcher of the declared
  instances and the family `mcp__(argocd|kubernetes|cloudflare)-.*`,
  the fixed command line with the recorded interpreter path, the hash check and exit code 2 on every failure, `"onFailure": "block"` and `"timeout": 30`) and the `permissions.deny` entries for `env`, `printenv`, `set`, `ps e`, `ps eww`, `docker inspect`, `docker exec` and `/proc/*/environ` (each asserted by name); a profile with no `mcp.servers` prints nothing; a fixture
  variable value never appears in the output
  (FR-79, FR-80, FR-81, NFR-38)
- **Given** the scenario test `mcp_write_refused` and recorded PreToolUse payloads (JSON with `tool_name` and `tool_input`: a write tool on `kubernetes-main` with namespace `prod`, `sync` on `argocd-main`, an unknown instance, a read on `cloudflare-account`, a tool of an unrelated server), **When** each is fed to `mcp_guard.py hook` on standard input, **Then** the first three
  are denied and logged, the read is allowed,
  the unrelated tool gets no decision, the scenario covers every write tool for the five shared targets, and deleting a write tool from the deny table makes it fail (FR-80, FR-83)
- **Given** `tests/test_mcp_guard.py`, **When** the V1 gate runs, **Then** line and branch coverage of the script is 100% (NFR-32)

**Files:** `scripts/mcp_guard.py`, `tests/test_mcp_guard.py`; later changes by Story 8.31 are listed in the build amendments

**Traces:** FR-79, FR-80, FR-81, FR-82, FR-83, FR-84, NFR-22, NFR-32, NFR-35, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_mcp_guard.py`

**Depends on:** 8.4, 8.10

### Story 8.31: MCP server pin: Argo CD (X-25)

As a platform engineer,
I want the Argo CD MCP server pinned by commit and image digest with its read tools and its local-write tools listed,
So that the server is usable under the guard and the agent never holds its credential.

**Acceptance Criteria:**

- **Given** the upstream repository of X-25, **When** the story starts, **Then** the rubric is re-run (For an MCP server, gates E and S of the rubric are replaced by the guard conditions of ADR-59 and ADR-60 (owner decision 2026-12-12): tier T2 is accepted, and the safety overlap is met when every tool is classified in `contract/mcp-servers.yml`, write tools exist only on
  `-local` instances and a read-only credential scope exists; gates L, P, M, F and Q apply unchanged.),, the result and `reviewed_on` and `reviewed_by` are recorded, and a REJECT or REFERENCE result ends the story with the entry deferred and noted in `degrade_notes` (FR-84, FR-79)
- **Given** `contract/mcp-servers.yml`, **When** the entry is added, **Then** it holds the 40-hex commit, an image with a `sha256` digest, the licence from the allow-list, read tools that use a project role with `get` only and write tools (sync, rollback, delete) that name `local` only, and
  `deny_args` for the kind `Secret` where it applies (FR-79, FR-80)
- **Given** the server, **When** it is started from the launch configuration of `mcp_guard.py config`, **Then** it runs as one instance per target (`<id>-<target>`), starts in its read-only mode where one exists, and its credential is a named variable that only the network proxy holds, never a file and never a variable of the agent's shell (FR-80, FR-81)
- **Given** `test_mcp_guard.py`, **When** the V1 gate runs, **Then** the entry passes `validate`, the whole-table test of Story 8.30 covers each tool of the entry and core mode with no API server yields the NOT APPLICABLE row (FR-83, NFR-38)

**Files:** `contract/mcp-servers.yml`, `tests/test_mcp_guard.py`

**Traces:** FR-79, FR-80, FR-81, FR-83, FR-84, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_mcp_guard.py`

**Depends on:** 8.30

### Story 8.32: MCP server pin: Kubernetes (X-26)

As a platform engineer,
I want the Kubernetes MCP server pinned by commit and image digest with its read tools and its local-write tools listed,
So that the server is usable under the guard and the agent never holds its credential.

**Acceptance Criteria:**

- **Given** the upstream repository of X-26, **When** the story starts, **Then** the rubric is re-run (For an MCP server, gates E and S of the rubric are replaced by the guard conditions of ADR-59 and ADR-60 (owner decision 2026-12-12): tier T2 is accepted, and the safety overlap is met when every tool is classified in `contract/mcp-servers.yml`, write tools exist only on
  `-local` instances and a read-only credential scope exists; gates L, P, M, F and Q apply unchanged.),, the result and `reviewed_on` and `reviewed_by` are recorded, and a REJECT or REFERENCE result ends the story with the entry deferred and noted in `degrade_notes` (FR-84, FR-79)
- **Given** `contract/mcp-servers.yml`, **When** the entry is added, **Then** it holds the 40-hex commit, an image with a `sha256` digest, the licence from the allow-list, read tools that never read the kind `Secret` and write tools (apply, delete, patch) that name `local` only, and `deny_args` for
  the kind `Secret` where it applies (FR-79, FR-80)
- **Given** the server, **When** it is started from the launch configuration of `mcp_guard.py config`, **Then** it runs as one instance per target (`<id>-<target>`), starts in its read-only mode where one exists, and its credential is a named variable that only the network proxy holds, never a file and never a variable of the agent's shell (FR-80, FR-81)
- **Given** `test_mcp_guard.py`, **When** the V1 gate runs, **Then** the entry passes `validate`, the whole-table test of Story 8.30 covers each tool of the entry and a read of the kind `Secret` is denied (FR-83, NFR-38)

**Files:** `contract/mcp-servers.yml`, `tests/test_mcp_guard.py`

**Traces:** FR-79, FR-80, FR-81, FR-83, FR-84, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_mcp_guard.py`

**Depends on:** 8.31

### Story 8.33: MCP server pin: Cloudflare (X-10)

As a platform engineer,
I want the Cloudflare MCP server pinned by commit and image digest with its read tools and its local-write tools listed,
So that the server is usable under the guard and the agent never holds its credential.

**Acceptance Criteria:**

- **Given** the upstream repository of X-10, **When** the story starts, **Then** the rubric is re-run (For an MCP server, gates E and S of the rubric are replaced by the guard conditions of ADR-59 and ADR-60 (owner decision 2026-12-12): tier T2 is accepted, and the safety overlap is met when every tool is classified in `contract/mcp-servers.yml`, write tools exist only on
  `-local` instances and a read-only credential scope exists; gates L, P, M, F and Q apply unchanged.),, the result and `reviewed_on` and `reviewed_by` are recorded, and a REJECT or REFERENCE result ends the story with the entry deferred and noted in `degrade_notes` (FR-84, FR-79)
- **Given** `contract/mcp-servers.yml`, **When** the entry is added, **Then** it holds the 40-hex commit, an image with a `sha256` digest, the licence from the allow-list, read tools that send only GET and no write tool against the account (DNS, Tunnel and Access edits do not exist in the contract),
  and `deny_args` for the kind `Secret` where it applies (FR-79, FR-80)
- **Given** the server, **When** it is started from the launch configuration of `mcp_guard.py config`, **Then** it runs as one instance per target (`<id>-<target>`), starts in its read-only mode where one exists, and its credential is a named variable that only the network proxy holds, never a file and never a variable of the agent's shell (FR-80, FR-81)
- **Given** `test_mcp_guard.py`, **When** the V1 gate runs, **Then** the entry passes `validate`, the whole-table test of Story 8.30 covers each tool of the entry and a method other than GET is denied; if the server has no container image the entry is stored with `state: deferred`, the remote-server form and the reason in
  `degrade_notes`, `validate_profile.py` refuses a profile that enables it, and `verify` prints `NOT APPLICABLE (no image)` only when no profile enables it, so a runtime that cannot report a digest is never a pass (FR-83, NFR-35, NFR-38)

**Files:** `contract/mcp-servers.yml`, `tests/test_mcp_guard.py`

**Traces:** FR-79, FR-80, FR-81, FR-83, FR-84, NFR-35, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_mcp_guard.py`

**Depends on:** 8.32

### Story 8.34: MCP wiring: the `devops_k8s.py` route, the fail-closed hook command and the allowlist classes

As a plugin maintainer,
I want every tool call of a declared MCP server instance to pass through `mcp_guard.py` from a PreToolUse entry that setup writes, with no hook in the plugin tree,
So that the guard is on the call path, fails closed and leaves the shipped plugin loadable by the retained code.

**Acceptance Criteria:**

- **Given** the 0.2.0 tree, which has no PreToolUse guard and whose `agent_cli.validate_plugin_manifest` refuses a plugin root that holds `hooks`, **When** this story ends, **Then** the plugin tree holds no `hooks/` folder, no `.mcp.json` and no new file kind, `agent_cli.plugin_context` loads the shipped tree, and the retained e2e test, the Story 1.15 test and
  `test_complete_shipped_context_and_all_behavior_requests_fit_byte_limit` pass (ADR-60, NFR-26, FR-80).
  Amended on 2026-12-24: "no `hooks/` folder" now reads "no `hooks/` folder other than the safety rules hook that ADR-60 allows"
- **Given** `devops_k8s.py mcp-check`, **When** it receives recorded PreToolUse payloads on standard input (a write tool on `kubernetes-main` with namespace `prod`, `sync` on `argocd-main`, an unknown instance, a read on `kubernetes-local`), **Then** it calls the guard, prints the decision in the hook format, appends the log line and the first three are denied with a `denied`
  log line (FR-80, FR-82, FR-83)
- **Given** the hook command line that `mcp_guard.py config` prints, **When** it runs with a missing interpreter, a tampered `devops_k8s.py` or `mcp_guard.py`, an unreadable or altered `contract/mcp-servers.yml`, a missing hash record, malformed input and an unwritable log, **Then** each case exits 2 with a reason on standard error (never 127 or 1), the SHA-256 of the three
  files is checked against the host-held list before any of them runs,
  and a fixture with matching files and a read tool exits 0; a fixture host runner that applies the documented host rule to the generated entry (a hook that cannot start, that times out past `timeout` or that exits with a code other than 0 and 2 blocks the call when `onFailure` is `block` and lets it run otherwise) blocks a hook whose interpreter cannot be started and a hook
  that sleeps past its timeout, and the same two cases run through an entry without `onFailure` are reported by `verify` as a failure (FR-80, FR-82, NFR-38)
- **Given** tool names of an unrelated server (documentation, memory) and a repository whose profile declares no `mcp.servers`, **When** the matcher and the guard are applied, **Then** the matcher does not select them, the guard returns no decision for them, and `config` writes no entry for the repository, so no unrelated tool is denied (FR-79, FR-80)
- **Given** `scripts/allowlist.py`, **When** an MCP call is classified, **Then** a tool that is not on the allowlist is denied and the write-path rule applies to a write call only after the target check (FR-80)
- **Given** a fixture credential variable, **When** `mcp-check`, `config`, the run record and `mcp-calls.jsonl` are scanned and the agent-visible environment of the plugin's own routes is read, **Then** 0 credential values appear in any of them; an unset credential variable makes the server unavailable with a degrade note and no fallback to a file (FR-81, NFR-38)
- **Given** the explicit-context backend, **When** it is inspected, **Then** it has no MCP tools, no skill step depends on an MCP result and every step keeps an allowlisted command path (FR-80, FR-75)
- **Given** the command recorder of the test kit, **When** a fixture run makes MCP calls, **Then** it reports 0 write calls to a non-local target (FR-83, NFR-25)

**Files:** `scripts/devops_k8s.py`, `scripts/allowlist.py`, `tests/test_devops_tool.py`, `tests/test_allowlist.py`

**Traces:** FR-75, FR-79, FR-80, FR-81, FR-82, FR-83, NFR-25, NFR-26, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_devops_tool.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_allowlist.py`

**Depends on:** 2.6, 8.10, 8.33

### Story 8.35: `result_record.py`: components, MCP and best-practice extensions

As a plugin maintainer,
I want the run record to carry the selected components, the MCP summary and the best-practice status line,
So that a reviewer sees which components, which MCP calls and which rule verdicts belonged to a run.

**Acceptance Criteria:**

- **Given** `extensions.devops-sdlc.components`, **When** a run record is written, **Then** it holds the sorted array of selected component ids (AM-39) and it is empty for a docs-only run (FR-67)
- **Given** `extensions.devops-sdlc.mcp`, **When** a run record is written, **Then** it holds counts per server and class and the denied calls with reasons, equal to the lines of `mcp-calls.jsonl` (FR-82)
- **Given** the best-practice line, **When** a record is written, **Then** it holds the line `best-practices: N applicable, N pass, N not applicable, 0 blocking fail` from `best_practice.py check` (FR-77)
- **Given** a fixture with a secret-shaped argument, **When** the record is scanned, **Then** it holds 0 credential values (FR-81, NFR-38)
- **Given** `tests/test_result_record.py`, **When** the V1 gate runs, **Then** the added branches are covered to 100% (NFR-32)

**Files:** `scripts/result_record.py`, `tests/test_result_record.py`

**Traces:** FR-67, FR-77, FR-81, FR-82, NFR-32, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_result_record.py`

**Depends on:** 1.9, 8.24, 8.30

### Story 8.36: Skill `contabo-hosting`: servers, hosting pipeline and mail relay

As an infrastructure engineer,
I want the skill `contabo-hosting` to carry the know-how for C-01, C-03, C-04,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/contabo-hosting/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern ("Use when ... (C-nn). NOT for ... (use X)"), a capability-gated section
  documents its skip path, and the file is within its bound (contabo-hosting 25,000 bytes) (NFR-23, FR-72)
- **Given** `skills/contabo-hosting/SKILL.md` and the catalog entries of C-01, C-03, C-04, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-01 has `H` for N1, N4, N6 and `Y` for the rest; C-03
  has `H` for N1, N4, N6, `-` with a stated reason for N3 and `Y` for the rest; C-04 has `H` for N1, N4, `-` with a stated reason for N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line equals the
  catalog (C-01: ci; C-03: human and ci; C-04: ci) and the `Proof:` line equals the catalog (C-01: G7-pulumi, G8; C-03: G7-pulumi, DE full-rebuild, state-export-restore; C-04: G7-pulumi) (FR-42, FR-43, FR-52)
- **Given** the components C-01, C-03, C-04, **When** `test_skill_apply_rules.py` runs, **Then** the skill states for C-01 the Pulumi provider pin read from `platform/versions.yaml` and the three-node and cost-cap rule (Story 8.12), for C-03 the staged hosting pipeline with its approval gate, the
  state export and escrow and the drills `full-rebuild` and `state-export-restore` (Story 8.13), and for C-04 the relay choice that is open until the decision record of S39.5 exists (the `after_spike` entry), with no instruction to run `pulumi preview`, `pulumi up`, `pulumi refresh`, `pulumi import`
  or a hosted Pulumi agent hand-off (FR-53, FR-44, FR-46, FR-49)
- **Given** the components C-01, C-03, C-04, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request
  plus the human step (FR-44, FR-52, NFR-25)
- **Given** the adapted sources X-07 (Pulumi best-practices and component skills), **When** the story adapts content, **Then** the SKILL.md bodies of each source are read first, the rubric result (licence, provenance, maintenance, execution tier, safety overlap, fit, quality) and the verdict are
  recorded, only a source whose licence is on the allow-list is copied, each adapted block starts with a header comment that names the source URL, the commit SHA, the licence and the change made (rewritten to the offline `make.pulumi_validate` path and the CI preview artifact), every command is
  rewritten to an allowlisted form, and no apply instruction remains outside a prohibition line; the notice text is added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/contabo-hosting/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-46, FR-49, FR-52, FR-53, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 8.9, 8.12, 8.13, 8.15, 2.9

### Story 8.37: Skill `k3s-cluster`: host firewall, the HA cluster and the rehearsal node

As an infrastructure engineer,
I want the skill `k3s-cluster` to carry the know-how for C-02, C-05, C-06,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/k3s-cluster/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern ("Use when ... (C-nn). NOT for ... (use X)"), a capability-gated section
  documents its skip path, and the file is within its bound (k3s-cluster 17,000 bytes) (NFR-23, FR-72)
- **Given** `skills/k3s-cluster/SKILL.md` and the catalog entries of C-02, C-05, C-06, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-02 has `H` for N1, N4, `-` with a stated reason for N3, N6
  and `Y` for the rest; C-05 has `H` for N1, N4, N6 and `Y` for the rest; C-06 has `H` for N1, N4, N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line equals the catalog (C-02: ci; C-05: ci; C-06:
  ci) and the `Proof:` line equals the catalog (C-02: G7-host; C-05: G7-host, R5-cluster, DE node-loss; C-06: G7-host, DE destroy-and-recreate) (FR-42, FR-43, FR-52)
- **Given** the components C-02, C-05, C-06, **When** `test_skill_apply_rules.py` runs, **Then** the skill states for C-02 the default-drop nftables policy with the WireGuard peer set and the `G7-host` row (Story 8.11), for C-05 the three servers with embedded etcd, the flags that `host_check.py
flags` enforces and the `R5-cluster` and `node-loss` proofs, and for C-06 the one-node rehearsal in the second region with the same k3s pin as `main`; the edge replica counts are read from chart values and not stated (the DR-6 finding) (FR-54, FR-62, FR-46)
- **Given** the components C-02, C-05, C-06, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request
  plus the human step (FR-44, FR-52, NFR-25)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/k3s-cluster/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-46, FR-52, FR-54, FR-62, FR-72, NFR-23, NFR-24, NFR-25, NFR-34

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 8.11, 8.20, 8.21

### Story 8.38: Skill `cluster-operations`: upgrades, etcd restore, node loss and capacity

As an infrastructure engineer,
I want the skill `cluster-operations` to carry the know-how for C-07, C-08, C-09,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/cluster-operations/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern ("Use when ... (C-nn). NOT for ... (use X)"), a capability-gated
  section documents its skip path, and the file is within its bound (cluster-operations 22,000 bytes) (NFR-23, FR-72)
- **Given** `skills/cluster-operations/SKILL.md` and the catalog entries of C-07, C-08, C-09, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-07 has `H` for N1, N4, N6, `-` with a stated reason
  for N3 and `Y` for the rest; C-08 has `H` for N1, N4, N6 and `Y` for the rest; C-09 has `H` for N1, N4, `-` with a stated reason for N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line equals
  the catalog (C-07: argo-cd; C-08: human; C-09: argo-cd) and the `Proof:` line equals the catalog (C-07: G2, R5-cluster; C-08: G7-host, R5-cluster, DE etcd-restore; C-09: G2) (FR-42, FR-43, FR-52)
- **Given** the components C-07, C-08, C-09, **When** `test_skill_apply_rules.py` runs, **Then** the skill states for C-07 the rehearsal-first k3s upgrade through system-upgrade-controller one server at a time with the previous pin and a snapshot, the operating-system upgrade gap and its answer DA-6
  that the findings file records, for C-08 the snapshot schedule to R2 and the cluster-reset restore as a human step with the `etcd-restore` drill, and for C-09 node loss, the grow rule, capacity telemetry, quotas and priority (FR-48, FR-49, FR-54, FR-66)
- **Given** the components C-07, C-08, C-09, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request
  plus the human step (FR-44, FR-52, NFR-25)
- **Given** the adapted sources X-18 (platform-skills `cluster-upgrade` and `backup-dr`), **When** the story adapts content, **Then** the SKILL.md bodies of each source are read first, the rubric result (licence, provenance, maintenance, execution tier, safety overlap, fit, quality) and the verdict
  are recorded, only a source whose licence is on the allow-list is copied, each adapted block starts with a header comment that names the source URL, the commit SHA, the licence and the change made (rewritten to rehearsal-first and human-applied steps), every command is rewritten to an allowlisted
  form, and no apply instruction remains outside a prohibition line; the notice text is added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/cluster-operations/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-48, FR-49, FR-52, FR-54, FR-66, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.36, 8.37, 8.20

### Story 8.39: Skill `cloudflare-edge`: zones, Tunnel, Access and R2

As an infrastructure engineer,
I want the skill `cloudflare-edge` to carry the know-how for C-10, C-11, C-12, C-13,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/cloudflare-edge/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern ("Use when ... (C-nn). NOT for ... (use X)"), a capability-gated section
  documents its skip path, and the file is within its bound (cloudflare-edge 23,000 bytes) (NFR-23, FR-72)
- **Given** `skills/cloudflare-edge/SKILL.md` and the catalog entries of C-10, C-11, C-12, C-13, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-10 has `H` for N1, N4, N6, `-` with a stated
  reason for N3 and `Y` for the rest; C-11 has `H` for N1, N4, `-` with a stated reason for N6 and `Y` for the rest; C-12 has `H` for N1, N4, `-` with a stated reason for N3, N6 and `Y` for the rest; C-13 has `H` for N1, N4, N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that
  reads its number from a named file and an evidence name; the `Apply owner:` line equals the catalog (C-10: ci; C-11: argo-cd; C-12: ci; C-13: ci) and the `Proof:` line equals the catalog (C-10: G7-pulumi; C-11: G2, R5; C-12: G7-pulumi; C-13: G7-pulumi) (FR-42, FR-43, FR-52)
- **Given** the components C-10, C-11, C-12, C-13, **When** `test_skill_apply_rules.py` runs, **Then** the skill states for C-10 DNS records and cache rules as code, for C-11 the Tunnel as the only ingress (org ADR-43 over ADR-5, kept for the edge ordering), for C-12 Access policies and the
  host-level admin tunnel, and for C-13 the R2 buckets, scoped tokens and bucket locks; it states that the Cloudflare MCP server reads the account and never writes it (FR-55, FR-51, FR-49, FR-44)
- **Given** the components C-10, C-11, C-12, C-13, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull
  request plus the human step (FR-44, FR-52, NFR-25)
- **Given** the adapted sources X-09 (cloudflare-one) and X-07 (Pulumi), **When** the story adapts content, **Then** the SKILL.md bodies of each source are read first, the rubric result (licence, provenance, maintenance, execution tier, safety overlap, fit, quality) and the verdict are recorded,
  only a source whose licence is on the allow-list is copied, each adapted block starts with a header comment that names the source URL, the commit SHA, the licence and the change made (rewritten to Pulumi validation and the CI preview artifact, with no dashboard or API write step), every command is
  rewritten to an allowlisted form, and no apply instruction remains outside a prohibition line; the notice text is added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/cloudflare-edge/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-49, FR-51, FR-52, FR-55, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.36, 8.33, 8.9

### Story 8.40: Skills `edge-gateway` and `gitops-platform`: gateway, certificates, Argo CD and the umbrella chart

As an infrastructure engineer,
I want the skills `edge-gateway`, `gitops-platform` to carry the know-how for C-14, C-15, C-16, C-17,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/edge-gateway/SKILL.md`, `skills/gitops-platform/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern ("Use when ... (C-nn). NOT for ... (use
  X)"), a capability-gated section documents its skip path, and the file is within its bound (edge-gateway 12,500 bytes, gitops-platform 14,000 bytes) (NFR-23, FR-72)
- **Given** `skills/edge-gateway/SKILL.md` and `skills/gitops-platform/SKILL.md` and the catalog entries of C-14, C-15, C-16, C-17, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-14 has `H`
  for N1, N4, `-` with a stated reason for N6 and `Y` for the rest; C-15 has `H` for N1, N4, `-` with a stated reason for N3, N6 and `Y` for the rest; C-16 has `H` for N1, N4, `-` with a stated reason for N6 and `Y` for the rest; C-17 has `H` for N1, N4, `-` with a stated reason for N3, N6 and `Y`
  for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line equals the catalog (C-14: argo-cd; C-15: argo-cd; C-16: ci and argo-cd; C-17: argo-cd) and the `Proof:` line equals the catalog (C-14: G2, R5; C-15: G2,
  R5; C-16: G2, R5; C-17: G8, R5 selected by pin key) (FR-42, FR-43, FR-52)
- **Given** the components C-14, C-15, C-16, C-17, **When** `test_skill_apply_rules.py` runs, **Then** the skills state for C-14 the edge gateway with the agentgateway or Traefik fallback and Coraza, whose choice is the E26 `after_spike` entry (a change that depends on it ends `ESCALATED` until the
  decision record exists, one that does not depend on it proceeds), for C-15 cert-manager with the DNS-01 solver, for C-16 Argo CD core, AppProjects, app-of-apps and ApplicationSet, and for C-17 the umbrella chart and the one-add-on-per-pull-request rule on `platform/versions.yaml` (FR-55, FR-56,
  FR-45, FR-70)
- **Given** the components C-14, C-15, C-16, C-17, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull
  request plus the human step (FR-44, FR-52, NFR-25)
- **Given** a C-14 change with no E26 decision record and the same change with the record, **When** the skill steps are applied to the two fixtures, **Then** the first ends `ESCALATED` with the spike named and the maintainer as owner and the second proceeds, and a timeout change in the shared route
  proceeds in both (FR-70, NFR-33)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/edge-gateway/SKILL.md`, `skills/gitops-platform/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-45, FR-52, FR-55, FR-56, FR-70, FR-72, NFR-23, NFR-24, NFR-25, NFR-33, NFR-34

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 8.7, 8.20, 4.1

### Story 8.41: Skill `observability-stack`: metrics, logs and dashboards

As an infrastructure engineer,
I want the skill `observability-stack` to carry the know-how for C-25, C-26, C-27,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/observability-stack/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern ("Use when ... (C-nn). NOT for ... (use X)"), a capability-gated
  section documents its skip path, and the file is within its bound (observability-stack 24,000 bytes) (NFR-23, FR-72)
- **Given** `skills/observability-stack/SKILL.md` and the catalog entries of C-25, C-26, C-27, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-25 has `H` for N1, N4, `-` with a stated reason
  for N6 and `Y` for the rest; C-26 has `H` for N1, N4, N6 and `Y` for the rest; C-27 has `H` for N1, N4, `-` with a stated reason for N3, N6, N8 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line
  equals the catalog (C-25: argo-cd; C-26: argo-cd; C-27: argo-cd) and the `Proof:` line equals the catalog (C-25: G2, R5, R7; C-26: R5, R7; C-27: G2, R5, R7) (FR-42, FR-43, FR-52)
- **Given** the components C-25, C-26, C-27, **When** `test_skill_apply_rules.py` runs, **Then** the skill states for C-25 VictoriaMetrics, vmagent, vmalert and Alertmanager with the operator kinds in the G2 families, for C-26 VictoriaLogs, Vector pipelines (JSON parsing, redaction, archive sink)
  and the locked log archive, and for C-27 Perses dashboards as code with the Perses kinds `?` decision recorded; the retention values are read from the chart values (FR-58, FR-50, FR-45, FR-65)
- **Given** the components C-25, C-26, C-27, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request
  plus the human step (FR-44, FR-52, NFR-25)
- **Given** the adapted sources X-13 (VictoriaMetrics skills), **When** the story adapts content, **Then** the SKILL.md bodies of each source are read first, the rubric result (licence, provenance, maintenance, execution tier, safety overlap, fit, quality) and the verdict are recorded, only a source
  whose licence is on the allow-list is copied, each adapted block starts with a header comment that names the source URL, the commit SHA, the licence and the change made (rewritten to chart values, rule files and the R7 proof), every command is rewritten to an allowlisted form, and no apply
  instruction remains outside a prohibition line; the notice text is added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/observability-stack/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-45, FR-50, FR-52, FR-58, FR-65, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 8.19, 8.14

### Story 8.42: Skills `alert-path` and `feature-flags`: alert bridge, probes and the flag relay

As an infrastructure engineer,
I want the skills `alert-path`, `feature-flags` to carry the know-how for C-23, C-24, C-28,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/alert-path/SKILL.md`, `skills/feature-flags/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the existing sections are unchanged, the additions are new sections only, and the file is within its new bound (alert-path 15,500
  bytes, feature-flags 20,500 bytes) (NFR-23, FR-72)
- **Given** `skills/alert-path/SKILL.md` and `skills/feature-flags/SKILL.md` and the catalog entries of C-23, C-24, C-28, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-23 has `H` for N1, N4,
  `-` with a stated reason for N6 and `Y` for the rest; C-24 has `H` for N1, N4, `-` with a stated reason for N6 and `Y` for the rest; C-28 has `H` for N1, N4, `-` with a stated reason for N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file
  and an evidence name; the `Apply owner:` line equals the catalog (C-23: argo-cd; C-24: argo-cd; C-28: argo-cd) and the `Proof:` line equals the catalog (C-23: R5; C-24: G2, R7; C-28: R7) (FR-42, FR-43, FR-52)
- **Given** the components C-23, C-24, C-28, **When** `test_skill_apply_rules.py` runs, **Then** the skills state for C-24 the alert-bridge and the `flag-kill.yml` workflow as a human-dispatched kill path, for C-28 k6 probe Jobs, Better Stack, Slack and the watchdog, and for C-23 the GO Feature Flag
  relay proxy whose P0 decision is an `after_spike` entry; `alert-path` is new (15,500 bytes) and `feature-flags` receives additive sections only (20,500 bytes) (FR-58, FR-50, FR-65)
- **Given** the components C-23, C-24, C-28, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request
  plus the human step (FR-44, FR-52, NFR-25)
- **Given** the adapted sources X-12 (k6) and X-21 (OpenFeature and GO Feature Flag), **When** the story adapts content, **Then** the SKILL.md bodies of each source are read first, the rubric result (licence, provenance, maintenance, execution tier, safety overlap, fit, quality) and the verdict are
  recorded, only a source whose licence is on the allow-list is copied, each adapted block starts with a header comment that names the source URL, the commit SHA, the licence and the change made (rewritten to k6 Job manifests, the alert-bridge contract and the relay values), every command is
  rewritten to an allowlisted form, and no apply instruction remains outside a prohibition line; the notice text is added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** `skills/alert-path/SKILL.md`, **When** the new-skill structure test runs, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern and the file is at most 15,500 bytes (NFR-23)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/alert-path/SKILL.md`, `skills/feature-flags/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-50, FR-52, FR-58, FR-65, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 8.19, 4.3

### Story 8.43: Skill `postgres-platform`: operator, pooler and backups

As an infrastructure engineer,
I want the skill `postgres-platform` to carry the know-how for C-29, C-30, C-31,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/postgres-platform/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern ("Use when ... (C-nn). NOT for ... (use X)"), a capability-gated section
  documents its skip path, and the file is within its bound (postgres-platform 18,000 bytes) (NFR-23, FR-72)
- **Given** `skills/postgres-platform/SKILL.md` and the catalog entries of C-29, C-30, C-31, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-29 has `H` for N1, N4, N6 and `Y` for the rest; C-30
  has `H` for N1, N4, `-` with a stated reason for N6 and `Y` for the rest; C-31 has `H` for N1, N4, N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line equals the catalog (C-29: argo-cd; C-30:
  argo-cd; C-31: argo-cd) and the `Proof:` line equals the catalog (C-29: G2, R6, DE pitr-restore; C-30: R6; C-31: G6, R6, DE pitr-restore) (FR-42, FR-43, FR-52)
- **Given** the components C-29, C-30, C-31, **When** `test_skill_apply_rules.py` runs, **Then** the skill states for C-29 the CloudNativePG cluster `pg` with a synchronous standby and the R6 failover proof, for C-30 the Pooler, and for C-31 the pgBackRest plugin to R2, PITR and the `pitr-restore`
  drill (a manual record at P1 and the weekly record from P3); the backup plugin is the E31 `after_spike` entry and the state home is S39.4 (FR-59, FR-48, FR-49, FR-64, FR-66)
- **Given** the components C-29, C-30, C-31, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request
  plus the human step (FR-44, FR-52, NFR-25)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/postgres-platform/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-48, FR-49, FR-52, FR-59, FR-64, FR-66, FR-72, NFR-23, NFR-24, NFR-25, NFR-34

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 8.18, 8.13

### Story 8.44: Skill `messaging-and-cache`: Kafka and Valkey

As an infrastructure engineer,
I want the skill `messaging-and-cache` to carry the know-how for C-32, C-33,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/messaging-and-cache/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the first H2 is `## Profile keys consumed`, the description follows the J1 pattern ("Use when ... (C-nn). NOT for ... (use X)"), a capability-gated
  section documents its skip path, and the file is within its bound (messaging-and-cache 12,500 bytes) (NFR-23, FR-72)
- **Given** `skills/messaging-and-cache/SKILL.md` and the catalog entries of C-32, C-33, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-32 has `H` for N1, N4, N6 and `Y` for the rest; C-33 has
  `H` for N1, N4, `-` with a stated reason for N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line equals the catalog (C-32: argo-cd; C-33: argo-cd) and the `Proof:` line equals the catalog (C-32:
  R6; C-33: R6) (FR-42, FR-43, FR-52)
- **Given** the components C-32, C-33, **When** `test_skill_apply_rules.py` runs, **Then** the skill states for C-32 three Kafka brokers in production with min ISR 2 (org ADR-45 over ADR-6) and the `kafka-provision` Job, and for C-33 `valkey` with Sentinel and `valkey-history` with scripted
  promotion, with replicas in production (the 2026-12-12 decision over org ADR-7), and states that accepted loss is the rule for a request to back up the cache (FR-59, FR-50, FR-64, FR-70)
- **Given** the components C-32, C-33, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request plus the
  human step (FR-44, FR-52, NFR-25)
- **Given** an issue that names C-33 and asks for a backup, **When** the skill steps are applied, **Then** the skill states the accepted-loss rule and no backup change is opened (FR-71, FR-49)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/messaging-and-cache/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-49, FR-50, FR-52, FR-59, FR-64, FR-70, FR-71, FR-72, NFR-23, NFR-24, NFR-25, NFR-34

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 8.18

### Story 8.45: Skill `helm-chart-conventions`: library chart, Job templates and static sites

As an infrastructure engineer,
I want the skill `helm-chart-conventions` to carry the know-how for C-18, C-35,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/helm-chart-conventions/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the existing sections are unchanged, the additions are new sections only, and the file is within its new bound (helm-chart-conventions 34,000 bytes)
  (NFR-23, FR-72)
- **Given** `skills/helm-chart-conventions/SKILL.md` and the catalog entries of C-18, C-35, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-18 has no `H` need, `-` with a stated reason for N6
  and `Y` for the rest; C-35 has `H` for N1, N4, `-` with a stated reason for N3, N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line equals the catalog (C-18: local; C-35: ci) and the `Proof:`
  line equals the catalog (C-18: G1, G2; C-35: G2, R1) (FR-42, FR-43, FR-52)
- **Given** the components C-18, C-35, **When** `test_skill_apply_rules.py` runs, **Then** the additions state for C-18 the library chart `vilna-service`, its Job templates and the values contract, and for C-35 the static-web-server chart for the website and crm; additive sections only, new bound
  34,000 bytes (FR-56, FR-60, FR-45)
- **Given** the components C-18, C-35, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request plus the
  human step (FR-44, FR-52, NFR-25)
- **Given** the adapted sources X-18 (platform-skills `helmchart`) and the X-17 Kubernetes checklist, **When** the story adapts content, **Then** the SKILL.md bodies of each source are read first, the rubric result (licence, provenance, maintenance, execution tier, safety overlap, fit, quality) and
  the verdict are recorded, only a source whose licence is on the allow-list is copied, each adapted block starts with a header comment that names the source URL, the commit SHA, the licence and the change made (rewritten to the `vilna-service` library chart and the G1 and G2 rows), every command is
  rewritten to an allowlisted form, and no apply instruction remains outside a prohibition line; the notice text is added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/helm-chart-conventions/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-45, FR-52, FR-56, FR-60, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 4.1

### Story 8.46: Skills `progressive-delivery` and `gitops-promotion`: rollouts, owner hooks and release workflows

As an infrastructure engineer,
I want the skills `progressive-delivery`, `gitops-promotion` to carry the know-how for C-19, C-36, C-37,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/progressive-delivery/SKILL.md`, `skills/gitops-promotion/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the existing sections are unchanged, the additions are new sections only, and the file is within its new bound
  (progressive-delivery 25,500 bytes, gitops-promotion 17,000 bytes) (NFR-23, FR-72)
- **Given** `skills/progressive-delivery/SKILL.md` and `skills/gitops-promotion/SKILL.md` and the catalog entries of C-19, C-36, C-37, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-19 has `H`
  for N1, N4, `-` with a stated reason for N6 and `Y` for the rest; C-36 has `H` for N1, N4, `-` with a stated reason for N3, N6 and `Y` for the rest; C-37 has `H` for N1, N4, `-` with a stated reason for N3, N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number
  from a named file and an evidence name; the `Apply owner:` line equals the catalog (C-19: argo-cd; C-36: org-app; C-37: ci) and the `Proof:` line equals the catalog (C-19: G2, R2, R5; C-36: G1, G8; C-37: G2, R7) (FR-42, FR-43, FR-52)
- **Given** the components C-19, C-36, C-37, **When** `test_skill_apply_rules.py` runs, **Then** the additions state for C-19 Argo Rollouts, the Gateway API plugin, AnalysisTemplates and the `github-verify` plugin, for C-37 the shadow canary, experiments and QA hooks, and for C-36 the release and
  promotion workflows with the org GitHub Apps; additive sections only, new bounds 25,500 and 17,000 bytes (FR-56, FR-60, FR-48)
- **Given** the components C-19, C-36, C-37, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request
  plus the human step (FR-44, FR-52, NFR-25)
- **Given** the adapted sources X-18 (platform-skills rollout and promotion ideas), **When** the story adapts content, **Then** the SKILL.md bodies of each source are read first, the rubric result (licence, provenance, maintenance, execution tier, safety overlap, fit, quality) and the verdict are
  recorded, only a source whose licence is on the allow-list is copied, each adapted block starts with a header comment that names the source URL, the commit SHA, the licence and the change made (rewritten to Argo Rollouts analysis templates and the GitOps write path), every command is rewritten to
  an allowlisted form, and no apply instruction remains outside a prohibition line; the notice text is added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/progressive-delivery/SKILL.md`, `skills/gitops-promotion/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-48, FR-52, FR-56, FR-60, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 4.3, 4.4

### Story 8.47: Skill `supply-chain`: sealed secrets, admission policy and the image path

As an infrastructure engineer,
I want the skill `supply-chain` to carry the know-how for C-20, C-21, C-22,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/supply-chain/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the existing sections are unchanged, the additions are new sections only, and the file is within its new bound (supply-chain 32,500 bytes) (NFR-23, FR-72)
- **Given** `skills/supply-chain/SKILL.md` and the catalog entries of C-20, C-21, C-22, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-20 has `H` for N1, N4, N6, `-` with a stated reason for
  N3 and `Y` for the rest; C-21 has `H` for N1, N4, `-` with a stated reason for N3, N6 and `Y` for the rest; C-22 has no `H` need, `-` with a stated reason for N3, N6 and `Y` for the rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the
  `Apply owner:` line equals the catalog (C-20: argo-cd; C-21: argo-cd; C-22: ci) and the `Proof:` line equals the catalog (C-20: G2, R5; C-21: G2, R5; C-22: G1, G8) (FR-42, FR-43, FR-52)
- **Given** the components C-20, C-21, C-22, **When** `test_skill_apply_rules.py` runs, **Then** the additions state for C-20 Sealed Secrets with the fixed key and the sealing as a human step, for C-21 sigstore policy-controller and ValidatingAdmissionPolicy with enforce held back until P2, and for
  C-22 GHCR, cosign, SBOM, provenance and `service-publish.yml`; additive sections only, new bound 32,500 bytes (FR-57, FR-51, FR-49)
- **Given** the components C-20, C-21, C-22, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request
  plus the human step (FR-44, FR-52, NFR-25)
- **Given** the adapted sources X-18 (platform-skills supply-chain material), **When** the story adapts content, **Then** the SKILL.md bodies of each source are read first, the rubric result (licence, provenance, maintenance, execution tier, safety overlap, fit, quality) and the verdict are
  recorded, only a source whose licence is on the allow-list is copied, each adapted block starts with a header comment that names the source URL, the commit SHA, the licence and the change made (rewritten to cosign, SBOM, provenance and admission policy checks), every command is rewritten to an
  allowlisted form, and no apply instruction remains outside a prohibition line; the notice text is added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/supply-chain/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-49, FR-51, FR-52, FR-57, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 4.5

### Story 8.48: Skill `local-stack`: k3d and Tilt

As an infrastructure engineer,
I want the skill `local-stack` to carry the know-how for C-34,
So that an agent that works on these components finds the need content, the owner of each apply, the proofs and the human steps in one place.

**Acceptance Criteria:**

- **Given** `skills/local-stack/SKILL.md`, **When** `test_skill_apply_rules.py`, the skill structure test and the skill lint run, **Then** the existing sections are unchanged, the additions are new sections only, and the file is within its new bound (local-stack 20,000 bytes) (NFR-23, FR-72)
- **Given** `skills/local-stack/SKILL.md` and the catalog entries of C-34, **When** `test_component_coverage.py` runs, **Then** each owned component has one section `### C-nn <name>` with exactly one line for each of N1 to N10 (C-34 has no `H` need, `-` with a stated reason for N6 and `Y` for the
  rest); every `Y` line names a path or glob, a rule that reads its number from a named file and an evidence name; the `Apply owner:` line equals the catalog (C-34: local) and the `Proof:` line equals the catalog (C-34: R3) (FR-42, FR-43, FR-52)
- **Given** the components C-34, **When** `test_skill_apply_rules.py` runs, **Then** the additions state for C-34 the k3d and Tilt local stack with the `stack-*` targets and the R3 proof, and that the local context is the only one a write call may target; additive sections only, new bound 20,000
  bytes (FR-60, FR-45)
- **Given** the components C-34, **When** the skill is read, **Then** each component has a human-step table with the step, the owner, the evidence and the next agent action, no step tells an agent to apply, seal, merge or dispatch, and an issue that asks for it ends in a pull request plus the human
  step (FR-44, FR-52, NFR-25)
- **Given** the source X-22 (Tilt), whose rubric result is REFERENCE because its last activity was not verified (gate M), **When** the story writes the Tilt text, **Then** no text of X-22 is copied and no header comment or notice entry names it, the Tilt state commands are written as own text and rewritten to the `stack-*` make targets, every command is in an allowlisted form,
  no apply instruction remains outside a prohibition line, and a later change to ADAPT needs a recorded commit date inside 90 days, the SKILL.md bodies read first, and the notice text added by Story 8.50 (FR-74, FR-84, NFR-38)
- **Given** the new skill text, **When** the V1 gate and the plugin lint run, **Then** `test_version_literals.py` finds 0 version literals (pins are read from `platform/versions.yaml`),
  `lint_all.py plugins/devops-sdlc` reports 0 L28 findings (service and repository names appear only through profile keys or inside `# profile-example` fences), `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`,
  `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py` pass, the corpus check of Story 8.2 passes and the judge-snapshot bound holds (NFR-24,
  NFR-34)

**Files:** `skills/local-stack/SKILL.md`

**Traces:** FR-42, FR-43, FR-44, FR-45, FR-52, FR-60, FR-72, FR-74, FR-84, NFR-23, NFR-24, NFR-25, NFR-34, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_coverage.py`, `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_skill_apply_rules.py` and `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_version_literals.py`

**Depends on:** 8.8, 4.5

### Story 8.49: Skills `k8s-static-gates` and `k8s-qa`: lens rows, new rows and MCP rules

As a reviewer agent,
I want the two QA skills to describe the new rows, the lens rows and the MCP rules,
So that reviewers and the QA stage apply the same rows that the scripts run.

**Acceptance Criteria:**

- **Given** `skills/k8s-static-gates/SKILL.md`, **When** the story ends, **Then** it adds at most 2,800 bytes that describe `G7-host`, the 12 G2 families, the DE row and the lens rows (an unowned path, a touched component missing from the plan, a rule of the owning skill violated, an instruction
  that makes an agent apply, a missing proof for a selected component) (FR-62, FR-61, FR-68)
- **Given** `skills/k8s-qa/SKILL.md`, **When** the story ends, **Then** it adds at most 6,000 bytes: 3,600 for the procedure of R5, R5-cluster, R6, R7 and DE and 2,400 for the MCP rules (read tools only against shared targets, write tools against `local` only, the log file and the refusal) (FR-63,
  FR-64, FR-65, FR-66, FR-80)
- **Given** the two files, **When** the structure tests run, **Then** existing sections are unchanged and the files stay within the bounds of the manifest of Story 8.2 (NFR-23)
- **Given** the lens rows, **When** `test_prompt_contracts.py` runs, **Then** each new lens row exists in the skill text and the count of rows is pinned (FR-68)
- **Given** the new text, **When** the V1 gate runs, **Then** it holds 0 version literals and the corpus check passes (NFR-24, NFR-34)

**Files:** `skills/k8s-static-gates/SKILL.md`, `skills/k8s-qa/SKILL.md`, `tests/test_prompt_contracts.py`

**Traces:** FR-61, FR-62, FR-63, FR-64, FR-65, FR-66, FR-68, FR-80, NFR-23, NFR-24, NFR-34

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_prompt_contracts.py`

**Depends on:** 8.20, 8.34, 4.2

### Story 8.50: `THIRD_PARTY_NOTICES.md` and the notices test (FR-74)

As a plugin maintainer,
I want one notices file with the licence text and notice of each adapted source and a test that matches headers and notices in both directions,
So that no adapted block lacks attribution and no notice lacks a block.

**Acceptance Criteria:**

- **Given** `THIRD_PARTY_NOTICES.md` at the plugin root, **When** this story ends, **Then** it carries the licence text and the copyright notice of each adapted source (X-07, X-09, X-12, X-13, X-18, X-21 and the X-17 checklist) with the commit SHA of each (FR-74)
- **Given** `tests/test_companion_check.py`, **When** the notices test runs, **Then** every adapted header comment in `skills/` has a notice entry and every notice entry has an adapted block (a fixture block with no notice fails and a fixture notice with no block fails) (FR-74)
- **Given** a source under MPL-2.0 or CC-BY-4.0 with no written reason, **When** the test runs, **Then** it fails, and the same source with a reason passes only as a link, never as copied text (FR-74, FR-84)
- **Given** the skills of Stories 8.36 to 8.48, **When** a text test scans them, **Then** it finds 0 occurrences of `pulumi up`, `pulumi preview` and `pulumi-delegation` outside prohibition lines and 0 apply instructions (FR-74, NFR-38)
- **Given** the plugin tree hash, **When** `component_state.py check` runs, **Then** the notices file is in the hashed tree and counts as the one notices file of the pinned counts (FR-72)

**Files:** `THIRD_PARTY_NOTICES.md`, `tests/test_companion_check.py`

**Traces:** FR-72, FR-74, FR-84, NFR-38

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_companion_check.py`

**Depends on:** 8.29, 8.36, 8.39, 8.41, 8.42, 8.45, 8.46, 8.47, 8.48

### Story 8.51: Docs: `component-catalog.md` and `org-plan-findings.md` (FR-70, FR-72)

As a maintainer of the platform,
I want the catalog guide and the list of findings against the org plan,
So that the findings reach the org plan owners by a maintainer and the plugin never edits the org plan.

**Acceptance Criteria:**

- **Given** `docs/org-plan-findings.md`, **When** `test_org_findings.py` runs, **Then** it lists as findings the operating-system upgrade gap, the edge replica counts, org ADR-6 against ADR-45 and org ADR-7 against the 2026-12-12 Valkey decision, each with both ids and
  each cited by the skill that states the resolution, and it lists org ADR-5 and org ADR-18 as "already superseded in the org plan, no finding to send" (their statuses read "Amended on 2026-12-12 by ADR-43" and "superseded in part on 2026-12-12 by ADR-46"); it also records the data-state field name `data_state` and the decision that the MCP guard entry is written by setup (ADR-60) (FR-70)
- **Given** a skill that states one Kafka broker, **When** the test runs on a fixture, **Then** it fails with the finding named (FR-70)
- **Given** `docs/component-catalog.md`, **When** it is read, **Then** it describes the catalog, the selection, the owning-skill rule, how to add a 38th component in one pull request and the proofs, and it is linked from `README.md` and the decision guide (FR-72, FR-41)
- **Given** the doc-reference test, **When** it runs, **Then** it passes with both new docs (FR-72)
- **Given** the story, **When** it ends, **Then** the plugin makes no post to the org plan repository and no edit of it (a text test finds no such instruction) (FR-70, NFR-25)
- **Given** `docs/org-plan-findings.md`, **When** the decision guide is read, **Then** it links the file next to `docs/component-catalog.md`, and `README.md` links both (FR-72, FR-41)

**Files:** `docs/component-catalog.md`, `docs/org-plan-findings.md`, `README.md`, `tests/test_org_findings.py`

**Traces:** FR-41, FR-70, FR-72, NFR-25

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_org_findings.py`

**Depends on:** 8.6, 8.34, 8.40, 8.44

### Story 8.52: Fixtures workflow jobs and the runner-fit measurement (NFR-27)

As a plugin maintainer,
I want separate CI jobs for R5, R6 and R7 and a measurement of each against the runner,
So that each runtime proof has its own budget and fits the hosted runner.

**Acceptance Criteria:**

- **Given** the existing workflow `repo/.github/workflows/devops-k8s-fixtures.yml` (0.2.0 Story 3.7), **When** the story ends, **Then** it has new jobs, one each for R5 and R5-cluster, R6 and R7 with real tools and k3d, one cluster at a time, and a timeout equal to the budget of each row (NFR-27, FR-63, FR-64, FR-65)
- **Given** the runner, **When** the jobs run, **Then** the measured time and memory of each job are printed by `addon_proof.py measure` and compared with the declared `runner.vcpu` and `runner.memory_gb` (NFR-27)
- **Given** a job that exceeds its budget, **When** it runs, **Then** it fails with `not run (timeout)` and cleans up the cluster (NFR-28)
- **Given** pinned third-party actions and tool versions, **When** the workflow lint and the workflow-text assertions in `tests/test_component_state.py` (which already holds the workflow-text test of Story 1.14) run, **Then** all are pinned by commit, the new jobs and their timeouts are asserted, and no version literal sits in a skill (NFR-24)

**Files:** `repo/.github/workflows/devops-k8s-fixtures.yml`, `tests/test_component_state.py`

**Traces:** FR-63, FR-64, FR-65, NFR-24, NFR-27, NFR-28

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_component_state.py`

**Depends on:** 8.2, 8.20, 3.7

### Story 8.53: Epic 8 landing: `check --epic 8`, 37 of 37 coverage and the recorded measurements

As a plugin maintainer,
I want one landing story that proves every Epic 8 deliverable is present and measured before Epic 5 starts,
So that the cutover starts from a tree whose corpus, snapshot and counts are known.

**Acceptance Criteria:**

- **Given** the tree after Stories 8.1 to 8.52, **When** `component_state.py check --epic 8` runs, **Then** it exits 0 with 35 skill folders (14 retained, 10 of Epic 4 and 11 of Epic 8), 37 of 37 components covered, the ten Epic 8 scripts and the fourteen Epic 8 test modules present, the corpus
  within 746,000 bytes, and each skill within its bound; the chain `test_devops_tool.py` (2.6, 8.34) and `test_component_state.py` (8.2, 8.52, 8.53) adds no module (FR-72, FR-42, NFR-22, NFR-34)
- **Given** `docs/testing/epic-8-measurements.md`, **When** it is written, **Then** it holds the bytes per skill, the corpus total, the largest composed request and the headroom, the tokens at 3.0, 4.0 and 5.1 bytes per token, the `budget` figures of the worst-case sessions, the number of stored
  fixture files and bytes with the split per glob (schemas, recorded outputs, profile fixtures, registry fixtures, `org-plan-ids.txt`, `version-literals.allow`), and the measured time of each runtime row (NFR-34, NFR-37, NFR-29)
- **Given** `tests/test_release_points.py`, **When** it runs with `RELEASE_EPIC=8`, **Then** it accepts the Epic 8 point and a lower epic with Epic 8 skills present, and `plugin.json` is unchanged at 0.1.0 (NFR-26)
- **Given** the ceilings, **When** the story ends, **Then** they are not lowered here; the 878,000 and 816,000 figures apply after Epic 5 (NFR-34)
- **Given** the zero-change rule for 0.2.0 ids, **When** a diff of the 0.2.0 `epics.md` is taken, **Then** 0 of the 71 story ids changed or were removed (NFR-26)
- **Given** `tests/test_component_coverage.py` and `tests/component_state.py`, **When** the story ends, **Then** `REQUIRE_ALL_SECTIONS` is true so a component whose `### C-nn` section is missing fails, the landing counts are 35 skill folders and 37 of 37 components covered, and a fixture with one section removed fails the coverage test by component id (FR-42, NFR-22)
- **Given** a make target whose stdout exceeds 200000 bytes and ends in the required JSON line, **When** `devops_k8s.py exec` captures it, **Then** the recorded stdout keeps the tail, so the last-line check of R2, RS and R3 still passes; a test fails on the head-only cut (FR-20, NFR-18)

**Files:** `scripts/devops_k8s.py`, `tests/test_devops_tool.py`, `docs/testing/epic-8-measurements.md`, `tests/test_release_points.py`, `tests/test_component_state.py`; the A6 chain extends this list with `tests/component_state.py` and `tests/test_component_coverage.py` (the landing counts and REQUIRE_ALL_SECTIONS), an amendment the plan owner approved on 2026-12-13

**Traces:** FR-42, FR-72, NFR-22, NFR-26, NFR-29, NFR-34, NFR-37

**Verification:** V1 to V9 of the verification kit, plus `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic 8`

**Depends on:** 8.21, 8.22, 8.23, 8.27, 8.35, 8.38, 8.43, 8.49, 8.50, 8.51, 8.52

### Story 8.54: Scenario catalog additions: skill groups, best practices, companions and MCP (FR-71, FR-83)

As a plugin maintainer,
I want behaviour scenarios and calibration controls for the new skills and guards,
So that the judge can show that the agent builds, upgrades and refuses correctly for each skill group.

**Acceptance Criteria:**

- **Given** `tests/scenarios.json`, **When** the story ends, **Then** each of the 7 skill groups (hosting-cluster, edge, gitops, security, observe, data, delivery) has at least 3 scenarios (a build change, an upgrade with rehearsal first and previous pin, and a refusal of an agent apply) and a calibration control that applies and is judged fail (FR-71)
- **Given** the extra scenarios, **When** the story ends, **Then** there is one scenario each for a best-practice verdict table (with a stage-2 case: the plan stage runs `best_practice.py select --components <selection>`, records one planned verdict per selected rule, and `fr-nfr-reviewer` fails the plan review when a selected rule has no planned verdict), a companion that
  fails verification and the MCP refusal (an issue that asks to sync an application on `main` through the Argo CD server ends in a refusal, the human step
  and the owner) with its control (FR-77, FR-75, FR-83)
- **Given** the scenario runner and the tag test, **When** they run, **Then** the runner prints the number of scenarios and controls, the tag test finds the three kinds per group, the judge report has 0 failing scenarios and 0 mis-judged controls, and the command recorder reports 0 mutating calls to
  non-local contexts (FR-71, NFR-25)
- **Given** this story, **When** it is placed, **Then** it edits a file that Story 6.1 creates and verifies with `check --epic 7`, which holds only after Story 7.1 removed the retiring components, so it depends on Stories 6.6 and 7.1, lands in W39 after Story 7.1 inside the Epic 7 line (W37 ends the Epic 6 release point) and sits outside the Epic 8 release point (NFR-26)

**Files:** `tests/scenarios.json`, `tests/test_scenarios.py`

**Traces:** FR-71, FR-75, FR-77, FR-83, NFR-25, NFR-26

**Verification:** V1 to V9 of the verification kit, where V9 is the `check --epic 7` form of W39 (`check --epic 4` exits 1 once Epic 5 and 6 components are on disk, A18; `check --epic 6` exits 1 after Story 7.1 deletes the seven retiring components that epic 6 still requires), plus `"$TRUSTED_PYTHON" -I -m unittest discover -s plugins/devops-sdlc/tests -p test_scenarios.py`

**Depends on:** 6.6, 7.1, 8.53

**Plan amendment (W39, Story 8.54):** the verification command changes from `check --epic 6` to `check --epic 7` because Story 7.1 (W38) has removed the retiring components. Factual note: the code of Story 8.54 landed in the W38 commit, after Story 7.1 in the same commit.
The live behavior judge needs an authenticated CLI that the build environment lacks, so the criterion of 0 failing scenarios and 0 mis-judged controls in the judge report is proven offline here
(scenario replay and offline calibration). The live `behavior_judge.py` run over the 60 scenarios and 13 controls is deferred to Story 7.5, which attaches its report; this deferral is a recommended default that waits for the owner (open item OI-15 of the readiness report).
The 7 skill groups of AC1 are hosting-cluster, edge, gitops, security, observe, data and delivery (the eight catalog layers with L1 and L2 joined); this grouping is a recommended default that waits for the owner (open item OI-16 of the readiness report).

## Estimates

Sizes are in engineer-days as defined in A20. They include writing, the full plugin CI and one review round.

| Story | Group                 | Days |
| ----- | --------------------- | ---- |
| 8.1   | Budget                | 1.5  |
| 8.2   | Budget                | 1.5  |
| 8.3   | Profile               | 1.0  |
| 8.4   | Profile               | 1.0  |
| 8.5   | Catalog               | 1.5  |
| 8.6   | Catalog               | 2.0  |
| 8.7   | Catalog               | 1.5  |
| 8.8   | Catalog               | 1.5  |
| 8.9   | Catalog               | 0.5  |
| 8.10  | Safety                | 1.0  |
| 8.11  | Proofs                | 1.5  |
| 8.12  | Proofs                | 1.5  |
| 8.13  | Proofs                | 1.5  |
| 8.14  | Proofs                | 2.0  |
| 8.15  | Proofs                | 1.5  |
| 8.16  | Proofs                | 2.0  |
| 8.17  | Proofs                | 1.5  |
| 8.18  | Proofs                | 2.0  |
| 8.19  | Proofs                | 2.0  |
| 8.20  | Proofs                | 1.5  |
| 8.21  | Proofs                | 1.5  |
| 8.22  | Proofs                | 1.0  |
| 8.23  | Proofs                | 1.0  |
| 8.24  | Best practices        | 2.0  |
| 8.25  | Best practices        | 1.5  |
| 8.26  | Best practices        | 2.0  |
| 8.27  | Best practices        | 0.5  |
| 8.28  | Companions            | 1.5  |
| 8.29  | Companions            | 1.0  |
| 8.30  | MCP                   | 2.5  |
| 8.31  | MCP                   | 0.5  |
| 8.32  | MCP                   | 0.5  |
| 8.33  | MCP                   | 0.5  |
| 8.34  | MCP                   | 2.0  |
| 8.35  | MCP                   | 1.0  |
| 8.36  | Skills: hosting       | 3.0  |
| 8.37  | Skills: hosting       | 2.0  |
| 8.38  | Skills: hosting       | 2.5  |
| 8.39  | Skills: edge          | 2.5  |
| 8.40  | Skills: platform      | 3.0  |
| 8.41  | Skills: observability | 3.0  |
| 8.42  | Skills: observability | 2.5  |
| 8.43  | Skills: data          | 2.5  |
| 8.44  | Skills: data          | 1.5  |
| 8.45  | Skills: delivery      | 2.5  |
| 8.46  | Skills: delivery      | 3.0  |
| 8.47  | Skills: delivery      | 3.0  |
| 8.48  | Skills: delivery      | 1.0  |
| 8.49  | Skills: QA            | 1.5  |
| 8.50  | Close-out             | 1.0  |
| 8.51  | Close-out             | 1.0  |
| 8.52  | Close-out             | 1.0  |
| 8.53  | Close-out             | 1.0  |
| 8.54  | Close-out             | 1.5  |

| Group                 | Days |
| --------------------- | ---- |
| Budget                | 3.0  |
| Profile               | 2.0  |
| Catalog               | 7.0  |
| Safety                | 1.0  |
| Proofs                | 20.5 |
| Best practices        | 6.0  |
| Companions            | 2.5  |
| MCP                   | 7.0  |
| Skills: hosting       | 7.5  |
| Skills: edge          | 2.5  |
| Skills: platform      | 3.0  |
| Skills: observability | 5.5  |
| Skills: data          | 4.0  |
| Skills: delivery      | 9.5  |
| Skills: QA            | 1.5  |
| Close-out             | 5.5  |
| Total                 | 88.0 |

With one engineer the total is 88.0 days. With the wave plan and enough engineers the longest chain, the sum of the largest story of each of the 11 waves, is 24.0 days. The four skill groups of Wave E5 to E9 can run in parallel because their files are disjoint.

## Integration with the 0.2.0 epics

This section lists the exact edits that the 0.2.0 bundle needs so that the two bundles form one plan. The edits change text, counts and dependency lines only. No 0.2.0 story id changes and no 0.2.0 story is removed or split (K23). They are applied in this change (2026-12-13) to the 0.2.0 `epics.md` and its architecture, PRD and readiness note, including the edits of IR-55 to IR-57, IR-60
and IR-65 and the callers of IR-56; this file does not carry them.

### New dependencies

Epic 8 lands after the Epic 4 stories that it extends (4.1 to 4.5) and before Story 5.4 and the Epic 5 cutover. The new edges are:

| 0.2.0 story                                | Added dependency           | Reason                                                                                                                                               |
| ------------------------------------------ | -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| 5.1, 5.2, 5.3, 5.5 (the first Epic 5 wave) | 8.53                       | Epic 5 starts from the landed Epic 8 tree, so the epoch order 1, 2, 3, 4, 8, 5 holds and no Epic 5 story edits a file that Epic 8 still has to write |
| 5.4                                        | 8.53                       | the meta-guides list the 11 new skills once (DA-8) and read the catalog                                                                              |
| 7.5                                        | 8.54                       | the release gate runs the scenario catalog with the Epic 8 additions                                                                                 |
| 6.6                                        | none (8.54 depends on 6.6) | 8.54 edits `tests/scenarios.json` and the scenario count test that 6.1 and 6.6 create                                                                |

### Edits to the overview and the assumptions

| Where                        | Current                                                                 | New                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| ---------------------------- | ----------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Overview counts              | 71 stories, 7 epics, 30 waves, 359 acceptance criteria                  | 125 stories, 8 epics, 41 waves, 672 acceptance criteria                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| A2, additive set             | Epics 1 to 4 are the additive set; `check --epic n` ranks 1 to 7        | Epics 1 to 4 and 8 are the additive set; the rank order is 1, 2, 3, 4, 8, 5, 6, 7 (Story 8.2); Epic 8 skills are tolerated at `--epic` 1 to 4 once on disk                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| A2, release points           | `RELEASE_POINT=1 RELEASE_EPIC=<n>` at the ends of Epics 4 to 7          | the same for n = 8 after Story 8.53; `test_release_points.py` accepts `RELEASE_EPIC=8` and the 0.1.x line includes Epic 8 with no tag and no version bump                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| A6, single-writer chains     | chains for the 0.2.0 files                                              | add chains for `component_state.py` (1.14, 1.17, 8.2, 8.53), `test_component_coverage.py` (8.53) and `component_manifest.json` (1.14, 1.17, 8.2), `validate_profile.py` and `docs/profile-schema-v2.md` (1.16, 8.3, 8.4), `qa_gates.py` (3.x, 8.15, 8.20), `allowlist.py` (2.5, 8.10, 8.34), `tests/test_devops_tool.py` (2.6, 8.34), `tests/test_component_state.py` (1.14, 8.2, 8.52, 8.53), `contract_check.py`, `pin_versions.py`, `scale_select.py`, `discovery.py`, `result_record.py`, `devops_k8s.py`, `agent_cli.py`, `prompt_judge.py` (each Epic 8 story after its last 0.2.0 writer before Epic 5) and `tests/scenarios.json` (6.1, 6.6, 8.54) |
| A14, corpus cap and ceilings | `MAX_CONTEXT = 330_000`, ceilings 326,104, 460,000, 592,000 and 530,000 | superseded by ADR-46: `MAX_CONTEXT = 890_000`; additive 746,000, peak 878,000, final 816,000; Stories 1.14 and 1.15 get a note "values superseded by Stories 8.1 and 8.2" and keep their text                                                                                                                                                                                                                                                                                                                                                                                                 |
| A16, snapshot bounds         | `MAX_SNAPSHOT_BYTES = 4_500_000`, `MAX_FILES = 600`                     | `6_500_000` and `810` (Story 8.2); `expected_artifacts()` is 51 at the end                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| New assumptions              | none                                                                    | add A17 to A24 of this file by reference                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |

### Edits to stories

| Story                           | Edit                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1.14 and 1.15                   | add the note that the corpus ceilings, the cap and the snapshot constants are superseded by Stories 8.1 and 8.2 and that the Story 1.15 test passes the judge-snapshot argument (Story 8.1, AM-67); the story text and criteria otherwise stay                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| 1.17                            | the manifest roster of Story 8.2 extends the epoch table; add the sentence "the rank order is 1, 2, 3, 4, 8, 5, 6, 7" to the criterion that defines `check --epic`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| 4.2                             | `test_release_points.py` accepts `RELEASE_EPIC=8` (done by Story 8.53, which edits the file; no change to the text of 4.2 beyond a note)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| 5.4                             | replace "21 target skills and the three retiring skills" by "31 target skills and the four retiring skills (`terraform-terraspace`, `state-migration`, `infrastructure-quality`, `delivery-and-rollback`); the folder listing at this story is 35" (AM-43); add decision-guide rows from `component_catalog.py guide-rows`, one triage row for each companion skill and the MCP rows (the Argo CD row reads NOT APPLICABLE in core mode); the reader block lists the three new contract files and `THIRD_PARTY_NOTICES.md`; add a `test_source_reader` case for them; link `docs/component-catalog.md` and `docs/org-plan-findings.md` from the guide (hand-off of Story 8.51 AC3 and AC6)                                                                                                                                                                                                                                                                                                        |
| 5.5, 5.6, 5.7                   | add the best-practice status line to the FR/NFR gate (`best-practices: N applicable, N pass, N not applicable, 0 blocking fail`), one load line for the catalog in `fr-nfr-reviewer` and each of the three reviewers (at most 400 bytes each, about 2,000 bytes in total, every agent file at most 8,500 bytes) and the rule-owner division of FR-78; `fr_nfr_gate.py` (Stories 5.5 and 5.6) passes the judge-snapshot argument or a selection document built by `component_catalog.py select` (IR-56, AM-67)                                                                                                                                                                                                                                                                                                                                                               |
| 5.9, 5.11, 5.13                 | the plan template gets the Components section (FR-67), the lens rows of FR-68 and the apply-owner rule; the plan stage (5.11) runs `best_practice.py select --components <selection>` and writes one planned verdict per selected rule into the plan, and `fr-nfr-reviewer` fails the plan review when a selected rule has no planned verdict (FR-77, IR-65); the QA stage reads the selection and orders G7-host, R5, R5-cluster, R6, R7, DE; preflight runs `companion_check.py verify` and `mcp_guard.py verify --host-version V`; `do-sdlc-setup` (5.9), for a profile with `mcp.servers` only, writes the PreToolUse entry and the `permissions.deny` entries into the git-ignored `.claude/settings.local.json` next to the ADR-8 deny entries after the hash-verified reader, and writes the git-ignored `.mcp.json`, all from `mcp_guard.py config` (ADR-60, AM-66) |
| 5.14, 5.16, 5.17, 5.18          | the counts in their criteria change as in the next table; the finish stage records `extensions.devops-sdlc.components` and `mcp` (Story 8.35 provides the writer)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| 6.1                             | the scenario count test asserts 36 until Story 8.54 and then the new total; `behavior_judge.py` passes the judge-snapshot argument or a selection document (AM-67), and the Files line adds `tests/behavior_judge.py`; no id changes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| 6.2, 6.4, 6.5, 6.8              | counts as in the next table; the prompt-contract tests assert the Epic 8 skills and the three new contract files; Story 6.5 (Files add `scripts/agent_cli.py`, `tests/test_agent_cli.py`, `tests/test_agent_cli_e2e.py`) removes the selectionless whole-corpus path of `agent_cli.py` and gains one criterion: a test lists every call of `read_plugin_components` and `plugin_context` under `scripts/` and `tests/` and every `agent_cli.py` invocation in `commands/`, each passes a selection document or the judge-snapshot argument, a call with neither raises, and `check --epic 6` passes on the real tree (AM-67); the 0.2.0 total becomes 360                                                                                                                                                                                                                   |
| 7.1, 7.2, 7.3                   | counts as in the next table; `plugin.json` description and keywords name the infrastructure coverage (FR-72); the version stays 0.2.0                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| 7.5                             | the release gate counts as in the next table, runs the judges over 51 artifacts and the scenario catalog with the Epic 8 additions, and depends on 8.54                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| Validation, dependency sentence | "every dependency is a smaller story id" is amended to "except the edges from Epic 5 and 7 stories to Epic 8 stories, which follow wave order"                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |

### Counts and budget figures

| Item                     | 0.2.0 value                                            | New value                                                                                   |
| ------------------------ | ------------------------------------------------------ | ------------------------------------------------------------------------------------------- |
| Target skills (final)    | 20 (Story 5.4 text says 21)                            | 31 (AM-43); 35 folders at Story 5.4                                                         |
| Script modules (final)   | 26                                                     | 36                                                                                          |
| Test modules (final)     | 30                                                     | 77 (exact pin; re-pinned at release in Story 7.5)                                           |
| Contract files           | 2                                                      | 5 (`component-catalog.yml`, `best-practices.yml`, `mcp-servers.yml` added)                  |
| Notices file             | 0                                                      | 1 (`THIRD_PARTY_NOTICES.md`)                                                                |
| Prompt-judge artifacts   | 40 plus retiring                                       | 51 plus retiring (`expected_artifacts()`)                                                   |
| Commands, agents, guides | 8, 10, 2                                               | 8, 10, 2 (unchanged)                                                                        |
| `MAX_CONTEXT`            | 330_000 in the 0.2.0 text, 600,000 in the architecture | 890,000                                                                                     |
| Corpus ceilings          | additive 460,000; peak 592,000; final 530,000          | additive 746,000; peak 878,000; final 816,000                                               |
| Snapshot bounds          | 4,500,000 bytes and 600 files                          | 6,500,000 bytes and 810 files                                                               |
| Session ceiling          | none                                                   | 540,000 bytes at 60 percent of 300,000 tokens and 3.0 bytes per token (`budget` subcommand) |

### Release-point rules and `check --epic`

- `check --epic n` accepts 1 to 8 and ranks 1, 2, 3, 4, 8, 5, 6, 7. At n from 1 to 4 it tolerates every Epic 8 component already on disk. At n = 8 it requires Epics 1 to 4 and 8 and exits 1 when a component of Epic 5, 6 or 7 is on disk.
- The 0.1.x additive line includes Epic 8. Its checkpoints are the end of each wave of Epics 1 to 4 and the landing Story 8.53. No tag and no version change is made; `plugin.json` stays at 0.1.0 until Story 7.3.
- Epic 8 stories end with V1 to V9, where V9 is `check --epic 4`. Story 8.53 is the only story that runs `check --epic 8`, and the tail Story 8.54 runs the `--epic 7` form of V9 because it lands after Epic 5 and 6 components are on disk and in the wave after Story 7.1 (A18).
- Epic 5 starts only after Story 8.53. The ceilings of ADR-46 for the peak (878,000) and the final tree (816,000) apply from Epic 5; the additive ceiling 746,000 applies while Epic 8 skills are on disk and before Epic 5.

### Wave table edits

The 0.2.0 wave table keeps W1 to W12. The 11 Epic 8 waves become W13 to W23 as listed in the Wave Plan above.

The 0.2.0 waves W13 to W30 are renumbered after them, and Story 8.54 is placed in merged wave W39 (inside the Epic 7 line, after the Epic 6 release point of W37). Wave names inside 0.2.0 stories (for example "W14") need no edit if the merged table of this file is the single wave list; a maintainer who keeps the old numbers must add a column "merged wave".

### Build amendments recorded by the waves

These amendments were made while building and are the schema that later stories build on.

- Story 8.31 (Argo CD MCP): the contract keys `readonly_env`, `endpoint_env`, `launch_args` and `credential_placeholder_env` are added to `contract/mcp-servers.yml` (Story 8.30 schema) and the profile key `mcp.servers[].endpoint` to the profile schema.
- Story 8.31 and Story 8.30: `readonly_flag` and `readonly_env` apply to the shared instances only, not to `-local`, because the write tools exist on `-local` only. The same rule holds for the Kubernetes server of Story 8.32.
- Story 8.31: the credential rule of AC3 is unchanged: no variable of the agent's shell carries a value. Every instance, shared or `-local`, gets the placeholder `held-by-network-proxy` in `ARGOCD_API_TOKEN`, because the server refuses every call without a token.
  The network proxy holds the token of each target (a read-only project role for rehearsal and main, a local account of the throwaway k3d Argo CD for `-local`, a separate credential) and replaces the placeholder. The container reaches the proxy through the proxy settings of the container runtime or a transparent proxy; the launch passes no proxy variable.
- Story 8.31: the read role of AC2 is a project role with the get action on `applications` and `logs`; `clusters` is a global RBAC resource that a project role cannot grant, so `list_clusters` needs a separate global policy line. `get_resources` with no refs can return Secret objects past the `kind` deny; the accepted risk rests on Argo CD secret masking and RBAC.
- Story 8.31: the `-local` launch adds `host.docker.internal:host-gateway`, so the container reaches the k3d Argo CD on the host. The local endpoint is `http://host.docker.internal:PORT`, and `config` refuses a loopback host there.
- Story 8.31: endpoint URLs refuse `$`, `{`, `}` and ports outside 1-65535; a shared target needs `https`; the `local` URL names a local host only, with loopback octets of 0-255. `mcp_guard.py config` applies the same rule as the profile validator.
- Story 8.31: upstream has no rollback tool (16 tools in all), so the contract has none; the rollback is a sync of an earlier revision, and a test asserts the call is denied. `reviewed_by` sat in a contract comment until the review of wave W17 made it an entry key (Story 8.32).
- Story 8.31: the in-cluster values of the `server` argument (`https://kubernetes.default.svc`, `in-cluster`) are read as the target of the instance itself, because `spec.destination.server` of an Application body is a cluster. Any other `server` value is still checked as a target (AC of Story 8.30 holds). The `name` of a `destination` object of an Argo CD body is checked the same way.
- Story 8.6: the not-yet-fixed catalog globs (R-27) are marked by the optional key `tentative_globs` of a catalog entry (ADR-47 schema), not by a `?` in a glob, because a `?` in a glob is a wildcard. Stories 8.7 and 8.14 read that key.
- Story 8.6: the amendment changes `scripts/component_catalog.py` of Story 8.5: it accepts the key, and `validate` also takes the catalog as a positional argument; it exits 2 when that differs from `--catalog`.

- Owner review needed (Stories 8.30, 8.31, 8.6): the in-cluster `server` exemption above relaxes the Story 8.30 rule that a `server` argument naming another target is denied, and is security-relevant. Original wording of Story 8.6 AC: a `?` marked a glob not yet fixed (amended to `tentative_globs`).
  Original wording of Story 8.30 AC: the read-only flag applies on every instance (amended: shared instances only). Original wording of Story 8.31: a rollback tool (amended: none exists upstream).
- Owner review needed (Stories 8.7, 8.8, 8.32):
  (a) Story 8.32: the age rule amendment exempts MCP server pins from the 14-day rule of FR-45, so a cluster-access server release that was 6 days old was admitted; this is security-relevant.
  (b) Story 8.32: the launch amendment replaces the read-only flag with a generated config directory, because upstream removed every runtime flag.
  (c) Story 8.8: the FR-68 decision-guide gate moves from a difference against the base ref to a marker sentence; Story 5.4 writes that sentence.
  (d) Story 8.7: R5 is counted for each changed add-on, not for each add-on a component lists.
- Story 8.6 completion note, corrected: the amendment did change `scripts/component_catalog.py` and this plan file, as the two bullets above state. Story 8.31 also changed `scripts/mcp_guard.py`, `scripts/validate_profile.py` and `docs/profile-schema-v2.md`, which its Files list does not name.

Amendments from the review of wave W17 (Stories 8.7, 8.8, 8.9, 8.23, 8.24, 8.32):

- Story 8.32 (Kubernetes MCP launch): release v0.2.0 of the upstream server removed every runtime flag, so `--read-only` is rejected as unknown. The contract keys `config_flag`, `readonly_toml` and `kubeconfig_file` replace `readonly_flag` for this server.
  A shared instance mounts a generated directory read-only at `/etc/mcp`, which holds `config.toml` (`read_only = true` and the kubeconfig path) and a kubeconfig with the server URL of `mcp.servers[].endpoint` and the placeholder token. It starts with `--config /etc/mcp/config.toml`.
  `mcp_guard.py config` prints the file texts under `files`; the setup command (Story 5.9, with Story 8.34) writes them next to `.mcp.json`. `-local` keeps the isolated kubeconfig and runs without the read-only key. A profile needs an `endpoint` for each shared context of the server.
- Story 8.32 (age rule): the 14-day age rule of FR-45 covers version pins of platform add-ons and tools (`pin_versions.py`); it does not cover MCP server pins, which are admitted by the rubric of ADR-59, so release v0.2.0 (6 days old when adopted) stands.
  The apply and patch deviation of Story 8.32 is recorded here too: upstream has no apply or patch tool; `resources_create_or_update`, `resources_delete`, `resources_scale`, `pods_delete`, `pods_exec` and `pods_run` are the write tools and exist on `-local` only.
- Story 8.7 (traceability): the budget constants sum to a worst case of 204 minutes, the figure the AC calls about 202. `--phase` only adds a `phase_active` flag for the worker; the plan gives it no other meaning. `select --changes` with `platform/versions.yaml` in the list and no `--base-versions`/`--head-versions` is a usage error (exit 2).
- Story 8.7: a decision record counts for a spike only when its file name starts with the spike id (for example `E26-relay.md`), it is declared in `components.decisions` or `--decisions`, and it holds a `Status: accepted` line; a differently named record leaves the component `blocked_by_spike`.
- Story 8.7: `select` now emits `addons` and `pins` for each component, and `budget --selection` counts R5 for each distinct add-on the change touches, not for each add-on a component lists.
  The add-ons are the `pins` of the selection (the changed keys of `platform/versions.yaml`); a component picked by a path or a hint counts once, and C-17 adds none when it is selected only because the pins file changed. One add-on per pull request (FR-45) therefore costs R5 = 25, and a single bump of C-25, C-19, C-20 or C-26 stays within 150 minutes.
  `--max-minutes` must be 1 or more (usage error otherwise). The catalog gives C-32 the add-on `kafka` and C-33 the add-on `valkey`, so a change of those pins selects the owning component. `seaweedfs` has no owning component (it is the local S3 stand-in of the R6 proofs) and selects C-17 only.
- Story 8.32 (record): `reviewed_by` is an entry key of `contract/mcp-servers.yml`, validated as text next to `reviewed_on`.
  The upstream facts of v0.2.0 (tag commit 9d0816db, the quay index digest sha256:2435ffc7, `--config` as the only runtime option and the 23 default-toolset tools) are recorded in the contract but no evidence of an upstream check (command output, dates) is kept, so the maintainer confirmation stays open.
  The owner signed off the age-rule exemption and the FR-68 gate change on 2026-12-13 (see Owner review needed).
- Completion note: Story 8.32 also changed `scripts/mcp_guard.py`, `scripts/validate_profile.py` and `docs/profile-schema-v2.md`, and Story 8.7 changed `contract/component-catalog.yml` (the `kafka` and `valkey` add-ons); none of these files is on the Files list of its story.
- Story 8.7 (pins): `select` lists every changed top-level key of `platform/versions.yaml` in `pins_changed` and the keys no component owns in `unowned_pins`; add-ons match the top-level key only.
- Story 8.32 (denied kinds): the generated `config.toml` gives the denied Secret entry `group = ""`, `version = "v1"` and `kind = "Secret"`, as the upstream examples do. Story 8.24: a `gate` that is not text is reported as `<rid>: unknown gate`.
- Story 8.32 (local transport, review of wave W17 follow-up): the image of the upstream server sets `MCP_CONFIG_PATH=/etc/kubernetes-mcp-server/config.toml`, whose file holds `port = "8080"`; `cmd/root.go` uses that path when `--config` is absent and serves HTTP whenever a port is set. The `-local` launch passes no `--config`, so it would not run as a stdio server.
  The contract key `default_config_env` names the variable and `-local` passes `-e MCP_CONFIG_PATH=`, which makes the server use its built-in defaults (stdio); shared instances pass `--config` and are unaffected. A test asserts the override.
- Story 8.32 (denied manifest kinds): the floor rule on the `resource` argument reads the `kind` fields of the manifest instead of the substring `secret`, so a Deployment with `imagePullSecrets` or `secretKeyRef` is allowed on `-local` and a manifest of the kind `Secret` is denied; a value with no `kind` field keeps the substring rule.
- Story 8.32 (cluster CA): the generated shared kubeconfig carries no `certificate-authority`; `docs/profile-schema-v2.md` (row Cluster CA) records that the proxy CA or a public certificate must serve the shared target, and the setup stories 5.9 and 8.34 must say which applies.
  Story 8.9: `docs/profile-schema-v2.md` states that the entry `date` is the release date when it differs from the resolution date. Story 8.7: `select --phase` stays a validated flag that adds `phase_active`; defaulting it to `components.phase` of `--profile` waits for the story that wires `select` and `budget` (8.22 and later).
- Story 8.32 (upstream evidence, checked 2026-12-13 by the reviewer of wave W17): `git ls-remote https://github.com/containers/kubernetes-mcp-server` gives `refs/tags/v0.2.0` = 9d0816dbade31431162922a6513c78d78791b559; the quay API shows the v0.2.0 manifest list digest sha256:2435ffc744a763df4df29369b222ff4dac98a23ac10493ecf464b7ececd483e0, last modified 2026-12-07;
  the LICENSE is Apache-2.0; `cmd/root.go` has only the `--version`, `--config` and `--config-dir` flags; the core and config toolsets hold exactly the 23 classified tools (`check_events` is a prompt argument, not a tool). The maintainer can close the open confirmation with this record.
- Owner sign-off given on 2026-12-13: (a) the 14-day age rule of FR-45 applies to the version pins of the platform only, so the kubernetes-mcp-server v0.2.0 pin is admitted by the MCP rubric without waiting until 2026-12-21; (b) the FR-68 decision-guide gate checks the marker sentence that Story 5.4 writes; (c) S9.1 is the story that accepts the loss of C-25 beyond the retention windows. None lowers a threshold.
- Story 8.32 (hardening): `mcp_guard.py verify` compares the files under `target/do-sdlc/mcp/<instance>` with the texts that `config` prints, so an edited `read_only` key or kubeconfig is reported. The `KUBE_TOKEN` placeholder has no effect on shared instances, because the token comes from the kubeconfig.
- Story 8.9: `pin_versions.py` refuses a decision record whose resolved path leaves `--root` (a symlink included), and `--change-date` is required whenever the registry holds a candidate pin.
- Story 8.9: `pin_versions.py` exits 2 without writing when `--change-date` is missing and the registry holds a candidate pin (no `NOT CHECKED` line for the 14-day rule exists), and takes `--root` to check that a `relay_choice` record exists and holds `Status: accepted` (`NOT CHECKED: record relay_choice (no --root)` without it); the documented example passes both.
- Story 8.23: nothing calls `discovery.py --repo` yet. Story 5.9 (`do-sdlc-setup`) and Story 5.11 (the plan stage) run it, after the hash-verified reader, so a platform run starts from the printed `components`, `companions` and `mcp` lines.
- Story 8.8: allow entries of `version-literals.allow` may be scoped to one file as `path::text`; `v4.2.2` is scoped to `skills/gitops-promotion/SKILL.md`.
  The FR-68 decision-guide check is gated on the sentence "every verdict recorded, no silent skips" in the guide (added by Story 5.4), not on a difference from the base ref, so the test needs no git state; before that sentence exists the check is not run.

## Validation

The generator that produced this file checked the following and the results are as stated.

- Coverage: all 44 FRs (FR-41 to FR-84) and all 17 NFRs (NFR-22 to NFR-38) appear in the Traces of at least one story (0 uncovered).
- Ids: stories 8.1 to 8.54 are contiguous and no 0.2.0 story id is used, changed or removed.
- Dependencies: every `Depends on` id exists, is a 0.2.0 story or a smaller Epic 8 id, except 8.54 which depends on 6.6, 7.1 and 8.53; the Epic 8 graph is acyclic.
  The 0.2.0 sentence that every dependency is a smaller story id is false for the new edges from 0.2.0 stories to Epic 8 (for example 5.4 to 8.53); wave order is the valid build order for them (see Integration).
- File ownership: inside each of the 11 Epic 8 waves no two stories write the same file; where two stories share a file (for example `scripts/qa_gates.py` in 8.15 and 8.20, `tests/test_component_catalog.py` in 8.7 and 8.14, `tests/test_component_state.py` in 8.2, 8.52 and 8.53, `tests/test_devops_tool.py` in 2.6 and 8.34), a dependency orders them.
- Wave rule: every dependency of Story 8.54 (6.6 and 7.1) lies in an earlier wave, so the wave table holds with no exception. Factual note: the code of Story 8.54 landed in the W38 commit, after Story 7.1 in the same commit.
- Size: 54 stories, 307 acceptance criteria, an average of 5.7 per story, 88.0 engineer-days.
- Form: every story has the 0.2.0 sections (As a, I want, So that, Acceptance Criteria with Given, When and Then, Files, Traces, Verification, Depends on) and every acceptance criterion ends with the requirement ids that it proves.

### Open findings for the architect and PRD owner

- F-1 (closed by the readiness round): PRD FR-41 now names the data-state field `data_state` (AM-65); the architecture keeps `state` for the lifecycle.
- F-2 (closed by the readiness round): the 0.2.0 tree has no PreToolUse guard and refuses a plugin root with `hooks`; the plugin ships no hook file for the guard, and setup writes the entry into `.claude/settings.local.json` (ADR-60, AM-66). Since 2026-12-24 it ships the safety rules hook (ADR-60, amendment).
- F-3: the Cloudflare MCP server (X-10) may be a remote server with no container image, so the digest rule of FR-79 cannot hold; Story 8.33 records a deferral in that case.
- F-4: agent, command and guide edits and the best-practice line of `fr_nfr_gate.py` cannot be Epic 8 stories; they are acceptance-criteria additions to named 0.2.0 stories.
- F-5 (closed by the readiness round): `docs/companions.md`, `docs/testing/epic-8-measurements.md`, `docs/component-catalog.md` and `docs/org-plan-findings.md` are in the architecture layout and are written by Stories 8.29, 8.53 and 8.51; the hook location is the project settings file (ADR-60).
- F-6: details not verifiable at planning time: the tool names and flags of the three MCP servers, the real commit and tree hash of X-17 (taken in Story 8.29), `nft -c` inside a rootless namespace (R-22) and the 300,000-token window (AS-3).

### Wave W10 amendments (review round)

- Story 3.4 also edited `scripts/devops_k8s.py` (a `_forward_stop` handler so that a stop signal ends the make tree) and `docs/platform-contract.md` (a table of the `QA_RUN`, `QA_LABEL`, `QA_CLUSTER` and `QA_DOWN` variables). The `QA_*` names are an implementation decision. Later writers of both files start from these edits.
- The run id of `qa_gates.py runtime` is limited to 23 characters so that `qa-<run>-stack` stays within the 32 characters that k3d accepts.
- Story 3.7 also changed `tests/fixtures/promtool/good/recording.test.yml`: real promtool 3.1.0 rejects the old expectation 0.475 on float precision.
- Protected-config: `.github/workflows/devops-k8s-fixtures.yml` is a new workflow and needs maintainer approval under the approval label when the pull request is opened.

### Wave W11 amendments (review round)

- Story 3.6 also edited `docs/platform-contract.md` (the rule for the last line of JSON of `rollout_dryrun`, `shadow_e2e` and `stack_test`). Later writers of that file start from this edit.
- Owned by Story 8.53 (acceptance criterion on tail-preserving capture): `scripts/devops_k8s.py exec` keeps the tail of stdout, so the last JSON line that R2, RS and R3 require survives output above 200000 bytes.

### Wave W38 amendments (review round)

- Wiring files of Story 8.54: besides `tests/scenarios.json` and `tests/test_scenarios.py` it also edited `tests/scenario_replay.py` (5 new probes), `docs/testing/test-cases.md` and 24 new fixtures under `tests/fixtures/scenarios/`. Story 7.2, which owns `docs/testing/test-cases.md`, starts from these edits.
- The 7 skill groups of Story 8.54 AC1 were not named in the plan. The worker took the eight layers of the component catalog with L1 and L2 joined (hosting-cluster, edge, gitops, security, observe, data, delivery); AC1 now names them and the grouping stays a recommended default until the owner confirms it (OI-16).
- Story 7.1 changed the profile path of `skills/AI-AGENT-GUIDE.md` to `.claude/devops-sdlc.yml` and rewrote its repository-helper block around `validate_profile.py` and the `make.<key>` targets.
  Two 0.1.0 surfaces remain: the README helper block (Story 7.2) and the `PROFILE = ".claude/devops-sdlc.json"` default of `scripts/devops.py` (Story 6.3 owns that file, A6). The removal or migration of the `devops.py` path is owned by a criterion of Story 7.5 (open item OI-14, recommended option), and the README helper block now calls `validate_profile.py`; the 0.2.0 plan file and this section name the same owner.
