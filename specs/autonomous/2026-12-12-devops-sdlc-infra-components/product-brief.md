---
stepsCompleted:
  [
    step-01-init,
    step-02-vision,
    step-03-users,
    step-04-metrics,
    step-05-scope,
    step-06-complete,
  ]
inputDocuments:
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/research.md
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/research-external-plugins.md
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/product-brief.md (format reference and the plan this brief extends)
date: 2026-12-12
author: Mary (BMAD analyst agent), autonomous run for the product owner's surrogate
mode: autonomous (no interactive prompts; open questions resolved as Assumptions)
workflowType: product-brief
---

# Product Brief: infrastructure implementation know-how for the `devops-sdlc` plugin (delta to 0.2.0)

Path conventions and ids follow `research.md` of this bundle: component ids C-01 to C-37, needs N1 to N10, new gate needs NG-1 to NG-7, delta risks DR-n and delta assumptions DA-n. The 0.2.0 bundle is `specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/`; its ids are written "0.2.0 FR-n" where a bare number could be mistaken for an org id.

## Executive Summary

The plugin `devops-sdlc` is being rewritten (0.2.0) into a safe delivery loop for the Kubernetes-native VilnaCRM platform: a stage machine, write-path guards, static and runtime QA gates, a release path and a Pulumi scope guard. That plan says what the worker may do and how a change is checked, but it carries implementation know-how for only a few of the platform parts.

The owner asked on 2026-12-12 that the plugin be able to build, change, upgrade and operate every part of the new platform:
the Contabo servers and the Pulumi hosting project, the k3s cluster and its rehearsal node, upgrades, etcd snapshots, Cloudflare DNS, Tunnel and Access, R2, the edge gateway, cert-manager, Argo CD, the umbrella and library charts, Rollouts, Sealed Secrets, the admission policies, the flag relay, alert-bridge, the observability stack, PostgreSQL with its pooler and backups,
Kafka, Valkey, the SMTP relay, the supply chain, the local stack and the static-site serving of the website.

This delta adds that know-how as one more additive epic of the same plan.
Each of the 37 components that the org plan lists gets exactly one owning skill that covers install, configure, size, health, upgrade, backup and restore, observation, security, runbook and QA proof, and each component gets a named proof, either an existing or a new QA gate or a recorded drill artifact that the plugin reads.
The plugin authors and verifies the pull request; CI, Argo CD, the org GitHub App or a human applies it.

Three later owner requests of 2026-12-12 extend the delta.
First, agents should use the open plugins that fit the stack so that they write good infrastructure as code, including the Kubernetes charts, test it locally and cover the whole delivery, operations and reliability practice: candidates pass a rubric, are pinned by commit and tree hash, and adapted text carries attribution and is rewritten to the allowlisted forms.
Second, the FR/NFR reviewer checks every solution and pull request against a versioned catalog of Kubernetes and other infrastructure best practices. Third, the Argo CD, Kubernetes and Cloudflare MCP servers are allowed under guards: read-only against shared targets, writable on the local cluster only, every call logged.
A fourth concern follows from the budget decision: the raised prompt cap must not become the size of a working session, so each session loads only the skills its run selects.

## Problem Statement

1. Of the 37 components, 9 have no coverage in the 0.2.0 plan, 24 have only a convention, a gate or a passing mention, and 4 are covered (research, "Current plugin coverage"). A worker given an issue such as "add a Valkey replica" or "upgrade CloudNativePG" has the guards and the gates but no skill that says which files change, in what order, with which values and which proof.
2. The 0.1.0 plugin has no Kubernetes content at all, so nothing can be carried over except the machinery and the generic operational skills.
3. The 0.2.0 architecture says both that the plugin does not install the platform and that it builds the platform as the worker in the org phases P1 to P4. Without an agreed reading, skills could drift toward telling an agent to apply changes.
4. Several components cannot be proven by any planned gate: cloud-init, nftables, the first-boot script, an etcd snapshot restore, a k3s upgrade, a database failover, a backup restore. A skill that cannot name a proof would be advice, not a procedure.
5. The org plan has no story for operating-system upgrades of the nodes, which the owner lists.
6. The prompt corpus has a hard cap (about 62,000 usable bytes beyond the final 0.2.0 plan), so the answer cannot be one long skill per component.

## Target Users

