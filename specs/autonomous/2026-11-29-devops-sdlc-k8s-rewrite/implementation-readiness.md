---
stepsCompleted: [step-01-document-discovery, step-02-prd-analysis, step-03-epic-coverage-validation, step-04-ux-alignment, step-05-epic-quality-review, step-06-final-assessment]
inputDocuments:
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/research.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/product-brief.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/prd.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/architecture.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/epics.md
  - specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/implementation-readiness.md (format reference)
workflowType: 'implementation-readiness'
project_name: 'devops-sdlc'
date: 2026-11-29
author: Winston (BMAD architect agent) running bmad-check-implementation-readiness, autonomous run for the main agent acting as the product owner's surrogate
mode: autonomous (menus answered by the surrogate; every decision recorded inline as an Assumption)
---

# Implementation Readiness: Kubernetes-native `devops-sdlc` Claude Code Plugin (0.2.0)

> Assumption: the BMAD workflow `bmad-check-implementation-readiness` ran non-interactively. Step 1 is "Document Inventory"; steps 2 and 3 are "Traceability Matrix"; step 4 (UX) is the UX row of "Architecture Alignment" (the plugin has no UI, so the row is not applicable); step 5 is "Epic Quality Review"; step 6 is "Gaps, Findings and Risks" and "Verdict".
>
> Assumption: bmalph collects this file as the readiness report and refuses the transition when the report states a blocking verdict, so the outcome is stated only as the exact line in "Verdict".

## Summary

The bundle is ready for Phase 4. The PRD (39 FRs, 20 NFRs), the architecture (42 ADRs, 26 amendments, the profile schema, 26 script contracts, the QA gate catalog and the safety model) and the epics (7 epics, 71 stories, 30 waves) agree after the first pass and after review rounds 1 and 2. The first audit found 4 defects, review round 1 added 19 findings (8 major, 11 minor) and review round 2 added 15 findings (6 major, 9 minor) round-fix 1 added 8 findings (1 blocker, 1 major, 6 minor) and round-fix 2 added 9 findings (2 blockers, 3 major, 4 minor; IR-30 to IR-38) and round-fix 3 added 6 findings (2 blockers, 4 minor; IR-39 to IR-44), all fixed in the owning artifact; the report records 8 accepted observations and 11 risks. Every FR and NFR is covered by at least one story, and every story traces to at least one requirement. No gap remains open.

| Area | Result |
| --- | --- |
| FR coverage | 39 of 39 FRs map to stories |
| NFR coverage | 20 of 20 NFRs map to stories |
| Story form | 71 of 71 stories (346 criteria, at most 9 per story) have the three description lines, a criteria block of Given/When/Then lines with requirement ids and exactly one dependency line; no unrendered template placeholder (`%s`, `{owner}`, `{repo}`) remains in any criterion or verification line, and every `Verification` command that needs PyYAML uses the V6 form (`uv run --with pyyaml==6.0.3 --no-project python ...`) |
| Dependencies | no forward dependency; the graph is acyclic; files edited by several stories are edited in a dependency chain |
| Releasability | every epic ends on a release point, re-audited wave by wave in the table below after round-fix 3 and again for the second-review finding on release-point semantics (ADR-42): Epics 1 to 4 form one cumulative 0.1.x line of verification checkpoints (no tag, no version bump, `plugin.json` stays `0.1.0`; `check --epic n` tolerates additive components already on disk and uses the ceiling of the highest additive epic present, so it holds at the last wave of each epic, W5, W6, W11 and W12) and add scripts, tests, a contract and the ten new skills under new names and change no existing skill, command, agent, guide, document or `devops.py`; the retained files they do change are listed and each is an allowed FR-35 change class (the redaction trio, its importers and two loader tests in Story 1.4; one constant of `agent_cli.py` and three literals in its tests in Story 1.15, which also needs a new host-held `AGENT_CLI_SHA256` on a host that installs a checkpoint tree; the two plugin-snapshot constants of `prompt_judge.py` and the `fetch-depth: 0` checkout of the CI runtime job in Story 1.14; the retained suites in Stories 1.14, 1.17 and 4.2); the new routes live in `devops_k8s.py` and the v2 schema in `docs/profile-schema-v2.md`, so the 0.1.0 setup flow and its four-file reader are untouched until Epic 5 (ADR-39); the prompt corpus stays under the cap of the retained agent CLI, raised and measured per release point (ADR-38, Story 1.15); the plugin tree stays inside the snapshot bounds of the retained prompt judge, raised in W2 and measured per release point (ADR-40, Stories 1.14 and 1.15); the base ref resolves in a shallow CI checkout (ADR-41, Story 1.14, kept by Story 7.3); Epic 5 is the cutover epic (Stories 5.1 to 5.4 rewrite the skills the 0.1.0 commands load, Stories 5.5 to 5.18 swap agents and commands), scheduled after every story of Epics 1 to 4 and released once at its end; the retained suites that pin 0.1.0 totals are made transition-tolerant first (Story 1.14, with 1.17 for the path-specific assertions, ADR-37); `tests/test_release_points.py` (Story 4.2) and `component_state.py check` (Stories 1.14 and 1.15) check the release points against the base ref `devops-sdlc-v0.1.0` (created in Story 1.4 on commit `41858fd`; fail closed when it does not resolve) |
| Architecture and PRD | twenty-five differences are recorded as amendments AM-1 to AM-25 with reasons |
| Constraints | the architecture's `## Constraints` section is under 4,500 characters and starts with the commit convention, then the story verification rule that names the repository's quality gates |

## Document Inventory

| Document | Present | Role |
| --- | --- | --- |
| `research.md` | yes | inventory, reuse map, stack decisions, assumptions A1 to A9, re-scope note |
| `product-brief.md` | yes | goals G1 to G8, metrics K1 to K12 |
| `prd.md` | yes | FR-1 to FR-39, NFR-1 to NFR-20, platform contract |
| `architecture.md` | yes | implementation contract, ADR-1 to ADR-42 |
| `epics.md` | yes | 71 stories in 7 epics |
| UX document | not applicable | a Claude Code plugin has no user interface |

## Traceability Matrix

Functional requirements (the story list is read from the criteria of `epics.md`):

