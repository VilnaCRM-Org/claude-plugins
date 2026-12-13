# Run Summary: infrastructure components for the `devops-sdlc` plugin (delta bundle, Epic 8)

## Task Framing

The merged 0.2.0 plan (`specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/`) makes the `devops-sdlc` plugin a safe delivery loop for the Kubernetes-native VilnaCRM platform: stage machine, guards, QA gates, release path and Pulumi. It carries almost no implementation know-how for the platform parts themselves. A coverage search found no story for the k3s install, high availability
and upgrades, Cloudflare Tunnel and Access, the edge gateway, the umbrella chart and the Argo CD application set, Valkey, the SMTP relay or etcd snapshots, and only passing mentions of Kafka, CloudNativePG, cert-manager and the observability stack.
This delta bundle closes the gap as a new Epic 8 that extends the 0.2.0 plan and does not restate it. Planning ran autonomously: the owner's surrogate answered every BMAD gate with the recommended option and recorded each decision inline as an `> Assumption:` line. The org platform plan is the source of truth for every component claim, and its conflicts are reported and never edited.

- Bundle path: `specs/autonomous/2026-12-12-devops-sdlc-infra-components/` in the `claude-plugins` repository
- Artifacts: `research.md`, `research-external-plugins.md`, `product-brief.md`, `prd.md`, `architecture.md`, `epics.md`, `implementation-readiness.md`, `run-summary.md`
- Mode: specs only; the only files outside this directory that the run changed are the five documents of the 0.2.0 bundle that the integration edits name
- Ids continue the 0.2.0 series: FR-41, NFR-22, ADR-46, AM-30, IR-55 and Epic 8 with Stories 8.1 upward. No 0.2.0 id was changed and no 0.2.0 story was removed or split

## Owner Requests

All four requests are dated 2026-12-12 and are binding.

| Order | Request                                                                                                                                                                                                     | Where it is carried                                                                       |
| ----- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| 1     | The plugin must be able to implement infrastructure: build, change, upgrade and operate every part of the new platform                                                                                      | FR-41 to FR-72, NFR-22 to NFR-34; skills, catalog, proofs                                 |
| 2     | Use all possible open plugins for the stack so that agents write good infrastructure as code, including the Kubernetes charts, test it locally and cover the whole delivery, devops and operations practice | `research-external-plugins.md`; FR-73 to FR-75, FR-84; ADR-57; Stories 8.28 to 8.29, 8.50 |
| 3     | An FR/NFR reviewer that checks each solution and pull request against Kubernetes and other infrastructure best practices                                                                                    | FR-76 to FR-78, NFR-36; ADR-58; Stories 8.24 to 8.27, 8.35                                |
| 4     | Owner decision: the Argo CD, Kubernetes and Cloudflare MCP servers are allowed under guards                                                                                                                 | FR-79 to FR-83, NFR-35, NFR-38; ADR-59, ADR-60; Stories 8.30 to 8.34                      |

## Stages Run

| Stage                  | Artifact                                                              | Result                                                                                                                                                                                                                                                 |
| ---------------------- | --------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Research               | `research.md`                                                         | 37 components C-01 to C-37 in 8 layers, coverage per component against the 0.2.0 plan, the need matrix N1 to N10, new gate needs NG-1 to NG-7, decisions DA and DR, conflicts with the org plan                                                        |
| Research addendum      | `research-external-plugins.md`                                        | candidates X-01 to X-35 judged by a rubric as ADOPT, ADAPT, REFERENCE or REJECT, and the integration model for outside content                                                                                                                         |
| Product brief          | `product-brief.md`                                                    | goals G9 to G18, metrics K13 to K31, relation to the 0.2.0 plan                                                                                                                                                                                        |
| PRD                    | `prd.md`                                                              | first version for the infrastructure request                                                                                                                                                                                                           |
| Architecture           | `architecture.md`                                                     | catalog, skill design, proof topology, gate delta, platform-repository runs, ADR-46 to ADR-56, AM-42 to AM-54                                                                                                                                          |
| PRD revision           | `prd.md`                                                              | companion plugins, best-practice reviewer and MCP decision added: FR-73 to FR-84, NFR-34 to NFR-38, AM-59 to AM-65                                                                                                                                     |
| Architecture alignment | `architecture.md`                                                     | ADR-57 to ADR-59 and AM-55 to AM-58, the contract files `best-practices.yml` and `mcp-servers.yml`, ADR-46 aligned with AM-59                                                                                                                          |
| Epics                  | `epics.md`                                                            | Epic 8, Stories 8.1 to 8.54, assumptions A17 to A24, the merged wave table and the Integration section for the 0.2.0 bundle                                                                                                                            |
| Readiness              | `implementation-readiness.md`                                         | independent audit: 29 findings IR-55 to IR-83 (3 blockers, 10 major, 16 minor), `Verdict: not ready`                                                                                                                                                   |
| Readiness re-check     | `implementation-readiness.md`                                         | 2026-12-13: all blockers and majors resolved; IR-84 (major) and IR-85 (minor) added in the second run, IR-86 to IR-88 (minor) in later runs, IR-89 to IR-100 from the pull-request review (7 major, 5 minor), all resolved; Verdict: ready             |
| Fix round              | architecture, PRD, epics                                              | 2026-12-13: ADR-60 (the guard without a plugin `hooks/` folder, target binding, fail-closed entry, credential binding), ADR-46 Statement 4, AM-66 and AM-67, corrected load figures, layout additions; the blockers IR-55 to IR-57 are addressed there |
| Integration            | 0.2.0 `epics.md`, `prd.md`, `architecture.md`, readiness, run summary | the Integration section was applied to the 0.2.0 bundle (finding IR-82)                                                                                                                                                                                |