| User                                                                                  | Need                                                                                                                      |
| ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| Worker agents: the implementer, the planner and the QA tester                         | A component skill that tells them the change set, the order, the limits and the proof before they write a line            |
| Reviewer agents: security, k8s quality and rollout-safety lenses, the FR/NFR reviewer | The same skill as the rule source, so a review finding cites a rule and a component instead of a taste                    |
| The `sdlc-orchestrator` team lead command                                             | A single place that lists components, owning skills and proofs, so the triage table has one verdict per skill and no gaps |
| The maintainer (platform owner and the human custodians of keys and approvals)        | Pull requests that stop at the human step, name it and its owner, and carry the evidence a human needs to approve them    |
| The future `sdlc-team-lead` plugin                                                    | A stable, versioned list of what the worker can build and prove, read through the existing contract and result record     |

## Proposed Solution

1. **A component inventory as data.** The 37 components, their layer, delivery path, owner repository, version source, phase and org ids become a checked artifact of the plugin (the PRD of this bundle decides its form), so a structural test can prove that each component has one owning skill.
2. **Component skills grouped to fit the corpus budget.** A small number of new or extended skills own the 37 components. A skill states rules, the files to change, the order and the proof; it never copies a version number (DA-4). The grouping is a decision for the architecture of this bundle (DR-1).
3. **A need matrix per component.** For every component the skill carries content for the ten needs that apply (install, configure, size, check health, upgrade, back up and restore, observe, secure, runbook, QA proof) and says for each whether the worker produces the change (`Y`) or CI or a human performs it and the worker reads the evidence (`H`).
4. **A proof per component.** Existing gates G1 to G8, R1 to R4 and RS are used where they can prove the component.
   Where they cannot, new proofs are added next to them without renumbering (NG-1 to NG-7): a wider CRD schema set, host-layer static checks, a per-add-on install and upgrade proof in k3d, data-tier proofs against a local S3 store, an observability pipeline proof, a drill-evidence reader and a structural coverage test.
5. **Review and triage updated.** The review lenses and the triage table list the new skills, and a lens row refuses any skill instruction that has an agent apply a change to a hosted target.

## Goals

| Id  | Goal                                                                                                                                         |
| --- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| G9  | The plugin can plan, implement, review and QA a change to every inventoried component through a pull request                                 |
| G10 | Every inventoried component has exactly one owning skill, and every skill states its apply owner and its proof for each component            |
| G11 | Every need that applies to a component (N1 to N10) has content in the owning skill, or a recorded reason that it does not apply              |
| G12 | The safety model of 0.2.0 is unchanged: no agent applies to a hosted target; applies stay with CI, Argo CD, the org App or a human           |
| G13 | Skill text stays inside the prompt-corpus and snapshot budgets, with the measured numbers recorded                                           |
| G14 | The delta is additive: no 0.2.0 story id changes, and the existing 71 stories keep their GitHub issue mapping                                |
| G15 | Agents use reviewed open plugins and adapted content for the stack, pinned and checked, without widening the safety model                    |
| G16 | Every plan and pull request is checked against a versioned infrastructure best-practice catalog, with one verdict per applicable rule        |
| G17 | Argo CD, Kubernetes and Cloudflare MCP servers are usable read-only on shared targets and writable on local k3d only, with every call logged |
| G18 | An agent session loads only the skills its run selects and stays well below the context window                                               |

## Success Metrics