| FR | Requirement | Component | Covering stories | Status |
| --- | --- | --- | --- | --- |
| FR-1 | Command set and shared command contract | commands/*, test_prompt_contracts | 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 5.15, 5.18, 6.2, 6.7 | covered |
| FR-2 | Orchestrator `/do-sdlc` stage machine | do-sdlc.md, sdlc-orchestrator, qa_gates report | 3.6, 5.14, 5.18 | covered |
| FR-3 | Git conventions | commands, hooks rule, test_prompt_contracts | 5.12, 5.15, 6.2 | covered |
| FR-4 | State comment and ledger mirror | gh_comments, state_comment | 1.8, 1.10, 5.18, 6.6 | covered |
| FR-5 | Result record: `SUCCESS` or `ESCALATED` | result_record | 1.9, 5.16, 5.17, 5.18, 6.6, 7.2 | covered |
| FR-6 | BMAD delivery-scale selection | scale_select | 1.11, 5.3, 5.11, 7.2 | covered |
| FR-7 | Dispatch input and untrusted data | sdlc-orchestrator, do-sdlc-issue | 5.10, 5.18 | covered |
| FR-8 | `/do-sdlc-setup` discovery | discovery, do-sdlc-setup | 1.3, 1.13, 5.9 | covered |
| FR-9 | YAML profile `.claude/devops-sdlc.yml` and validation | miniyaml, validate_profile, migrate_profile | 1.1, 1.2, 1.3, 1.5, 1.6, 1.11, 5.9 | covered |
| FR-10 | Governance block and protected configuration | inject_governance | 1.7, 1.16, 5.9 | covered |
| FR-11 | Command allowlist and write-path guard in `devops_k8s.py` | allowlist, devops_k8s.py tool | 2.5, 2.6, 5.9, 5.17, 6.1, 6.3 | covered |
| FR-12 | Pulumi decision implemented | python-pulumi skill, devops.py retirement | 5.1, 6.3, 7.1 | covered |
| FR-13 | `/do-sdlc-issue` | do-sdlc-issue | 5.10, 7.4 | covered |
| FR-14 | Re-scope of tracking issues | rescope docs, do-sdlc-issue | 5.10, 7.4 | covered |
| FR-15 | `/do-sdlc-plan` | do-sdlc-plan, scale_select bundle-check, platform-planner | 1.5, 1.11, 5.3, 5.8, 5.11 | covered |
| FR-16 | `/do-sdlc-implement` | do-sdlc-implement, platform-implementer | 1.5, 5.8, 5.12, 6.1 | covered |
| FR-17 | `/do-sdlc-review` and lenses | do-sdlc-review, reviewer agents | 5.4, 5.7, 5.13, 6.2 | covered |
| FR-18 | BMAD FR/NFR review gate, mandatory on every PR | fr_nfr_gate | 5.5, 5.6, 5.13, 5.15, 5.16, 6.1, 7.2, 7.5 | covered |
| FR-19 | `/do-sdlc-qa` static gates | qa_gates static | 1.2, 3.1, 3.2, 3.3, 3.6, 3.7, 4.2, 5.14 | covered |
| FR-20 | `/do-sdlc-qa` runtime gates | qa_gates runtime, analysis_dryrun | 3.4, 3.5, 3.6, 3.7, 4.2, 4.5, 5.14 | covered |
| FR-21 | `/do-sdlc-finish-pr` | do-sdlc-finish-pr | 1.16, 2.3, 2.5, 3.1, 4.4, 5.6, 5.15, 5.16, 5.17, 6.1 | covered |
| FR-22 | Agent roster and model routing | agents/* | 1.14, 1.17, 5.5, 5.7, 5.8, 5.18, 6.2, 6.7, 7.1, 7.5 | covered |
| FR-23 | Agent behavior contracts | agents/* | 5.1, 5.5, 5.7, 5.8, 6.2 | covered |
| FR-24 | Platform contract definition | contract, contract_check | 2.1, 2.2, 4.1 | covered |
| FR-25 | Stack commands | contract_check lint-makefile, local-stack | 2.1, 2.4, 4.5 | covered |
| FR-26 | GitOps write path and read-only verification | allowlist, observe, gitops-environments | 1.16, 2.3, 2.5, 2.6, 2.7, 4.4, 5.2, 5.9, 5.16, 5.17, 6.1, 7.1 | covered |
| FR-27 | Feature-flag ladder and GrowthBook rules | growthbook_api, feature-flags | 1.16, 2.1, 2.8, 2.11, 4.3, 5.7, 5.11, 6.1, 6.2 | covered |
| FR-28 | Zero-downtime chart and rollout rules | contract_check lint-manifests, helm-chart-conventions | 1.2, 2.1, 2.2, 2.3, 3.2, 3.5, 4.1, 4.3, 4.4, 5.7 | covered |
| FR-29 | Database expand, migrate, contract and N/N-1 contracts | migration_lint, zero-downtime-database | 2.10, 4.4, 5.7, 5.11 | covered |
| FR-30 | Supply chain and secrets | contract_check, supply-chain | 1.16, 2.3, 3.2, 3.3, 4.5, 5.7 | covered |
| FR-31 | AWS scope guard | aws_scope, security-iam | 1.16, 2.9, 3.3, 5.1, 5.7, 6.1 | covered |
| FR-32 | Observability and standard names in skills | observability skill, promtool fixtures | 2.1, 3.3, 5.2 | covered |
| FR-33 | Skill library | skills/* | 1.14, 1.15, 1.17, 4.1, 4.2, 4.3, 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 6.2, 6.7, 7.1, 7.5 | covered |
| FR-34 | Operational skills adapted | operational skills | 2.8, 2.11, 5.2, 5.3, 6.2 | covered |
| FR-35 | Reuse of existing machinery | retained modules | 1.4, 1.5, 1.13, 1.14, 1.15, 1.17, 2.6, 4.1, 5.3, 5.4, 5.5, 5.7, 5.8, 5.9, 6.2, 6.3, 6.4, 6.5 | covered |
| FR-36 | Scenario catalog and tests re-based | scenarios.json, runtime tests | 6.1, 6.3, 7.2 | covered |
| FR-37 | Version pinning | pin_versions | 1.12 | covered |
| FR-38 | Packaging, manifest and docs | manifest, docs | 7.2, 7.3 | covered |
| FR-39 | Bootstrap mode for gate R3 | validate_profile, result_record, qa_gates | 1.9, 1.16, 3.6, 6.1 | covered |

Non-functional requirements:

| NFR | Requirement | Verified by | Covering stories | Status |
| --- | --- | --- | --- | --- |
| NFR-1 | Plugin lint | lint conformance | 3.7, 6.7, 7.3, 7.5 | covered |
| NFR-2 | Script coverage | coverage across scripts | 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13, 1.14, 1.15, 1.16, 1.17, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 3.1, 3.4, 3.5, 3.6, 5.5, 5.6, 6.3, 6.8, 7.3, 7.5 | covered |
| NFR-3 | Behavioral scenario catalog | scenario catalog | 6.1, 6.5, 7.5 | covered |
| NFR-4 | Redaction | redaction | 1.4, 1.8, 1.9, 2.7, 2.8, 6.1, 6.5 | covered |
| NFR-5 | Make-only execution, no shell | make-only, no shell | 1.5, 1.6, 1.13, 2.6, 5.4, 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 5.15, 5.18, 6.2, 6.8 | covered |
| NFR-6 | Resume determinism | resume scenarios | 1.10, 5.18, 6.6 | covered |
| NFR-7 | Long-call handling | background and poll | 1.16, 3.4, 5.17, 5.18, 6.2 | covered |
| NFR-8 | Zero agent writes to test and prod | allowlist and recorder | 2.3, 2.5, 2.6, 2.7, 2.11, 3.5, 5.17, 6.1, 7.5 | covered |
| NFR-9 | Model routing | agent frontmatter | 1.5, 5.5, 5.6, 5.7, 5.8, 5.11, 5.12, 6.1, 6.2, 7.3 | covered |
| NFR-10 | Pinned versions | pin_versions, validators | 1.5, 1.12, 6.2 | covered |
| NFR-11 | Chart parity between local, test and prod | lint-manifests parity | 1.16, 2.3, 3.2 | covered |
| NFR-12 | Automation honesty | automation inventory | 6.4, 7.2, 7.5 | covered |
| NFR-13 | Dependencies | stdlib only, allow-network | 1.1, 1.8, 1.12, 2.7, 2.8, 6.8 | covered |
| NFR-14 | Result parseability | result_record | 1.9, 5.18, 7.5 | covered |
| NFR-15 | Supply-chain strictness | lint-manifests, kyverno gate | 2.3, 3.2, 3.7 | covered |
| NFR-16 | Documentation integrity | doc integrity | 4.1, 5.4, 5.9, 6.2, 7.2 | covered |
| NFR-17 | Profile migration is lossless | migrate_profile | 1.6, 5.9, 7.1 | covered |
| NFR-18 | Gates fail closed | fail-closed gates | 1.1, 1.2, 1.3, 1.4, 1.8, 1.9, 1.10, 1.13, 1.14, 1.15, 1.16, 1.17, 2.2, 2.5, 2.6, 3.1, 3.2, 3.4, 3.5, 3.6, 5.4, 5.5, 5.6, 5.9, 5.17, 6.1 | covered |
| NFR-19 | QA resource budget | k3d runtime, CI smoke | 3.4, 3.7 | covered |
| NFR-20 | Idempotence of setup and posting | idempotence scenarios | 1.3, 1.6, 1.7, 1.8, 1.9, 1.10, 1.12, 1.13, 3.6, 5.9, 6.6 | covered |

Coverage statistics: 39 of 39 FRs covered (100%); 20 of 20 NFRs covered (100%); 71 of 71 stories trace to at least one requirement; 0 requirements named in the epics that the PRD lacks.

Product-owner requirements to stories:

| Product-owner requirement | Stories |
| --- | --- |
| Rewrite for k8s as phase 1; worker for phases 2, 3, 5 and dispatchable by the team lead | 5.18, 1.9, 1.10, 2.1 |
| AWS only for EKS, S3, CloudFront, Route53, managed databases; no ECR; GHCR with cosign (ACM disallowed by default) | 2.3, 2.9, 4.5, 5.1 |
| In-cluster stack and its rules | 2.1, 4.1, 4.3, 4.4, 4.5, 5.2 |
| k3d and Tilt on the same charts; whole stack tested locally before merge | 2.4, 3.4, 3.6, 4.5 (scope: repositories this plugin governs, A13) |
| Zero downtime, expand/migrate/contract, N/N-1, flags default off, canary and ladder | 2.2, 2.8, 2.10, 2.11, 3.5, 4.3, 4.4, 5.7 |
| Safety: git and GrowthBook API as the only write paths; read-only kubeconfig; Terraform stays; Pulumi decision | 2.3, 2.5, 2.6, 2.7, 2.8, 2.11, 4.4, 5.5, 5.9, 5.15 to 5.17, 6.3 |
| Same flow as the other plugins; mandatory FR/NFR gate | 5.5, 5.9 to 5.18 |
| QA: static gates, ephemeral k3d deploy, Rollout dry-runs, E2E | 3.1 to 3.7, 5.14 |
| Scale choice from measurable signals with the reason recorded | 1.11, 5.11 |
| SUCCESS or ESCALATED result on issue and PR | 1.9, 5.18 |
| Platform contract | 2.1 to 2.4, 4.1 |
| Model routing in agent definitions and in launched sessions | 1.5, 5.5 to 5.8, 5.11, 5.12, 5.18, 6.2 |
| Re-scope of notification-service #26 and bootstrap-infrastructure #307 | 5.10, 7.4 |
| Reuse over rewrite | 1.4, 1.15, 2.6, 6.3, 6.4, 6.5 |

## Architecture Alignment

| Check | Result |
| --- | --- |
| Profile keys named by commands exist in the profile schema | yes; Story 6.2 asserts it |
| Exit strings identical in the stage command, `do-sdlc.md` and `docs/sdlc-loop.md` | defined once in the architecture table; Story 5.18 and 6.2 assert it |
| Agent roster, models and tools | 10 agents; Sonnet for planner, implementer, QA tester, ci-fixer and comment resolver; Opus for the four reviewers and the orchestrator; Story 6.2 asserts it |
| Script modules each owned by one story with its tests | 26 modules; listed in `epics.md` Validation |
| Safety model enforced by code | `allowlist.py` (2.5) and `devops_k8s.py tool` (2.6), recorded by the scenario recorder (6.1) |
| QA gate catalog implemented | G1 to G8 in 3.1, R1 to R4 in 3.4, dry-run in 3.5, verdict in 3.6 |
| Constraints section | at most 4,500 characters (about 3,600 after the trust rule); commit convention first, then the story verification rule |
| Trust contract | every helper runs as `"$TRUSTED_PYTHON" -I` after the one hash-verified reader of `AI-AGENT-GUIDE.md`, now over every module and contract file (ADR-36); a grep over `epics.md` and `architecture.md` finds no bare `python3` invocation; until Story 5.4 the four-file 0.1.0 reader stays in force and no file it verifies imports a new module (ADR-39); Story 5.4 owns the reader block and `test_source_reader.py`, Stories 5.9 to 5.18 assert the link and Stories 5.9 and 5.10 depend on Story 5.4, so no command links to a reader that does not yet verify the modules it runs; setup runs the reader and skips only `validate_profile.py` |
| Prompt corpus under the retained agent CLI cap | `MAX_CONTEXT` raised to 600,000 with a request allowance of 8,000 bytes and a corpus ceiling per release point (epics 1 to 4: 326,104 until the first Epic 4 skill exists and 460,000 from then on, ADR-42; epics 5 and 6: 592,000; epic 7: 540,000), enforced by `component_state.py check` and the retained e2e test (ADR-38, Story 1.15, Story 7.5) |
| 0.1.0 surface until the cutover | `devops.py`, `docs/profile-schema.md`, `commands/do-sdlc-setup.md` and every skill, agent and command byte-identical to the base ref until Epic 5 and Story 6.3; new routes in `devops_k8s.py`, v2 schema in `docs/profile-schema-v2.md` (ADR-39; `git diff --quiet` in Stories 1.5, 1.13 and 2.6) |
| Plugin-snapshot bounds of the retained prompt judge | `MAX_SNAPSHOT_BYTES` 4,500,000 and `MAX_FILES` 600 (the planned 3,426,620 bytes in 448 files plus 30 percent), set by Story 1.14 in W2 before any fixture-heavy story, measured with the symlink rule per release point by `component_state.py check` (Story 1.15) and Story 7.5; boundary and symlink fixtures are generated at test time (ADR-40, A16) |
| Base ref in CI | the runtime job checks out with `fetch-depth: 0` (Story 1.14, kept by Story 7.3); a workflow-text test and a shallow-clone fixture test assert it and the fail-closed message (ADR-41, A10) |
| Retained suites between the cutover stories | measured against the 0.1.0 set at the base ref and the component manifest (ADR-37, Story 1.14); Stories 6.2 and 6.5 rebase them on the final set |
| UX | not applicable |

## Epic Quality Review

| Epic | User value | Independence | Finding |
| --- | --- | --- | --- |
| 1 Contract foundations | the records and profile every later epic uses, the transition-tolerant retained suites and the corpus budget | none upstream | foundational by nature; each story yields a tested CLI; Stories 1.14, 1.15 and 1.17 keep V1 green for Epics 4 and 5 |
| 2 Contract and guards | the contract and the write-path guard | needs 1 | additive; the guarded routes sit in the new `devops_k8s.py` |
| 3 QA gates | runnable QA gates | needs 1 and 2 | additive |
| 4 New skills | the ten new skills of the knowledge layer | needs 1 to 3 | additive, new skill names only; releasable (IR-20) |
| 5 Skill and flow cutover | the adapted skills, the ten agents and the eight commands, end to end | needs 1 to 4 | one release unit, Stories 5.1 to 5.18 (accepted, O3) |
| 6 Verification | proof and conformance | needs 5 | removes code only the old flow used |
| 7 Release | 0.2.0 | needs 6 | the only epic that writes outside the repository (Story 7.4) |

Story-level checks run by script over `epics.md`: every story has `As a`, `I want`, `So that`, a criteria block with at least two Given/When/Then lines carrying FR or NFR ids, one dependency line, a files line and a verification line naming V1 to V8; every dependency id is smaller than the story id (checked again after round-fix 2: the appended Stories 1.15 to 1.17 and 2.11 and the renumbered Epic 5 keep it true); no criterion or verification line contains an unrendered placeholder (`%s`, `{owner}`, `{repo}`) and no Python verification command imports a module outside the standard library without `uv run --with`.

## Gaps, Findings and Risks

### Findings of this audit (fixed in the owning artifact)

| Id | Severity | Artifact | Description | Resolution | Status |
| --- | --- | --- | --- | --- | --- |
| IR-1 | major | architecture | the PRD names `pytest`, extensionless and `.sh` scripts and a YAML profile while NFR-13 forbids non-stdlib code and the repository gates measure only `.py` files run by `unittest discover` | AM-1, AM-2, AM-4 and ADR-2 to ADR-4 record `.py` modules, `unittest` and `miniyaml.py` | resolved |
| IR-2 | major | architecture and epics | the redaction modules sit in `tests/`, so a runtime script could not import them | AM-6, ADR-28 and Story 1.4 move them to `scripts/` | resolved |
| IR-3 | minor | epics | stories 1.2 and 1.3, 2.2 and 2.4, 3.3 and 3.4 edited the same file while depending only on a common earlier story, so a parallel wave would conflict | dependencies added so shared files are edited in a chain; assumption A6 lists the chains | resolved |
| IR-4 | minor | architecture | FR-11 permits read verbs and FR-26 permits Prometheus, Loki and Tempo queries, but no allowed route existed once `curl` and `port-forward` are excluded, and FR-20 asks for a dry-run that needs make-only execution | AM-7 (`observe.py`, `growthbook_api.py`, ADR-27) and AM-8 (reference engine plus last-line JSON check) | resolved |
| IR-5 | major | architecture and epics | local rules contradicted remote rules: `lint-manifests` forbade non-GHCR images, tags and Secret data everywhere while the local stack uses k3d-registry tags and development Secrets, so G8 could never pass locally | ADR-30, AM-11, `--env` flag, `images.local_registry_pattern`, criteria in Stories 2.3 and 3.2; chart parity compares chart reference and chart digest only | resolved |
| IR-6 | major | architecture and prd | bootstrap deadlock: R3 is required by the tighten-only profile but needs phase 2, which this plugin must build | FR-39, ADR-31, D13, `bootstrap` profile entry (protected, expiring, R3 only), criteria in Stories 1.16, 1.9, 3.6, 6.1 | resolved |
| IR-7 | major | epics | Stories 5.1 to 5.4 (then numbered 4.6 to 4.9) rewrite skills that 0.1.0 commands load, so Epic 4 was not releasable | round 1 grouped them with Epic 5 as a cutover unit; round 2 moved them into Epic 5 itself (IR-20) | resolved |
| IR-8 | major | prd | the environments PR, the only write path to test and prod, was not gated and not ordered after the service PR | FR-18, FR-19, FR-21, ADR-32, AM-12, criteria in Story 5.15, post-merge verification with counter P | resolved |
| IR-9 | major | architecture and prd | model routing was not encoded where the FR/NFR gate and the judge run | `--model` from `models.review` and `models.judge`, refusal of non-Opus values, NFR-9 extended, criterion in Story 5.5 | resolved |
| IR-10 | major | prd and architecture | ladder guardrails were skill text only | `set-rollout` guardrails (FR-27, ADR-33), criteria in Story 2.11; superseded in round 2 by guardrails the client computes itself (IR-17) | resolved |
| IR-11 | major | prd and architecture | the result record was fixed to one worker | worker-neutral core plus `extensions.<worker>`, shared schema file (FR-5, ADR-29, AM-10), criteria in Story 1.9 | resolved |
| IR-12 | major | architecture | `aws_acm_` and unrestricted `aws_lb` exceeded the product owner's AWS list | NLB only; ACM limited to CloudFront certificates as the visible Assumption A12 (disallowed by default in round 2, IR-19); aws_scope checks changed resources only; criteria in Story 2.9 | resolved |
| IR-13 | major | epics | 26 criteria held the unrendered placeholder `tests/test_%s.py` | replaced by the concrete module of each story; the placeholder check is part of the mechanical checks above | resolved |
| IR-14 | minor | epics, architecture, prd, research | dependency and contract slips (1.5 on 1.2, 1.6 make keys, 1.4 files and gates), R3 cluster ownership and the NFR-19 budget, D4 outcome, agent description rule, FR-2 reference, line count, ADR-12 assumption, unrunnable verification commands, aws_scope scope, post-merge verification | each fixed in its artifact (see `run-summary.md`, Review rounds) | resolved |
| IR-15 | major | architecture and prd | two writers on the environments repository (CI bump and promote PRs versus the agent's PR with a digest), the mandatory gate did not fit CI-opened PRs, and a healthy run could end ESCALATED while waiting for a merge | one owner per PR kind (CI: digest-bump and promote; agent: values and Application PRs, never a digest), `Service-PR:` trailer, `fr_nfr_gate.py --env-pr`, `contract_check.py lint-env-diff`, counter W defined (6 polls at 600 seconds), hand-off ends `SUCCESS` with a degrade note (FR-18, FR-21, ADR-14, ADR-32, ADR-34, AM-14, D15 to D16, Stories 2.3, 5.5, 5.15, 6.1) | resolved |
| IR-16 | major | architecture | the write-path guard failed open (a deny list of verbs, no `gh` or `git` rules, make on the operator's kube context, no check that credentials are read-only) | explicit read set for non-local contexts, `gh` and `git` subcommand rules, isolated k3d-only kubeconfig for make, `devops_k8s.py preflight` (FR-11, FR-26, ADR-8, AM-15, D17, Stories 2.5, 2.6, 5.9) | resolved |
| IR-17 | major | prd | ladder guardrails accepted a hand-writable evidence file | `growthbook_api.py set-rollout` queries the recording rules itself through the `observe.py` library, reads soak from the server-side rule time, accepts no guardrail value or evidence file, stores an immutable record (FR-27, ADR-33, AM-17, Story 2.11, dependency on 2.7) | resolved |
| IR-18 | major | architecture | model routing did not reach the bmalph and Ralph sessions or planning sessions | profile keys `models.plan` and `models.implement` (Sonnet pattern), NFR-9 and FR-15 and FR-16 extended, AM-16, criteria in Stories 1.5, 5.11, 5.12 | resolved |
| IR-19 | major | prd | ACM, a sixth AWS service, was allowed by default | ACM disallowed by default, open product-owner decision A12 with three options and an interim default, protected `aws_scope.extra_allow` entry, ADR-35, R15, Story 2.9 fixtures, re-scope text without ACM (FR-31) | resolved |
| IR-20 | major | epics | Epic 4 did not leave the plugin releasable because Stories 4.6 to 4.9 rewrote skills the 0.1.0 commands load | the four stories are now Stories 5.1 to 5.4 of Epic 5 (the following stories were renumbered; their current ids are 5.5 to 5.18), Epic 4 is purely additive, depends-on lines, wave plan, coverage map and release-point checkpoints updated (ADR-25) | resolved |
| IR-21 | minor | prd, architecture, epics, run-summary | NFR-15, NFR-13 and the inventory not aligned with AM-1 and AM-11; release base ref tag missing (Story 1.4 now creates it); stale counts in the run summary; `redact()` described as unchanged (it is an alias of `redact_text`); infrastructure staging rule; `50-ab` experiment rule; restarts recording rule; scope of the full-stack gate (A13); Story 6.3 files line | each fixed in its artifact (see `run-summary.md`, Review rounds, round 2) | resolved |
| IR-22 | blocker | epics | Epics 4 and 5 could not pass their own story verification rule: retained suites pin 8 commands, 7 agents, 14 skills, the 0.1.0 contract strings in every component, guides that list exactly the skill folders, 31 artifacts in `prompt_judge.py` and `test_prompt_judge.py` and 36 scenarios in `test_scenarios.py`, and Stories 6.1, 6.2 and 6.5 only rebase them after the new skills (4.1) and agents (5.5 to 5.8) exist; A2 and the Releasability row were wrong and the A6 chains omitted these files | new Story 1.14 (ADR-37, AM-19): the suites measure the 0.1.0 set at the base ref and a declared manifest, contract strings only on unchanged components, guides exact once rewritten (5.4), `RELEASE_EPIC` for release points; `test_prompt_contracts.py`, `prompt_judge.py`, `test_prompt_judge.py`, `test_scenarios.py`, both guides and `test_source_reader.py` added to A6, Files lines and the Wave Plan; A2, the release-point rows and the audit below re-run | resolved |
| IR-23 | major | architecture and epics | the 0.1.0 trust contract (`"$TRUSTED_PYTHON" -I`, host-approved interpreter, no `PATH` fallback, hash-verified reader) was dropped without a decision and `test_source_reader.py` would raise once Story 5.4 rewrote the guide | decision of the orchestrator recorded as ADR-36 and AM-18 with alternatives: the contract is kept, the reader is extended to every module and contract file, every bare `python3` invocation is replaced, Story 5.4 keeps one reader block and rebases `test_source_reader.py`, commands assert the link, FR-35 retained list updated | resolved |
| IR-24 | minor | epics | no component wrote the QA fix story | `qa_gates.py report --append <epics.md>` (Story 3.6, AM-20), used by Story 5.14; the commands keep no `Write` or `Edit` | resolved |
| IR-25 | minor | epics | Story 4.2 asserted skill statements in `test_prompt_contracts.py` without owning it | file added to its Files line, the chain 1.14, 4.2, 6.2, 6.7 added to A6, dependency on 1.14 added | resolved |
| IR-26 | minor | prd, architecture, epics | histogram `http_server_request_duration_seconds` but recording rule `service:http_request_duration_seconds:p95_5m` | renamed `service:http_server_request_duration_seconds:p95_5m` in the PRD, the architecture and Stories 2.1, 2.8 and 3.3 | resolved |
| IR-27 | minor | prd | FR-27 called the business-metric guardrails code-enforced while `set-rollout` checked four built-in guardrails | profile `rollout.business_guardrails` (PromQL, comparator, threshold) evaluated by `set-rollout`, with fixtures (FR-27, ADR-33, AM-21, Stories 1.16 and 2.11) | resolved |
| IR-28 | minor | architecture and research | the test size said 9,972 lines in `tests/*.py` | corrected to 9,484 lines in `tests/*.py` (10,853 across `tests/`), verified against the repository | resolved |
| IR-29 | minor | epics | Story 5.15 had 12 acceptance criteria | split into Stories 5.15 (CI and comment loops, counters A, B, C, R), 5.16 (environments PR, status checks, hand-off) and 5.17 (preflight and post-merge verification, counters W, P) chained by dependencies; the orchestrator is Story 5.18 | resolved |
| IR-30 | blocker | epics | the retained agent CLI caps the whole prompt corpus: `scripts/agent_cli.py` sets `MAX_CONTEXT = 330_000`, `read_plugin_components` raises `Plugin context exceeds the evaluation limit` above it, the 0.1.0 corpus measures 326,104 bytes over 31 components and the largest scenario prompt composes to 329,997 bytes; Story 4.1 would break V1 and the final set (41 components, 47 until Story 7.1) cannot fit; `fr_nfr_gate.py` and `behavior_judge.py` pass the plugin root to `plugin_context` | ADR-38, AM-22, A14 and new Story 1.15: the cap becomes 600,000 (corpus peak 583,630 plus an 8,000-byte request allowance, derivation in the story), the three literals that pin 330,000 in `test_agent_cli.py` and `test_agent_cli_e2e.py` read the constant, `component_state.py check` measures the corpus against a ceiling per release point (326,104, 460,000, 592,000, 540,000) and Story 7.5 re-checks it; FR-35 allowed change class, the architecture rows of `agent_cli.py` and the reuse table, and the Releasability row updated. Reproduced on a scratch copy of the 0.1.0 tree: two 12,000-byte skills make two retained e2e tests fail under the old cap; with the new constant and the three literals changed all 303 tests pass | resolved |
| IR-31 | blocker | epics | Story 1.4 moves `redaction*.py` to `scripts/` and breaks two retained tests it did not own: the importlib loader tests of `test_scenarios.py` (lines 45-46) and `test_prompt_judge.py` (lines 168-169) assert that `redaction` sits beside the judge module; A6 and the Files line of Story 1.4 disagreed on `prompt_judge.py` | Story 1.4 now lists `prompt_judge.py`, `test_prompt_judge.py` and `test_scenarios.py`, has a criterion that both assertions expect `PLUGIN/scripts/redaction.py` and that the subprocess test of `test_redaction.py` runs from `scripts/`, the edit is an FR-35 change class, and A6 chains `test_scenarios.py` (1.4, 6.1, 6.6) and `prompt_judge.py` (1.4, 1.14, 6.5). Reproduced on a scratch copy: the move alone fails three retained tests; with these edits all 303 pass | resolved |
| IR-32 | major | epics | Story 1.14 did not cover every hard-coded check of `test_prompt_contracts.py`: the needle assertions on `commands/do-sdlc-qa.md`, `agents/qa-infrastructure-tester.md` and `skills/terraform-terraspace/SKILL.md`, the ban of `ESCALATED` in `agents/*.md` (the new vocabulary contains it) and the by-path reads of `commands/do-sdlc.md` and the `terraform-terraspace` skill | new Story 1.17 (`component_state.base_or_current`: working tree while `unchanged`, base-ref blob otherwise; the `ESCALATED` ban only on unchanged agents; fixtures for a rewritten skill and a new agent containing `ESCALATED`; a grep criterion), ADR-37 extended, chain 1.14, 1.17, 4.2, 6.2, 6.7 in A6, dependencies of 4.2 and 5.1 | resolved |
| IR-33 | major | epics | Story 1.13 changed the `devops.py discover` output that `test_runtime*.py`, `test_entrypoints.py` and the unchanged 0.1.0 setup command pin, and Story 1.5 rewrote `docs/profile-schema.md`, which the 0.1.0 setup command links; the "additive" claims of A2, ADR-25 and the Releasability row did not hold | ADR-39, AM-23 and A15: profile generation is `devops_k8s.py generate-profile` (the 0.1.0 `discover` route, JSON shape and `DISCOVERED` status are untouched), the v2 schema is written to `docs/profile-schema-v2.md` and Story 5.9 moves it over the old document with the rewritten setup command; A2 now lists every retained file that Epics 1 to 4 change | resolved |
| IR-34 | major | architecture | ADR-36 rejected the four-file reader yet Epics 1 to 4 ship as 0.1.x with it, and Stories 1.13 and 2.6 would have made the verified `devops.py` import unverified sibling modules at every release point | rule stated in ADR-36 and ADR-39 and in Stories 1.13 and 2.6: `devops.py` is edited only by Story 6.3 and imports no new module; the guarded `tool`, `exec` and `preflight` routes live in the new entry script `devops_k8s.py` (26 script modules), which no 0.1.0 command calls and which imports the verified `devops.py` machinery; `git diff --quiet` against the base ref in the verification of Stories 1.5, 1.13 and 2.6 | resolved |
| IR-35 | minor | epics | A6 omitted `docs/sdlc-loop.md` (5.18 and 7.2), named `README.md` as written by 1.5 without it being on that Files line, and Story 6.4 changed `scripts/automation_coverage.py` without listing it | A6 rewritten from the Files lines (`README.md` 7.2, `repo/README.md` 7.3, `docs/profile-schema-v2.md` 1.5 and 5.9, `docs/profile-schema.md` 5.9 and 7.2, `docs/sdlc-loop.md` 5.18 and 7.2), the script added to the Files line of Story 6.4 (data and row-family lists only; FR-35 class) | resolved |
| IR-36 | minor | epics | Stories 1.5 (11 criteria), 2.8 (10) and 5.5 (10) exceeded the size that led to the split of the finish-pr story | Story 1.5 split into 1.5 (core schema and model routing) and 1.16 (rollout, bootstrap, AWS scope, wait and guardrail rules); Story 2.8 into 2.8 (flag creation, blockers, `qa-cohort`, kill switch) and 2.11 (computed guardrails); Story 5.5 into 5.5 (service-PR gate) and 5.6 (environments-PR mode, Epic 5 renumbered to 5.18); the largest story now has 8 criteria | resolved |
| IR-37 | minor | run-summary | line 162 still said 9,972 counted | corrected to 9,484 in `tests/*.py` and 10,853 across `tests/`, and marked as superseded by the round-fix entries | resolved |
| IR-38 | minor | implementation-readiness | the verdict and the releasability audit were not re-run after the blockers above | the audit below was re-run wave by wave against the real 0.1.0 tree, with three of its claims reproduced on a scratch copy of that tree, and the verdict restated | resolved |
| IR-39 | blocker | epics | the retained prompt judge limits the whole plugin tree, not only the prompt corpus: `tests/prompt_judge.py` `plugin_snapshot()` raises `Plugin inputs exceed assessment bounds.` above `MAX_FILES = 500` or `MAX_SNAPSHOT_BYTES = 2_000_000` and `Plugin inputs must not contain symlinks.` on a symlink, the retained `test_default_inventory_is_exactly_31_in_repository` and the live judge of Story 7.5 snapshot the real plugin, the 0.1.0 tree measures 950,094 bytes in 72 files (re-measured on the repository), and the bundle adds 23 scripts, about 33 test modules, 24 fixture trees, ten skills, six agents and documents; no story or document mentioned the bounds, so V1 would fail partway through Epics 1 to 3 and the mandatory judge could not run at release | accepted decision Option A recorded as ADR-40, AM-24 and A16: Story 1.14 (W2, before any fixture-heavy story) raises exactly `MAX_SNAPSHOT_BYTES` to 4,500,000 and `MAX_FILES` to 600 (planned final tree 3,426,620 bytes in 448 files plus 30 percent headroom, derivation in A16 and ADR-40), an allowed FR-35 change class; Story 1.15 adds a per-release-point bytes, files and no-symlink check (`SNAPSHOT:` line) to `component_state.py check`; Story 7.5 re-checks it; the ceiling trees, prompt-contract trees, git fixtures and symlink cases are generated in temporary directories at test time and never committed (Stories 1.14, 1.15, 1.17, A6); FR-35 exception list, the architecture reuse rows, A2 and A14 updated; recorded fallback: skip `tests/fixtures` in `plugin_snapshot` under a new ADR | resolved |
| IR-40 | blocker | epics | the base-ref design failed closed in the repository's real CI: `component_state.py` reads the 0.1.0 set with `git ls-tree` at `RELEASE_BASE`, the tag exists only locally (A10) and `devops-quality.yml` uses `actions/checkout` without `fetch-depth`, a depth-1 clone of the merge commit where neither the tag nor `41858fd` resolves, so the retained suites would fail in the DevOps runtime job on every pull request and `CI green on head` (FR-18) could not be met; a local full clone hides it | accepted decision recorded as ADR-41, AM-25 and in A10: Story 1.14 adds `repo/.github/workflows/devops-quality.yml` to its Files line and sets `fetch-depth: 0` on the `runtime` job checkout, with a workflow-text test and a shallow-clone fixture test of the named fail-closed message; Story 7.3 keeps the setting in its criterion; A6 chains the workflow file (1.14, 7.3) | resolved |
| IR-41 | minor | epics, architecture | Stories 5.9 and 5.10 required the command to run every helper after the reader returned `VERIFIED` without depending on Story 5.4, which extends the reader to the new modules (Story 5.10 ran in the wave of Story 5.4), and `architecture.md` said every command except setup runs the reader while Story 5.9 had setup run it | `Depends on` lines of Stories 5.9 and 5.10 now include 5.4, the Wave Plan was recomputed by script (5.9 W15, 5.10 W16, the later stories shift by one, 30 waves), and `architecture.md` now says every command including setup runs the reader and only setup skips `validate_profile.py`, matching Story 5.9 | resolved |
| IR-42 | minor | architecture, prd, epics | ADR-39 and A15 said every file that the 0.1.0 commands run is byte-identical although Story 1.15 changes `scripts/agent_cli.py`, which the 0.1.0 setup command runs and the 0.1.0 reader hash-verifies; FR-35 omitted the transition edits of `test_prompt_contracts.py`; the ADR-38 sum read 584,104 instead of 583,630 (326,104 + 125,000 + 51,000 + 81,526) and the retired components 55,713 instead of 55,983 as the loader counts them | ADR-39, A15, FR-35, the reuse rows and the Releasability row now name the `agent_cli.py` constant and the new host-held `AGENT_CLI_SHA256` for every 0.1.x release point (also for the 0.1.x release notes), FR-35 lists the `test_prompt_contracts.py` transitions of Stories 1.14, 1.17 and 4.2, and the figures are corrected in ADR-38, A14 and Story 1.15 (the rounded ceilings do not change) | resolved |
| IR-43 | minor | epics | A6 omitted `docs/testing/test-plan.md` (7.2, 7.5) and `tests/test_miniyaml.py` (1.1 to 1.3), listed `tests/fixtures/charts/` and `scripts/qa_gates.py` under stories whose Files lines lack them (2.1, 2.4, 3.2, 3.3), Story 6.4 and Story 7.1 (all of `docs/`) were ordered only by wave, and Story 2.6 lacked a closing backtick in its Verification line | A6 rewritten from the Files lines (charts 2.2, 2.3, 3.2; `contract_check.py` 2.1 to 2.4; `qa_gates.py` 3.1, 3.4, 3.6 and its test 3.1 to 3.4, 3.6), `docs/testing/test-plan.md` and `test_miniyaml.py` added, Story 7.1 depends on 6.4, the backtick restored | resolved |
| IR-44 | minor | implementation-readiness | the verdict and the audit did not cover the snapshot bounds and the shallow CI checkout | the audit below was re-run wave by wave with a `SNAPSHOT` and a base-ref column of evidence, the figures that the audit relies on (72 files, 950,094 bytes, 326,104-byte corpus) were re-measured on the repository, and the verdict was restated after the two blockers were fixed | resolved |
| IR-45 | major | epics, architecture | the end of Epics 1 to 3 could not pass `check --epic n` as A2 and Story 1.14 defined it: the Wave Plan runs Epic 4 skills in W5 to W7, before Epics 2 and 3 end (W6, W11), so the check exited 1 for later-epic components and, with Story 1.15's ceiling of 326,104 for epics 1 to 3, for the corpus; the audit never ran the check after W3, so the releasability claim held only in story-id order | ADR-42 and AM-26: Epics 1 to 4 are one cumulative 0.1.x line, `check --epic n` (n at most 4) tolerates additive components on disk and exits 1 only for components of epic 5 or later, the corpus ceiling is 326,104 until the first Epic 4 skill exists and 460,000 from then on; A2, the Wave Plan note, Stories 1.14 and 1.15 (criteria and fixtures) updated; the audit has a `check --epic <n>` column at W5, W6, W11, W12, W24, W26 and W30 | resolved |
| IR-46 | minor | epics | the shallow-clone criterion of Story 1.14 cloned a local path with `--depth 1`, which git ignores for local clones (full clone, base ref resolves), so the test would not reproduce the CI failure | the criterion uses `git clone --depth 1 file://<tmp>` (or `--no-local`) and asserts `git rev-parse --is-shallow-repository` prints `true` before `component_state.py` runs | resolved |
| IR-47 | minor | epics, architecture, prd | A15 and ADR-39 recorded the `AGENT_CLI_SHA256` change for 0.1.x release points but not the `plugin.json` version bump and `MANIFEST_SHA256` that a shipped 0.1.x would need, and no story in Epics 1 to 4 owns `plugin.json` | 0.1.x release points are verification checkpoints with no tag and no version bump (A2, A15, ADR-39, ADR-42): `plugin.json` stays `0.1.0`, so `MANIFEST_SHA256` stays valid and the `ci.yml` tag gate never fires; a tag with a bump is a maintainer step outside Ralph's stories and Story 7.3 owns the version change; `AGENT_CLI_SHA256` is recorded only by a host that installs a checkpoint tree | resolved |

### Accepted observations

| Id | Observation | Reason accepted |
| --- | --- | --- |
| O1 | Third-party platform versions marked `?` in the research (Tempo, OTel Collector, Sealed Secrets, Strimzi) are unverified | `pin_versions.py` (Story 1.12) resolves them at implementation time and keeps unresolved ones marked `unverified`; no story depends on a specific number |
| O2 | The GrowthBook acceptance of the flag-key characters is verified only against a fake in tests | the PRD assumes it; the first live use through `growthbook_api.py` confirms it, and the contract regex can change with a `contract_version` bump |
| O3 | Stories inside Epic 5 are not releasable alone | the epic is the cutover (skill rewrites, agents and commands); only its end is a release point (assumption A2) |
| O4 | The real-tool checks (helm, kubeconform, kyverno, trivy, promtool, conftest) and the k3d smoke run only in the fixtures workflow (Story 3.7), not in `unittest` | unit tests must stay hermetic; the workflow is a required check of the plugin repository |
| O5 | The live behavior of the Opus reviewers is observed after release, not in unit tests | tests use a fake review session; K7 is measured on real pull requests |
| O6 | Story 7.4 depends on the readability of bootstrap-infrastructure #307 | FR-14 defines the fallback: no comment, a degrade note, no guessed checklist |
| O7 | The CloudFront certificate source is an open product-owner decision (A12, ADR-35) | it blocks nothing: the default CloudFront domain is the interim default, the IAM store is inside the allowlist and ACM needs a recorded approval |
| O8 | A rewritten 0.1.0 component is exempt from the 0.1.0 contract strings between its rewriting story and Story 6.2 | the new contracts are asserted by the story's own criteria and the lint, and Story 6.2 asserts them for the whole set; keeping the old strings would forbid the rewrite |

### Risks

| Id | Risk | Mitigation |
| --- | --- | --- |
| R1 | `miniyaml.py` rejects a construct in real helm output | rejected constructs end `not run (unsupported input)`; the fixtures workflow renders real charts |
| R2 | 100% branch coverage on 26 modules slows stories | pure cores and injected runners; the criterion is in every script story |
| R3 | Relocating the redaction modules breaks imports | Story 1.4 moves tests and modules in one commit |
| R4 | GrowthBook OSS guardrails are home-built | a four-operation client and the `feature-flags` skill limit the surface |
| R5 | Rollouts Gateway API plugin is alpha | pinned versions; basic canary fallback |
| R6 | The library chart has a large blast radius | S6 forces Enterprise scale; manifest lint over every consumer |
| R7 | Tracker content of #307 is unknown | no guessed checklist; confirm at implementation |
| R8 | The gate on CI-opened environments PRs needs a model credential in the environments repository workflow | a scoped repository secret; without it the status is `failure`, never skipped (architecture R16) |
| R9 | The sibling plugins may not adopt `make stack-test` as a required gate | scope note and dependency A13; the re-scope comments state it |
| R10 | The corpus ceilings of ADR-38 are derived estimates (ten skills of at most 12,500 bytes, six agents of at most 8,500 bytes, 25 percent growth, 8,000 bytes of request allowance), not measurements of components that do not exist yet | `component_state.py check` and the retained e2e test fail closed at the first story that crosses a ceiling and name ADR-38; the recorded fallback is per-session component selection in `plugin_context` under a new ADR and story |
| R11 | The snapshot budget of ADR-40 (4,500,000 bytes, 600 files) is a derived estimate of a tree that does not exist yet (23 scripts at about 33,000 bytes, 33 test modules at about 30,000, 24 fixture trees at about 12,500 bytes) | `component_state.py check` prints `SNAPSHOT` and fails closed at the first release point that crosses a bound, naming ADR-40; the recorded fallback is to skip `tests/fixtures` in `plugin_snapshot` under a new ADR and story |

## Releasability Audit

Re-run after round-fix 3, wave by wave, against the real 0.1.0 tree (`plugins/devops-sdlc` at `41858fd`: 8 commands, 7 agents, 14 skills, 2 guides, 14 test modules, a corpus of 326,104 bytes over 31 components, a plugin tree of 950,094 bytes in 72 files re-measured for this round). The retained suites that pin totals or text are `test_prompt_contracts.py` (counts, contract strings, guide inventories, path-specific assertions), `prompt_judge.py` with `test_prompt_judge.py` (31 artifacts), `test_scenarios.py` (36 scenarios), `test_source_reader.py` (one reader block in `AI-AGENT-GUIDE.md`), `test_agent_cli*.py` (the 330,000-byte cap) and `test_runtime*.py` with `test_entrypoints.py` (the `devops.py discover` output). Checks that were reproduced on a scratch copy of the 0.1.0 tree (303 tests pass at the base): the redaction move alone fails three retained tests and passes with the edits of Story 1.4; two 12,000-byte skill files fail two retained e2e tests under the old cap; the new constant with the three literals changed passes all 303. The later waves are reasoned from the stories and checked by `component_state.py check` and `test_release_points.py` when implemented. The audit adds three columns of evidence (the third is the exact `check --epic <n>` command at the last wave of each epic, ADR-42): the plugin snapshot against the bounds of `prompt_judge.py` (2,000,000 bytes and 500 files in the 0.1.0 module, 4,500,000 and 600 from Story 1.14 on, ADR-40) and the base ref in the CI checkout (ADR-41). The snapshot figures of later waves are derived estimates, not measurements of files that do not exist yet (R11); the base-ref behavior in a shallow clone is reproduced only by the fixture test of Story 1.14, because no real pull-request run exists in this planning session.

| Wave | Stories | State of the prompt components and retained files | Retained suites and measurements | Snapshot and base ref | `check --epic <n>` at an epic's last wave | Result |
| --- | --- | --- | --- | --- | --- | --- |
| W1 | 1.1, 1.4, 1.7, 2.10 | no prompt component changed; the redaction trio moves to `scripts/` (1.4) | `test_scenarios.py` and `test_prompt_judge.py` loader assertions, the subprocess test of `test_redaction.py` and the importers edited inside Story 1.4 (reproduced: 3 retained tests fail on the move alone, all 303 pass with these edits) | 950,094 bytes in 72 files plus four new modules and their tests, far below the 2,000,000 and 500 of the 0.1.0 constants; no base-ref reader yet | not an epic end | V1 to V8 green; corpus 326,104 |
| W2 | 1.2, 1.8, 1.14 | unchanged (1.14 adds the manifest and `component_state.py`) | suites measure the 0.1.0 set at the base ref; same results on the unchanged tree | 1.14 sets `MAX_SNAPSHOT_BYTES = 4_500_000` and `MAX_FILES = 600` before any fixture-heavy story and sets `fetch-depth: 0` on the runtime job; shallow-clone fixture asserts the named failure | not an epic end | green; `check --epic 1` |
| W3 | 1.3, 1.5, 1.10, 1.15, 2.1 | unchanged; `docs/profile-schema-v2.md` added, `docs/profile-schema.md` untouched (1.5); `MAX_CONTEXT` 600,000 (1.15) | `test_agent_cli.py` line 380 and `test_agent_cli_e2e.py` lines 304 and 308 read the constant (reproduced: 303 pass); the ceiling-boundary trees are generated at test time | `check` prints `SNAPSHOT` and fails above the bounds or on a symlink (1.15); the new `AGENT_CLI_SHA256` is recorded for 0.1.x | not an epic end | green; corpus 326,104 against ceiling 326,104 |
| W4 | 1.6, 1.9, 1.11, 1.12, 1.16, 1.17, 2.2, 2.5, 2.7, 2.8 | unchanged; path-specific assertions follow the component state (1.17); profile rules (1.16) | `test_prompt_contracts.py` reads through `base_or_current`; `devops.py` and `docs/profile-schema.md` byte-identical; prompt-contract trees generated at test time | snapshot within the bounds; base ref resolves in CI | not an epic end | green |
| W5 | 1.13, 2.3, 2.9, 2.11, 3.5, 4.1 | two skills added (4.1); `devops_k8s.py generate-profile` (1.13); `devops.py` untouched | `test_runtime*.py`, `test_entrypoints.py` and the 0.1.0 setup flow unaffected; guide inventories compare the 14 unchanged skills; corpus at most 351,104 (reproduced: 2 e2e tests fail at 330,000 without 1.15) | snapshot within the bounds; as W4 | Epic 1 ends (1.13): `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic 1` passes: the two Epic 4 skills of 4.1 are tolerated (additive epic, ADR-42), corpus at most 351,104 against ceiling 460,000; reasoned from the stories, not run, because the module does not exist yet | green with Stories 1.14, 1.15 and 1.17; the ceiling is 460,000 from the first Epic 4 skill (ADR-42) |
| W6 | 2.4, 2.6, 4.3 | two skills added (4.3); guarded routes in `devops_k8s.py` (2.6) | as W5; corpus at most 376,104 | as W5 | Epic 2 ends (2.4, 2.6): `check --epic 2` passes: the four Epic 4 skills on disk are tolerated, corpus at most 376,104 against ceiling 460,000 (reasoned, not run) | green |
| W7 | 3.1, 4.4, 4.5 | four skills added (4.4, 4.5); QA runner (3.1) | as W5; corpus at most 426,104 | as W5 | not an epic end | green |
| W8 | 3.2 | no prompt component changed (fixtures) | unchanged | the committed chart fixtures are part of the 24-tree estimate; `check` measures them | not an epic end | green |
| W9 | 3.3 | no prompt component changed (fixtures) | unchanged | as W8 | not an epic end | green |
| W10 | 3.4, 3.7 | no prompt component changed (k3d runtime, fixtures workflow) | unchanged | as W8 | not an epic end | green |
| W11 | 3.6 | no prompt component changed (QA verdict) | unchanged | as W8 | Epic 3 ends (3.6): `check --epic 3` passes: the eight Epic 4 skills on disk (4.1, 4.3, 4.4, 4.5) are tolerated, corpus at most 426,104 against ceiling 460,000 (reasoned, not run) | green |
| W12 | 4.2 | two skills added (4.2); `test_release_points.py` created | corpus at most 451,104 against ceiling 460,000; `RELEASE_EPIC=4` | `RELEASE_EPIC=4` also runs the snapshot check | Epic 4 ends (4.2): `check --epic 4` passes: all ten new skills required, corpus at most 451,104 against ceiling 460,000, no component of Epic 5 or later on disk (reasoned, not run) | end of Epic 4: releasable (0.1.x) |
| W13 | 5.1, 5.2, 5.3, 5.5 | skills rewritten in place (5.1, 5.2, 5.3), `fr-nfr-reviewer` rewritten (5.5) | a `rewritten` component is exempt from the 0.1.0 contract strings (O8); `terraform-terraspace` and the QA needle checks read the base-ref blob (1.17); `ESCALATED` allowed in rewritten agents | snapshot within the bounds | not an epic end | V1 green; not released alone (O3) |
| W14 | 5.4, 5.6 | guides rewritten and the reader extended to every module and contract file (5.4); environments-PR gate (5.6) | guide inventories exact from here; `test_source_reader.py` rebased in 5.4 | as W13 | not an epic end | V1 green; not released alone |
| W15 | 5.7, 5.8, 5.9 | five agents added or adapted (5.7, 5.8); setup command rewritten after the extended reader (5.9), `docs/profile-schema.md` swapped together with it | counts follow the manifest; `ESCALATED` allowed; 5.9 depends on 5.4 so its reader link is verified | as W13 | not an epic end | V1 green; not released alone |
| W16 | 5.10 | issue command rewritten (after 5.4 and 5.9) | as W15 | as W13 | not an epic end | V1 green; not released alone |
| W17 | 5.11 | one command rewritten | as W15 | as W13 | not an epic end | V1 green; not released alone |
| W18 | 5.12 | one command rewritten | as W15 | as W13 | not an epic end | V1 green; not released alone |
| W19 | 5.13 | one command rewritten | as W15 | as W13 | not an epic end | V1 green; not released alone |
| W20 | 5.14 | one command rewritten | as W15 | as W13 | not an epic end | V1 green; not released alone |
| W21 | 5.15 | one command rewritten | as W15 | as W13 | not an epic end | V1 green; not released alone |
| W22 | 5.16 | one command rewritten | as W15 | as W13 | not an epic end | V1 green; not released alone |
| W23 | 5.17 | one command rewritten | as W15 | as W13 | not an epic end | V1 green; not released alone |
| W24 | 5.18 | orchestrator agent and command (5.18); the new flow is complete, the retiring six remain on disk | `RELEASE_EPIC=5`; all 47 components load: corpus at most 592,000 | snapshot near its estimated peak (the retiring six still on disk); `RELEASE_EPIC=5` | Epic 5 ends (5.18): `check --epic 5` passes: all 47 components required, none of Epic 6 or 7 added, corpus at most 592,000 | end of Epic 5: releasable |
| W25 | 6.1, 6.2, 6.3 | scenario catalog, prompt-contract tests, devops.py retirement (6.1 to 6.3) | `test_scenarios.py` rebuilt; `test_prompt_contracts.py` final; `test_runtime*.py` replaced | as W24 | not an epic end | V1 green |
| W26 | 6.4, 6.5, 6.6, 6.7, 6.8 | inventory, retained suites, resume scenarios, conformance (6.4 to 6.8) | `expected_artifacts()` 41 plus the retiring six (6.5); `automation_coverage.py` data lists only (6.4) | as W24; `RELEASE_EPIC=6` | Epic 6 ends: `check --epic 6` (equals 5) passes, same ceiling | end of Epic 6: releasable |
| W27 | 7.1 | retired agents, skills and documents deleted (7.1, after 6.4) | exact set 8, 10, 21, 2; corpus falls by 55,983 bytes | the tree shrinks | not an epic end | V1 green |
| W28 | 7.2 | documentation set (7.2) | unchanged | documents counted in the 170,000-byte estimate | not an epic end | V1 green |
| W29 | 7.3, 7.4 | manifest, marketplace entry, tracker comments (7.3, 7.4) | unchanged | 7.3 keeps `fetch-depth: 0` | not an epic end | V1 green |
| W30 | 7.5 | release gate (7.5) | `RELEASE_EPIC=7`, `component_state.py check --epic 7`: corpus at most 540,000, `SNAPSHOT` within 4,500,000 bytes and 600 files, 26 script modules | final tree measured, not estimated | Epic 7 ends (7.5): `check --epic 7` passes: the exact 0.2.0 set, corpus at most 540,000 | released (0.2.0) |

Residual weaknesses, stated plainly: between Story 5.1 and Story 6.2 a rewritten component is not held to the 0.1.0 contract strings (its own criteria and the lint hold it); `test_release_points.py` does not exist before Story 4.2, so the ends of Epics 1 to 3 rely on `component_state.py check` (whose results at W5, W6 and W11 are derived from the stories, not run, because the module does not exist before Story 1.14 is implemented); the corpus ceilings of Epics 4 to 7 and the snapshot budget are derived estimates until the components exist (R10, R11), the shallow-clone fix is reproduced by a fixture test and not by a real CI run (it is observed on the first pull request of Story 1.14), and the request allowance of 8,000 bytes assumes that the rebuilt scenario catalog (Story 6.1) keeps its prompts near the 3,893 bytes of the 0.1.0 catalog.

## Verdict

Verdict: ready

Justification after round-fix 3: the two blockers of this round (the plugin-snapshot bounds of the retained prompt judge and the base ref in a shallow CI checkout) are fixed in Story 1.14 (W2, before any fixture-heavy story) with the per-release-point check of Story 1.15, ADR-40 and ADR-41, the audit above was re-run wave by wave with the two new columns, and the earlier blockers (the corpus cap of the retained agent CLI and the redaction move) stay fixed in Stories 1.15 and 1.4; the three earlier majors (path-specific prompt-contract assertions, the 0.1.0 discover output and schema document, the unverified imports at the 0.1.x release points) are fixed by Story 1.17, ADR-39 and the `devops_k8s.py` entry script, every FR and NFR is covered, every story has a single dependency line pointing to a smaller id (Stories 5.9 and 5.10 now include Story 5.4), stories of one wave touch disjoint files, and the releasability audit above holds wave by wave. The open risks are R10 and R11 (the corpus ceilings and the snapshot budget are estimates that the per-release-point check turns into a failing story, not a silent break) and the product-owner decision A12 of the PRD. Second-review finding on release points (ADR-42): the earlier rule made `check --epic 1`, `2` and `3` exit 1 at W5, W6 and W11 because Epic 4 skills were already on disk, so the releasability claim held only in story-id order; Epics 1 to 4 are now one cumulative 0.1.x line, the check tolerates additive components and takes the ceiling of the highest additive epic present, 0.1.x release points are checkpoints without tag or version bump (so `MANIFEST_SHA256` of `plugin.json` is never stale), the shallow-clone test uses a `file://` clone and asserts that the clone is shallow, and the audit above carries the exact `check --epic <n>` result at each epic's last wave. Phase 4 can start with the bmalph implement step; run the stories in wave order from the Wave Plan of `epics.md`, with Epic 5 treated as one release unit.