## Decisions Taken With the Recommended Option

- Install versus generate (DA-1): the plugin authors and verifies the change as a pull request; CI, Argo CD, the org GitHub App or a human applies it. The agent never applies live. The 0.2.0 sentence "it does not install it" is replaced by AM-42 and PRD AM-30.
- One catalog file lists the components, and every component has exactly one owning skill; one skill may own several components (DA-2, ADR-47).
- Epic 8 is additive like Epic 4: eleven new skills and additive sections of six Epic 4 skills, no edit to an Epic 5 skill, command, agent or guide. It lands after Epic 4 and before Story 5.4 and the Epic 5 cutover. The `check --epic` order is 1, 2, 3, 4, 8, 5, 6, 7.
- Prompt-corpus budget (DR-1): depth of implementation know-how is preferred over squeezing, so ADR-46 raises `MAX_CONTEXT` from 600,000 to 890,000 bytes and the ceilings to 746,000, 878,000 and 816,000 bytes, with a per-session ceiling of 540,000 bytes and selection as the primary mechanism. Snapshot bounds become 6,500,000 bytes and 810 files.
- Org plan conflicts are resolved as `research.md` records them (Tunnel-only ingress, three Kafka brokers in production, Valkey per the 2026-12-12 decision) and are reported in `docs/org-plan-findings.md`, never edited in the org plan.
- Outside content (companion plugins, adapted text, MCP servers) is untrusted until reviewed and pinned by commit and tree hash, declared in the profile and checked before use. It never widens the 0.2.0 safety model. Companions are never installed in the headless loop.
- Best practices are a versioned catalog with stable rule ids, sources, severity and a gate row or a review check. The FR/NFR reviewer records a verdict for every applicable rule at the plan stage and on every pull request, blocks on blocking severity and gives a reason for NOT APPLICABLE.
- MCP servers: each is pinned, declared in the profile and wired with an explicit tool allowlist. Reads only against the main and rehearsal clusters and the Cloudflare account; writes only against the local k3d context; no apply, sync, rollback, delete or DNS, Tunnel or Access edit outside local. Credentials come from the environment's secret store, never from files or the agent, and
  every call is logged into the run evidence. The guard is a PreToolUse entry that setup writes into the git-ignored project settings; the entry sets `onFailure: block` and an explicit timeout so a hook that cannot start also blocks, credentials come by proxy only, and the plugin tree holds no `hooks/` folder (ADR-60, AM-66).
- Every open question was answered with the recommended option and recorded as an assumption (AS-1 to AS-19 in the architecture, A17 to A24 in the epics, PA-n in the PRD).

## Counts

| Item                                | Delta bundle                                                                       | Merged with 0.2.0                                     |
| ----------------------------------- | ---------------------------------------------------------------------------------- | ----------------------------------------------------- |
| Functional requirements             | 44 (FR-41 to FR-84)                                                                | 84                                                    |
| Non-functional requirements         | 17 (NFR-22 to NFR-38)                                                              | 38                                                    |
| ADRs                                | 15 (ADR-46 to ADR-60)                                                              | 59 (ADR-1 to ADR-60 without ADR-35)                   |
| Amendments                          | 38 (AM-30 to AM-67: PRD and architecture)                                          | AM-1 to AM-29 of 0.2.0 plus these                     |
| Epics, stories, acceptance criteria | 1 epic, 54 stories, 304 criteria                                                   | 8 epics, 125 stories, 664 criteria                    |
| Execution waves                     | 11 (E1 to E11)                                                                     | 41                                                    |
| Estimate                            | 88.0 engineer-days                                                                 |                                                       |
| Components and skills               | 37 components; 11 new skills; 6 extended Epic 4 skills                             | 31 target skills, 4 retiring, 35 folders at Story 5.4 |
| Scripts, test modules               | 10 new scripts; 14 new test modules                                                | 36 scripts; 44 test modules                           |
| Contract files, notices             | 3 new contract files; `THIRD_PARTY_NOTICES.md`                                     | 5 contract files; 1 notices file                      |
| Prompt-judge artifacts              | 11 new                                                                             | 51                                                    |
| Corpus and snapshot                 | `MAX_CONTEXT` 890,000; ceilings 746,000, 878,000, 816,000; session ceiling 540,000 | snapshot 6,500,000 bytes and 810 files                |
| Readiness findings                  | IR-55 to IR-100 (46)                                                               | 0.2.0 findings IR-1 to IR-54                          |
| Research candidates                 | X-01 to X-35 (35)                                                                  |                                                       |