| Id  | Metric                                                                                                                            | Target                                                                              | Observable by                                                         |
| --- | --------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| K13 | Inventoried components that have exactly one owning skill                                                                         | 37 of 37                                                                            | structural test of the inventory against the skill folders            |
| K14 | Applicable needs (N1 to N10) with content in the owning skill, per component                                                      | 100%                                                                                | per-skill statement test over the matrix of the PRD                   |
| K15 | Components with a named proof (a gate, a new proof or a named drill artifact)                                                     | 37 of 37                                                                            | inventory test: the proof field is not empty                          |
| K16 | New proofs (NG-1 to NG-7) that exist as a script, a test and a gate or sub-row row with a closed `not run` reason                 | every accepted NG, none half-defined                                                | gate catalog test and fixture run                                     |
| K17 | Agent commands that can apply to a hosted target                                                                                  | 0                                                                                   | allowlist denied-verb matrix unchanged and extended                   |
| K18 | Skill instructions that tell an agent to apply, seal, merge or dispatch                                                           | 0                                                                                   | review lens row and a text search in the skill tests                  |
| K19 | Version numbers copied into skill text                                                                                            | 0                                                                                   | text search for version literals outside the allowed list             |
| K20 | Prompt corpus bytes at the 0.2.0 release point                                                                                    | at or under the ceiling set by the delta                                            | `component_state.py check` ceiling                                    |
| K21 | Org ids cited by the inventory that do not exist in the org export                                                                | 0                                                                                   | id check against the export recorded in the bundle                    |
| K22 | Behavioral scenarios per skill group (one build change, one upgrade, one refusal of an agent apply)                               | at least 3 per group, all pass                                                      | scenario catalog and judge run                                        |
| K23 | 0.2.0 story ids changed or removed by the delta                                                                                   | 0 of 71                                                                             | diff of the 0.2.0 epics file                                          |
| K24 | Companions and MCP servers that are pinned by a 40-hex commit (and a tree hash or image digest) and have a recorded rubric result | 100%, 0 tags or branches as pins                                                    | `companion_check.py verify`, `mcp_guard.py verify`, profile validator |
| K25 | Adapted blocks with a header, a notice entry, a licence on the allow-list and no refused command                                  | 100%                                                                                | `test_companion_check`, apply-instruction scan                        |
| K26 | Best-practice rules with a stable id, a source, a severity, an owner and a gate or review check                                   | 68 of 68                                                                            | `best_practice.py validate`                                           |
| K27 | Applicable rules with a verdict and evidence at stage 2 and stage 4; silent skips                                                 | 100%; 0 skips; 0 blocking fails at merge                                            | `best_practice.py check`, FR/NFR gate status on head                  |
| K28 | Rule findings reported twice                                                                                                      | 0                                                                                   | finding key (rule id plus file) test                                  |
| K29 | MCP write tools that a scenario shows are refused against rehearsal, main (test and prod namespaces) and the Cloudflare account   | all, and allowed on local k3d only                                                  | `tests/test_mcp_guard.py` scenario `mcp_write_refused`                |
| K30 | MCP tool calls that are logged with server, tool, class, target, verdict and argument hash                                        | 100%; 0 calls without a log line                                                    | `mcp_guard.py log`, `mcp-calls.jsonl`                                 |
| K31 | Bytes one agent session loads (composed request)                                                                                  | at most 60% of the window (540,000 bytes at 300,000 tokens and 3.0 bytes per token) | `component_state.py budget`                                           |

## Scope

### In scope

1. The inventory of the 37 components and its structural checks.
2. Component skills that own the 37 components, covering the ten needs, the apply owner and the proof, and the update of the review triage and the decision guide to list them (landing before 0.2.0 Story 5.4 and the Epic 5 cutover).
3. Extension of existing 0.2.0 skills and gates where that is the owner: `python-pulumi`, `security-iam`, `observability`, `backup-recovery`, `supply-chain`, `progressive-delivery`, `helm-chart-conventions`, `local-stack`, and the CRD schema set of G2.
4. The new proofs that the accepted NG items define, with fixtures and tests that follow the 0.2.0 rules (100% script coverage, stdlib Python, make-only execution).
5. Runbook content inside the skills for each component, including the human step and its owner where a step is human-only.
6. A decision on the operating-system upgrade path (DA-6) and a finding to the org plan owners for the missing story.
7. Companion plugins and adapted content: the profile `companions` list, `companion_check.py`, the rubric and the review stories, `THIRD_PARTY_NOTICES.md`, the Pulumi content rewritten to the offline validation path.
8. The infrastructure best-practice catalog (`contract/best-practices.yml`, `best_practice.py`) and its use by the FR/NFR reviewer at stage 2 and stage 4, with the division of findings among the four reviewers.
9. The guarded Argo CD, Kubernetes and Cloudflare MCP servers (`contract/mcp-servers.yml`, `mcp_guard.py`), the call log and the refused-write scenario.
10. A per-session context ceiling and per-session skill selection.
11. Amendments (AM-30 and up) to the 0.2.0 PRD and architecture that this delta needs: the statement about installing, the skill count, the corpus ceiling, the allowlist tools of any host-layer check and the G2 schema set.

### Out of scope

- Installing, applying or operating anything on a live target by an agent: the Pulumi apply, `kubectl` or `helm` writes on a hosted cluster, sealing or reading secrets, merging, dispatching `flag-kill.yml` or `service-rollback.yml`, moving `deploy/prod`. Applies stay with CI, Argo CD, the org GitHub App and the maintainer under the 0.2.0 safety model.
- Building the platform itself: the contents of bootstrap-infrastructure, the charts and the cluster are produced by org phases P1 to P4 through pull requests that the worker may author but that this bundle does not deliver.
- Human-only steps of the org plan (accounts and payment, the Pulumi Cloud token, root credentials, the name-server move, key custody, the first paid apply, spike acceptance): the skills list them and stop.
- The future `sdlc-team-lead` plugin and the QA-agent logic (hooks are in scope only as chart and workflow content).
- Service application changes (Kafka for SQS, the Doctrine ORM moves, shard-ready rules, OpenFeature providers, `/metrics`), which stay ordinary tasks of the existing stages.
- Any cloud provider other than Contabo, Cloudflare and GitHub, any engine other than Pulumi (Python), and the choice of the production mail provider beyond the SMTP interface of the org plan.
- A companion plugin in the headless loop, an MCP write against a shared target, and a waiver of a best-practice rule in the profile.
- Changing the org plan: findings (the missing operating-system story, the edge replica counts) are reported, not edited.