Hard budget stays $125 per month including 20 percent VAT (FR-46, ADR-55).

## Open Owner Items

| Id    | Item                                                                                                                                                                                                 | Owner                       | Status                                     |
| ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------- | ------------------------------------------ |
| OI-1  | Fix the blockers and major findings in the owning artifacts and re-run the readiness check                                                                                                           | architect and PRD owner     | done (re-check 2026-12-13, Verdict: ready) |
| OI-2  | Apply the Integration section of `epics.md` to the 0.2.0 bundle, with the edits of IR-55 to IR-57, IR-60 and IR-65                                                                                   | maintainer                  | done                                       |
| OI-3  | Give Gate 1 architecture approval (label `gate-1-approved`); the approval covers both bundles                                                                                                        | maintainer                  | open                                       |
| OI-4  | Choose the hook location (setup writes it into `.claude/settings.local.json`, ADR-60)                                                                                                                | maintainer                  | done (ADR-60; confirm at Gate 1)           |
| OI-5  | Create read-only credentials in the environment secret store: Cloudflare account read token, Kubernetes read-only service account token for the main and rehearsal clusters, Argo CD `get`-only role | platform owner              | open                                       |
| OI-6  | Review and sign the rubric results (`reviewed_by`) for X-17 and the three MCP servers; decide the Cloudflare server deferral (finding F-3)                                                           | maintainer                  | open                                       |
| OI-7  | Accept or reject the after-spike decision records (E26 edge, E31 backup plugin, S39.4 state home, S39.5 mail relay, E28 flag relay)                                                                  | platform owner              | open                                       |
| OI-8  | Dispatch the drill workflows that produce drill evidence (node-loss, etcd-restore, pitr-restore, destroy-and-recreate, full-rebuild, state-export-restore)                                           | platform owner (human step) | open                                       |
| OI-9  | Send the org-plan findings of `docs/org-plan-findings.md` to the org plan owners                                                                                                                     | maintainer                  | open, after Story 8.51                     |
| OI-10 | Approve a larger or self-hosted runner if the three-server k3d fit fails (AS-5, R-19)                                                                                                                | platform owner              | open, after the measurement of Story 8.52  |

## Readiness Status

The re-check of 2026-12-13 ended with `Verdict: ready`; no blocker or major finding is open. Implementation waits for Gate 1 approval (OI-3).
The residual weaknesses stay as the readiness report states them: the corpus and snapshot figures of Epic 8 are bound-based estimates until Story 8.53 measures them, the tool names and flags of the three MCP servers and the real commit and tree hash of X-17 cannot be verified at planning time, and `nft -c` inside a rootless namespace is verified by the first story that needs it (R-22).

## Integration With the 0.2.0 Bundle

The edits of the Integration section of `epics.md` were applied to the 0.2.0 bundle: the new edges (Stories 5.1 to 5.5 to Story 8.53, Story 7.5 to Story 8.54), the counts, the merged Wave Plan of 41 waves, the Epic List with Epic 8, the release-point rules, the amendments of A2, A6, A14 and A16, the notes on Stories 1.14 to 1.17, 4.2, 5.4 to 5.18, 6.1 to 6.8 and 7.1 to 7.5, a
pointer section in the 0.2.0 architecture and the inventory of the 0.2.0 PRD. The 0.2.0 readiness report carries a dated note that this bundle extends the plan and has its own verdict.

## Wave Corrections

Corrections found by the wave reviews, recorded against the story that owns the defect.

- W5, Story 1.14: `tests/test_prompt_judge.py` and `tests/test_component_state.py` hard-coded the component count (31) and the corpus ceiling of the real tree, so they were not transition tolerant (1.14 AC4 and AC5).
  They now derive both from the manifest additions on disk.
- W5, Story 4.1: AC4 (retained suites pass unedited) is met only after that 1.14 correction.
- W5, Stories 2.3 and 2.9: cross-story touches outside their Files lists. `scripts/validate_profile.py` renamed `_local_registry_reason` to the public `local_registry_reason`, and `docs/profile-schema-v2.md` and `docs/platform-contract.md` gained prose.
  Stories 8.3 and 8.4 start from the renamed function.