## Constraints

- Hosting and cost: Contabo with three Cloud VPS 8 servers plus one rehearsal server, Cloudflare Free (DNS, Tunnel, Access, R2), no cloud-managed Kubernetes, hard cap of 125 USD a month including 20% VAT; a skill that proposes a sizing change must check the cap first.
- Safety: the 0.2.0 safety model (ADR-8), the write-path guard, the read-only kubeconfig and the absence of any hosting credential on the agent host are not relaxed by this delta.
- Make is the only command surface; plugin scripts stay stdlib Python with no new runtime dependency; quality bars may only be tightened.
- Prompt budget: all `.md` files under `commands/`, `agents/` and `skills/` count toward one capped corpus; the ceilings of 0.2.0 (600,000-byte cap, 530,000-byte final plan) and the snapshot bounds (4,500,000 bytes, 600 files) are the starting point of every size decision.
- Ids continue the 0.2.0 numbering (FR-41, NFR-22, ADR-46, AM-30, Epic 8, readiness findings from IR-55); existing 0.2.0 story ids never change.
- Model routing stays as 0.2.0 encodes it in the agent definitions; this delta adds no agent and changes no routing.
- Outside content (companions, adapted text, MCP servers) is untrusted until reviewed and pinned; it never widens the safety model, and credentials for MCP servers come from the environment secret store only.
- Context: the raised prompt cap (890,000 bytes, about 297,000 tokens at 3.0 bytes per token) bounds the judge snapshot only; one agent session stays at or under 60 percent of the window.
- Org ids are cited from the org export and are never guessed; a fact that only one org document states is tagged `D` in the research.

## Relation to the 0.2.0 plan

- **Extends, does not restate.** The 0.2.0 bundle stays the plan of record for the loop, the guards, the gates and the release path. This bundle adds Epic 8 and amendments; where a 0.2.0 sentence conflicts with it, the amendment names the sentence.
- **Additive like Epic 4.** Epic 8 adds new skills and new proofs with new names, lands before 0.2.0 Story 5.4 (the meta-guides list every skill) and before the Epic 5 cutover, and ships in release 0.2.0. It does not add a version of its own.
- **Skills it touches.** New skills own the uncovered and partial components; existing 0.2.0 skills named in "In scope" gain content for the components they already own by name. The retiring skills of 0.2.0 Epic 7 get no content.
- **Gates it touches.** G2 gets a wider schema set; G7 gets a host-layer sub-row; a per-add-on runtime proof and a data-tier proof are added beside R1 to R4 and RS; the QA gate order and the closed `not run` reasons are kept unless a gap is proven.
- **Counts that change.** The pinned counts of 0.2.0 (20 skills, 2 guides, 26 script modules, 30 test modules, the corpus ceilings) change only through amendments of this bundle, and the Story 5.4 text "21 target skills" is reconciled with the architecture count of 20 (DR-13).
- **Org plan.** The org plan stays the source of truth for every platform fact. The plugin follows its phases, ids and pins; it reports disagreements instead of choosing silently.

## Risks

See `research.md` (Risks, DR-1 to DR-14) and `research-external-plugins.md` (Risks, DR-15 to DR-22).
Highest: the raised cap sitting at the context window (DR-1; answered by K31), outside content with hidden instructions (DR-15 to DR-22), an MCP tool list that changes with a new server version, the prompt-corpus cap against 37 components (DR-1); the missing operating-system upgrade story in the org plan (DR-3); runtime proof budgets of the k3d gate (DR-4);
skills drifting toward applying changes (DR-7); undecided P0 spikes for the edge, the backup plugin, the state home and the mail relay (DR-8);
alpha plugins on the critical path (DR-9).

## Assumptions

> Assumption: this brief inherits DA-1 to DA-9 of `research.md` (meaning of implement, one owning skill per component, the 37-component scope, no version numbers in skills, phases from org stories, the operating-system path, additive gates, Epic 8 placement, id continuation) and the assumptions A1 to A9 of the 0.2.0 research.
>
> Assumption: "exactly one owning skill" means one owner per component and allows one skill to own several components; the number of skills follows from the corpus budget, not from the component count.
>
> Assumption: the success metric targets only tighten the 0.2.0 bars (100% script coverage, zero lint findings, no agent write to test or prod); K13 to K23 are new checks, none lowers an existing threshold.
>
> Assumption: "measurable" means each metric names a test, a script exit code, a gate result or a file that reports pass or fail without judgement.
