# Architecture: devops-sdlc infrastructure components (delta bundle on 0.2.0)

Status: stage 3 of the delta run `2026-12-12-devops-sdlc-infra-components`. Inputs: `research.md`, `research-external-plugins.md`, `product-brief.md`, `prd.md`. Model: `specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/architecture.md` (0.2.0). This file is a delta: it states only what changes. Anything not named here keeps its 0.2.0 text, ids and numbers.

Numbering continues the 0.2.0 series: FR-41 and up, NFR-22 and up, ADR-46 and up, AM-42 and up (the PRD uses AM-30 to AM-41), Epic 8, readiness IR-55 and up. Org plan ids are written "org ADR-n" so that they do not collide with plugin ADR numbers. Open questions are answered with the recommended option and recorded as assumptions (AS-n).
A `?` marks a value that cannot be verified from the tree and is checked by a named story.

## Summary

The plugin gains an infrastructure component catalog of 37 components in 8 layers (`contract/component-catalog.yml`, checked by `component_catalog.py`), ten new skills and six extended Epic 4 skills that own them, seven new proof scripts, one new skill that carries a versioned infrastructure best-practice catalog (`contract/best-practices.yml`), a companion-plugin policy,
and a guarded use of three MCP servers. The plugin authors and verifies infrastructure pull requests. CI, Argo CD, the org GitHub App or a human applies them. The agent never applies anything live.

| Item                     | 0.2.0 final                  | With Epic 8                                                                           |
| ------------------------ | ---------------------------- | ------------------------------------------------------------------------------------- |
| Target skills            | 20                           | 31 (10 new components, 1 best-practice skill; 6 Epic 4 skills extended)               |
| Skill folders at 5.4     | 24 listed (14 + 10), 20 kept | 35 listed (14 + 10 + 11), 31 kept after 4 retire (AM-43)                              |
| Scripts                  | 26                           | 36 (+10)                                                                              |
| Test modules             | 30                           | 77 (+47, exact pin; re-pinned at release)                                             |
| Contract files           | 2                            | 5 (+3: component catalog, best practices, MCP servers)                                |
| Plugin-root notices file | 0                            | 1 (`THIRD_PARTY_NOTICES.md`, only when adapted content exists; the pinned count is 1) |
| Commands, agents, guides | 8, 10, 2                     | unchanged                                                                             |
| Prompt-judge artifacts   | 40                           | 51 (pin in `prompt_judge.py` `EXPECTED_ARTIFACTS`)                                    |
| Agent CLI `MAX_CONTEXT`  | 600,000                      | 890,000 (ADR-46, judge snapshot only; session ceiling 540,000)                        |
| Runtime rows             | R1 to R4, RS                 | plus R5, `R5-cluster`, R6, R7; static plus `G7-host` and DE                           |

Hard budget stays $125 per month including 20 percent VAT (FR-46 check, ADR-55).

## Tech Stack deltas

| Concern           | Choice                                                                                            | Note                                                |
| ----------------- | ------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| Catalog           | YAML under `contract/`, read by stdlib Python through the existing restricted YAML reader (0.2.0) | no new parser, no new dependency                    |
| Proof engines     | k3d (existing), kubectl and helm through `devops_k8s.py`, one in-cluster SeaweedFS S3 for R6      | all behind profile make targets                     |
| Host checks       | `cloud-init schema`, `shellcheck`, `nft -c -f` (check-only forms), `host_check.py`                | rootless network namespace for `nft -c` (risk R-22) |
| Cost check        | `cost_check.py` over the profile price table                                                      | worst-case price scenario (ADR-55)                  |
| Drill evidence    | `drill_evidence.py` over a GitHub Actions artifact                                                | read by head commit date (ADR-52)                   |
| Best practices    | `best_practice.py` over `contract/best-practices.yml`                                             | ADR-58                                              |
| Companion plugins | `companion_check.py` over the profile `companions` list                                           | pinned by commit and tree hash (ADR-57)             |
| MCP servers       | Argo CD, Kubernetes and Cloudflare servers started from pinned images, guarded by `mcp_guard.py`  | read-only against shared targets (ADR-59)           |

## Constraints deltas

- C-A: the explicit-context backend still puts the whole plugin corpus in one prompt. The corpus cap rises by ADR-46, never by a lint or workflow change. `tools/plugin-quality/` and workflow thresholds stay untouched.
- C-B: Epic 8 is additive. It adds new skill folders and extends only skills that Epic 4 creates. It never edits an Epic 5 ADAPT skill, because 0.1.0 commands still load those until the cutover.
- C-C: install versus generate (DA-1): the plugin authors and verifies; CI, Argo CD, the org GitHub App or a human applies. The 0.2.0 sentence "the plugin does not install" is replaced by AM-42.
- C-D: outside content (companion plugins, adapted text, MCP servers) is untrusted until reviewed and pinned. It never widens the 0.2.0 safety model.
- C-E: one owning skill per component; one skill may own several (DA-2).
- C-F: every new script is stdlib Python, takes argv, has 100 percent line and branch coverage, and takes `--allow-network` if it touches the network.
- C-G: org plan conflicts are reported, never edited in the org plan (see "Org plan conflicts").

## Plugin Layout delta

```text
plugins/devops-sdlc/
  contract/
    component-catalog.yml        # new, ADR-47
    best-practices.yml           # new, ADR-58
    mcp-servers.yml              # new, ADR-59
  scripts/
    component_catalog.py  cost_check.py  drill_evidence.py  host_check.py
    addon_proof.py  datatier_proof.py  pipeline_proof.py
    companion_check.py  best_practice.py  mcp_guard.py           # 10 new
  skills/
    contabo-hosting/  k3s-cluster/  cluster-operations/  cloudflare-edge/
    edge-gateway/  gitops-platform/  observability-stack/  alert-path/
    postgres-platform/  messaging-and-cache/  infrastructure-best-practices/   # 11 new
  THIRD_PARTY_NOTICES.md          # new, only when adapted content exists (ADR-57)
  docs/
    component-catalog.md  org-plan-findings.md  companions.md       # new (Stories 8.51, 8.29)
    testing/epic-8-measurements.md                                  # new (Story 8.53)
  tests/  (11 + 3 new modules, see Test Architecture)
```

The plugin tree holds no `hooks/` folder, no `.mcp.json` and no settings file. The retained `agent_cli.validate_plugin_manifest` refuses a plugin root that holds `hooks`, `.mcp.json`, `.lsp.json` or `monitors`, and a shipped hook would change every session of the installed 0.1.x plugin (NFR-26).
**Amendment (2026-12-24, ADR-60):** the tree holds one `hooks/` folder. It has exactly the `SessionStart` hook that prints the safety rules, and `validate_plugin_manifest` accepts only that hook. The MCP guard stays outside the plugin tree.
The MCP guard entry, the server launch configuration and the deny entries live in the project of the repository that enables MCP: `.claude/settings.local.json` and `.mcp.json`, both git-ignored and written by `do-sdlc-setup` from the output of `mcp_guard.py config` (ADR-60, AM-66).

The six extended skills keep their Epic 4 folders: `helm-chart-conventions`, `progressive-delivery`, `feature-flags`, `supply-chain`, `local-stack`, `gitops-promotion`.

The 0.2.0 Plugin Layout says "21 skill folders", the Skill Library lists 20, and Story 5.4 says "21 target skills and the three retiring skills". These disagree. AM-43 fixes the count: 20 target skills, 4 retiring (`terraform-terraspace`, `state-migration`, `infrastructure-quality`, `delivery-and-rollback`). Story 5.4 text is amended to match; the story ids do not change.

## Infrastructure Component Catalog

### Component table

Layers: L1 hosting, L2 cluster, L3 edge, L4 gitops, L5 security, L6 observe, L7 data, L8 delivery. Delivery surfaces use the research codes: PU Pulumi program, CI cloud-init and node config, WF workflow, HM human step, AD Argo CD add-on, UC umbrella chart, LC library chart, SC service chart, RB runbook. Apply owners: `ci`, `argo-cd`, `org-app`, `human`, `local`.
Org ids are the main epics from the org plan (stories are in the catalog file).

| Id   | Layer | Owning skill           | Delivery   | Apply owner | Gates and proofs                         | Org epics    |
| ---- | ----- | ---------------------- | ---------- | ----------- | ---------------------------------------- | ------------ |
| C-01 | L1    | contabo-hosting        | PU         | ci          | G7-pulumi, G8                            | E1, E38      |
| C-02 | L1    | k3s-cluster            | PU, CI     | ci          | G7-host                                  | E1           |
| C-03 | L1    | contabo-hosting        | WF, PU, HM | human, ci   | G7-pulumi, DE full-rebuild, state-export | E39          |
| C-04 | L1    | contabo-hosting        | PU, AD, HM | ci          | G7-pulumi                                | E39          |
| C-05 | L2    | k3s-cluster            | CI, PU     | ci          | G7-host, R5-cluster, DE node-loss        | E1, E29      |
| C-06 | L2    | k3s-cluster            | PU, CI     | ci          | G7-host, DE destroy-and-recreate         | E1, E38      |
| C-07 | L2    | cluster-operations     | AD, RB     | argo-cd     | G2, R5-cluster                           | E4, E29      |
| C-08 | L2    | cluster-operations     | CI, RB     | human       | G7-host, R5-cluster, DE etcd-restore     | E29          |
| C-09 | L2    | cluster-operations     | RB, PU, AD | argo-cd     | G2                                       | E29, E38     |
| C-10 | L3    | cloudflare-edge        | PU         | ci          | G7-pulumi                                | E3, E36      |
| C-11 | L3    | cloudflare-edge        | PU, AD     | argo-cd     | G2, R5                                   | E3, E38      |
| C-12 | L3    | cloudflare-edge        | PU         | ci          | G7-pulumi                                | E1, E38      |
| C-13 | L3    | cloudflare-edge        | PU, HM     | ci          | G7-pulumi                                | E1, E36, E38 |
| C-14 | L3    | edge-gateway           | AD, UC     | argo-cd     | G2, R5                                   | E26, E3, E36 |
| C-15 | L3    | edge-gateway           | AD, UC     | argo-cd     | G2, R5                                   | E3, E4       |
| C-16 | L4    | gitops-platform        | CI, AD     | ci, argo-cd | G2, R5                                   | E4, E8       |
| C-17 | L4    | gitops-platform        | UC, WF     | argo-cd     | G8, R5 (by pin key)                      | E4, E7, E23  |
| C-18 | L4    | helm-chart-conventions | LC         | local       | G1, G2                                   | E7           |
| C-19 | L4    | progressive-delivery   | AD, LC     | argo-cd     | G2, R2, R5                               | E4, E37      |
| C-20 | L5    | supply-chain           | AD, HM     | argo-cd     | G2, R5                                   | E4, E1       |
| C-21 | L5    | supply-chain           | AD         | argo-cd     | G2, R5                                   | E6           |
| C-22 | L5    | supply-chain           | WF         | ci          | G1, G8                                   | E6, E24      |
| C-23 | L6    | feature-flags          | AD, SC     | argo-cd     | R5                                       | E28, E9      |
| C-24 | L6    | alert-path             | AD, WF     | argo-cd     | G2, R7                                   | E9, E37      |
| C-25 | L6    | observability-stack    | AD         | argo-cd     | G2, R5, R7                               | E9           |
| C-26 | L6    | observability-stack    | AD         | argo-cd     | R5, R7                                   | E9, E36      |
| C-27 | L6    | observability-stack    | AD, LC     | argo-cd     | G2, R5, R7                               | E36          |
| C-28 | L6    | alert-path             | AD, WF     | argo-cd     | R7                                       | E9, E36      |
| C-29 | L7    | postgres-platform      | AD         | argo-cd     | G2, R6, DE pitr-restore                  | E25, E2      |
| C-30 | L7    | postgres-platform      | AD         | argo-cd     | R6                                       | E2           |
| C-31 | L7    | postgres-platform      | AD, RB     | argo-cd     | G6, R6, DE pitr-restore                  | E31, E2, E22 |
| C-32 | L7    | messaging-and-cache    | AD, LC     | argo-cd     | R6                                       | E27, E5      |
| C-33 | L7    | messaging-and-cache    | AD         | argo-cd     | R6                                       | E5, E36      |
| C-34 | L8    | local-stack            | WF, SC     | local       | R3                                       | E10          |
| C-35 | L8    | helm-chart-conventions | SC, LC     | ci          | G2, R1                                   | E19, E18     |
| C-36 | L8    | gitops-promotion       | WF         | org-app     | G1, G8                                   | E8, E37      |
| C-37 | L8    | progressive-delivery   | LC, WF     | ci          | G2, R7                                   | E37          |

Counts: 37 components, 8 layers, 4 class C, 24 class P, 9 class F (research coverage classes). The need matrix has 331 applicable need lines and 39 `-` cells (N3 14, N6 24, N8 1). The Cloudflare, Contabo and etcd components never receive R5 because their target is not a chart; their proofs are static plus drills.

Two differences from the PRD wording, both recorded in AM-47: R5 is selected by the catalog field `addons`, not by a component range, which adds C-14 and C-23 and removes none; and C-05 is added to the DE set because org story S29.4 (node-loss drill on real prod) is listed under it.

### Catalog file schema

`contract/component-catalog.yml` is hash-verified like the other contract files (ADR-36 extension, AM-58). Top-level keys:

- `catalog_version: 1`.
- `crd_families`: default G2 families (see QA Gate Catalog); the profile may add, never remove.
- `non_component_globs`: paths that belong to no component (docs, tests, workflow files owned by 0.2.0 gates).
- `components`: a list of 37 entries.

One entry:

| Key              | Type          | Meaning                                                                                      |
| ---------------- | ------------- | -------------------------------------------------------------------------------------------- |
| `id`             | `C-nn`        | stable, never reused                                                                         |
| `name`           | string        | as in the inventory                                                                          |
| `layer`          | `L1`..`L8`    | one of eight                                                                                 |
| `delivery`       | list          | codes PU, CI, WF, HM, AD, UC, LC, SC, RB                                                     |
| `phase`          | list          | P0..P4 from the org plan, compared with `components.phase` in the profile                    |
| `owner_repo`     | string        | repository that holds the files (`bootstrap-infrastructure` for most)                        |
| `version_source` | string        | where the pin lives (`platform/versions.yaml` key, Pulumi pin, workflow ref)                 |
| `org`            | map           | `fr`, `adr`, `epic`, `story` lists of org ids                                                |
| `globs`          | list          | repository globs that select the component from a diff                                       |
| `kinds`          | list          | Kubernetes kinds the component renders (feeds G2 family coverage)                            |
| `addons`         | list          | `versions.yaml` keys that select R5 (empty for non-chart components)                         |
| `owning_skill`   | string        | exactly one skill folder name                                                                |
| `needs`          | map N1..N10   | `Y`, `H` (human or outside step) or `-` with a reason string                                 |
| `apply_owner`    | map need->who | one of `ci`, `argo-cd`, `org-app`, `human`, `local` for every `H` need                       |
| `proof`          | list          | gate and proof ids required when the component is selected                                   |
| `drills`         | list          | drill names from the profile `drills` map                                                    |
| `state`          | string        | `defined`, `after-spike` or `deferred`                                                       |
| `data_state`     | string        | `none`, `rebuilt-from-git`, `backed-up` or `accepted-loss` (the data-state field of FR-41)   |
| `after_spike`    | string        | decision record id when `state` is `after-spike` (for example the E26 edge choice)           |
| `human_steps`    | list          | `{id, owner}` only; the prose lives in the skill N9 table and a test checks both sides agree |

Rules checked by `component_catalog.py validate` (G8 calls it): ids are unique and contiguous; every id has exactly one owning skill that exists on disk when its epic has landed; every `H` need names an apply owner; every `-` need has a reason; `state` and `data_state` hold one of their allowed values; every proof id is in the closed set of the Gate Catalog; every `drills` name
exists in the profile; every glob compiles;
no glob of a component matches a path that `non_component_globs` lists.

Decision (PA-3 is not used): no procedure text lives in data files. The catalog carries ids, globs, kinds, needs flags and proofs. Procedure stays in skill sections, where the corpus budget counts it. `show` prints catalog fields only.

### Script contract: `component_catalog.py`

Stdlib only. Reads the catalog and, for `select`, the profile and git diff output. No network.

| Subcommand                                                             | Behavior                                                                                                                                                                        | Exit                                                         |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| `validate [--catalog PATH]`                                            | schema and rules above; prints `VALID: 37 components, 8 layers`                                                                                                                 | 0 valid, 1 invalid, 2 usage                                  |
| `select --diff BASE..HEAD or --changes FILE [--hints IDS] [--phase P]` | maps changed paths to components, parses base and head `platform/versions.yaml` to map changed add-on keys to components plus C-17, prints selection, proofs, skills, `unowned` | 0, 1 when `unowned` is not empty, 2 usage or unknown hint id |
| `show C-nn`                                                            | prints the catalog fields of one component                                                                                                                                      | 0, 1 unknown id                                              |
| `guide-rows`                                                           | prints one decision-guide triage row per new skill                                                                                                                              | 0                                                            |
| `budget --selection FILE`                                              | sums the QA proof budgets of the selected proofs and compares with `quality.max_qa_minutes`                                                                                     | 0 within, 1 over (the plan stage splits the PR), 2 usage     |

A deleted file selects its old component through the base ref. An unowned path becomes a code-quality finding, not a silent skip. A hint that names a component absent from the catalog is exit 2.

## Diagrams

### Platform layers and owning skills

```mermaid
flowchart TB
  subgraph L1[L1 hosting]
    C01[C-01 C-03 C-04 contabo-hosting]
    C02[C-02 C-05 C-06 k3s-cluster]
  end
  subgraph L2[L2 cluster]
    C07[C-07 C-08 C-09 cluster-operations]
  end
  subgraph L3[L3 edge]
    C10[C-10 to C-13 cloudflare-edge]
    C14[C-14 C-15 edge-gateway]
  end
  subgraph L4[L4 gitops]
    C16[C-16 C-17 gitops-platform]
    C18[C-18 helm-chart-conventions]
    C19[C-19 progressive-delivery]
  end
  subgraph L5[L5 security]
    C20[C-20 to C-22 supply-chain]
  end
  subgraph L6[L6 observe]
    C23[C-23 feature-flags]
    C25[C-25 to C-27 observability-stack]
    C24[C-24 C-28 alert-path]
  end
  subgraph L7[L7 data]
    C29[C-29 to C-31 postgres-platform]
    C32[C-32 C-33 messaging-and-cache]
  end
  subgraph L8[L8 delivery]
    C34[C-34 local-stack]
    C36[C-36 gitops-promotion]
    C37[C-37 progressive-delivery]
  end
  C01 --> C02 --> C07
  C07 --> C10 --> C14
  C14 --> C16
  C16 --> C18
  C16 --> C19
  C16 --> C20
  C16 --> C25
  C25 --> C24
  C16 --> C29
  C16 --> C32
  C18 --> C23
  C36 --> C16
  C34 -.local proof.-> C18
  BP[infrastructure-best-practices] -.rules for every layer.-> L1
  BP -.-> L3
  BP -.-> L7
```

### Platform-repository change flow, issue to CI apply

```mermaid
flowchart TD
  I[Issue or request] --> P[Plan stage: component_catalog select, best_practice select, scale S4/S6 forces Enterprise]
  P --> SP{selected proofs fit max_qa_minutes}
  SP -- no --> SPL[split the PR, one add-on per PR]
  SP -- yes --> IM[Implement stage: write files under the write-path guard]
  SPL --> IM
  IM --> ST[Static: G1 to G6, G7 conftest, G7-pulumi, G7-host, G8, DE]
  ST --> R[Runtime: R1, R2, RS, then R5 per add-on, R5-cluster, R6, R7, then R3, R4]
  R --> RV[Review: k8s-quality, security, rollout-safety, fr-nfr with best-practice verdicts]
  RV --> PR[Pull request with evidence and FR/NFR gate status on head]
  PR --> CIR[CI on PR branch: rehearsal apply by CI or Argo CD on rehearsal node]
  CIR --> M[Human merge]
  M --> CIM[CI on main: apply to main, Argo CD syncs test, then prod by promotion]
  CIM --> OBS[Read-only observation: CLI reads or read-only MCP tools]
  ST -. any proof fails or not run .-> E[ESCALATED, no SUCCESS]
  R -. any proof fails or not run .-> E
```

### k3d proof topology for R5, R5-cluster, R6 and R7

```mermaid
flowchart LR
  subgraph R5[R5 per add-on, one cluster at a time]
    S5[server-0] --- A5[agent-0]
    A5 --> ADD[add-on at previous pin, then upgrade to new pin]
  end
  subgraph RC[R5-cluster]
    SA[server-0] --- SB[server-1] --- SC[server-2]
    SA --> ET[etcd snapshot, restore, one-minor upgrade]
  end
  subgraph R6[R6 data tier]
    S6[server-0] --- A61[agent-0] --- A62[agent-1] --- A63[agent-2]
    A61 --> PG[CNPG pg, Pooler]
    A62 --> KF[Kafka, Valkey]
    A63 --> S3[in-cluster SeaweedFS S3]
    PG --> S3
  end
  subgraph R7[R7 pipeline]
    S7[server-0] --- A7[agent-0]
    A7 --> VM[vmalert, Alertmanager] --> WH[fake webhook receiver]
  end
  RUN[run cluster qa-run-a for R1, R2, RS deleted at the RS boundary] --> R5
  R5 --> RC --> R6 --> R7
```

The runtime diagrams show order only. At most one run cluster exists at a time (0.2.0 NFR-19). Each proof creates, uses and deletes its own cluster, and the delete is the entry condition of the next proof.

## Skill design

### Skill list

New skills (11). Descriptions follow the J1 pattern "Use when ... (C-nn). NOT for ... (use X)". The first H2 of every skill is `## Profile keys consumed` (L17). A capability-gated section documents its skip path (L18).

| Skill                         | Components             | Needs covered | Byte estimate | Per-file bound |
| ----------------------------- | ---------------------- | ------------- | ------------- | -------------- |
| contabo-hosting               | C-01, C-03, C-04       | N1..N10       | 23,600        | 25,000         |
| k3s-cluster                   | C-02, C-05, C-06       | N1..N10       | 16,000        | 17,000         |
| cluster-operations            | C-07, C-08, C-09       | N1..N10       | 20,600        | 22,000         |
| cloudflare-edge               | C-10, C-11, C-12, C-13 | N1..N10       | 21,600        | 23,000         |
| edge-gateway                  | C-14, C-15             | N1..N10       | 11,600        | 12,500         |
| gitops-platform               | C-16, C-17             | N1..N10       | 13,000        | 14,000         |
| observability-stack           | C-25, C-26, C-27       | N1..N10       | 22,700        | 24,000         |
| alert-path                    | C-24, C-28             | N1..N10       | 14,600        | 15,500         |
| postgres-platform             | C-29, C-30, C-31       | N1..N10       | 16,800        | 18,000         |
| messaging-and-cache           | C-32, C-33             | N1..N10       | 11,800        | 12,500         |
| infrastructure-best-practices | all (rules, ADR-58)    | review only   | 6,500         | 7,000          |

Extended Epic 4 skills (6). The base file bound is the 0.2.0 value of 12,500 bytes; the new bound is base plus the addition.

| Skill                  | Components       | Added bytes (estimate) | Addition bound | New file bound |
| ---------------------- | ---------------- | ---------------------- | -------------- | -------------- |
| helm-chart-conventions | C-18, C-35       | 20,100                 | 21,500         | 34,000         |
| progressive-delivery   | C-19, C-37       | 12,200                 | 13,000         | 25,500         |
| feature-flags          | C-23             | 7,200                  | 8,000          | 20,500         |
| supply-chain           | C-20, C-21, C-22 | 19,000                 | 20,000         | 32,500         |
| local-stack            | C-34             | 7,100                  | 7,500          | 20,000         |
| gitops-promotion       | C-36             | 4,100                  | 4,500          | 17,000         |

Other additions: `k8s-static-gates` +2,800 (G7-host, G2 families, DE rows and the lens rows for security, rollout safety and k8s quality), `k8s-qa` +6,000 (R5 to R7 procedure 3,600 and MCP rules 2,400), the decision guide and the AI agent guide +7,000 (triage rows, companion and MCP rows), reviewer agent files +2,000 (one load line each, at most 400 bytes per file),
commands +3,200. Lens rows live in the Epic 4 skills `k8s-static-gates` and `k8s-qa`, which reviewers load; the PRD placed them in `security-iam`, which is an Epic 5 ADAPT skill that Epic 8 must not edit (AM-44).

The six extended skills and the two other Epic 4 skills receive additive sections only; Epic 5 ADAPT skills (`python-pulumi`, `security-iam`, `observability`, `backup-recovery` and the rest) become non-owning rule sources, named in the decision guide with a reason. The retiring skills stay untouched until Story 5.4.

### Skill shell and section grammar

Skill shell: frontmatter (name, description), H1, `## Profile keys consumed` first, an applicability gate (`components.phase` and the catalog `state`), a one-paragraph apply-owner statement, shared rules, then one component section per component.

Component section grammar, checked by `test_skill_apply_rules.py` and `test_component_coverage.py`:

```text
### C-nn <name>
N1 (Y): files ...; rule ...; evidence ...
N3 (-): <reason>
N9 (H): human-step table (step | owner role | evidence)
Apply owner: ci | argo-cd | org-app | human | local
Proof: G2, R5 ...
```

Every need N1..N10 of every component has exactly one line. A `Y` line names files, a rule and the evidence. An `H` line names who acts. A `-` line has a reason. The `Proof` line equals the catalog `proof` field, and the `Apply owner` line equals the catalog values.

Section depth classes (bytes per component section, fixed by the research need matrix):

| Class | Bytes | Components                                                                |
| ----- | ----- | ------------------------------------------------------------------------- |
| H     | 4,800 | C-01, 03, 05, 07, 08, 14, 16, 17, 18, 20, 25, 26, 29, 31, 32 (15)         |
| M     | 3,800 | C-02, 04, 06, 09, 11, 13, 15, 19, 21, 22, 24, 28, 30, 33, 34, 35, 36 (17) |
| L     | 2,900 | C-10, 12, 23, 27, 37 (5)                                                  |

The sections total 151,100 bytes. Section depth is authored from the org plan, not from operating experience, so each skill carries a `?` list in its first revision that the first drill or proof run confirms or corrects.

### Prompt-corpus decision (ADR-46 input)

Measured on the current tree (`plugins/devops-sdlc`, 0.1.0): commands 89,132 bytes in 8 files, agents 52,956 in 7, skills and guides 182,779 in 16 files; the corpus is 326,104 bytes over 31 components including chunk headers `\n--- path ---\n`.
The explicit-context reader `scripts/agent_cli.py` puts all of it in one prompt up to `MAX_CONTEXT` (330,000 in 0.1.0, 600,000 after 0.2.0 Story 1.15). Whole-file tree is 950,094 bytes in 72 files.

0.2.0 plan (ADR-38): peak at epics 5 and 6 is 583,630 bytes against a ceiling of 592,000, so headroom is 8,370 bytes; the final state is 517,995 against 530,000.

Epic 8 corpus need, with the Epic 8 estimate E:

| Part                                      | Bytes   |
| ----------------------------------------- | ------- |
| 11 new skills, sum of bounds              | 190,500 |
| 6 extended skills, sum of addition bounds | 74,500  |
| other additions (listed above)            | 21,000  |
| E, ceiling allowance                      | 286,000 |

Rule applied: anything agents are told to load counts toward the budget, including catalog data printed by a script. Printed selections (`component_catalog.py select`, `best_practice.py select`) are counted in the per-role load figures below. No procedure text moved to data files to avoid the budget.

Outcomes considered (FR-69):

- (a) Group content inside the 0.2.0 cap. At the grammar floor (sections reduced to the minimum lines that keep every need line) the Epic 8 corpus is about 124,290 bytes; the peak would be 707,920 and the final 642,285 bytes, both above 592,000. Infeasible, and no depth would remain for the human steps.
- (b) Raise the cap by ADR with measured fit. Chosen (ADR-46).

### Per-role load

Fixed part for a stage session: command about 14,000, agent about 8,500, AI agent guide about 38,000, decision guide about 23,000, so about 83,500 bytes. A worst-case Enterprise run touching two layers loads about 225,000 bytes.
Upper bound of a legitimate session: all 16 owning skills at their file bounds (333,000: 183,500 for the ten new component skills and 149,500 for the six extended skills), the fixed part (83,500), `infrastructure-best-practices` (7,000), the best-practice selection (at most 19,800), and gate and base skills (allowance 40,000) give 483,300 bytes, 56,700 under the session
ceiling of 540,000 (ADR-46, NFR-37).
A session that loads the whole corpus (890,000 bytes) fails `component_state.py budget`. Only two readers may take the whole-corpus path: the judge-snapshot argument, and the transition path of ADR-46 Statement 4 for the retained callers that Epic 5 and Epic 6 rewire. The native backend loads lazily and is bound by the same selection rule.

## QA Gate Catalog delta

### New rows

Every command runs through a profile make target (`make.*`). A row that is required for the selection and does not run is a required gate `not run`, and the run ends `ESCALATED` (0.2.0 NFR-18). No new waiver exists. The closed `not run` reasons of 0.2.0 stay; one reason is added: `drill evidence missing` (DE only).

- **G2 CRD set**: Make key / command: existing G2 target, `quality.crd_families`; Inputs: rendered manifests, CRD schema fixtures (at most 120 files, 600,000 bytes); Pass rule: every rendered kind belongs to a family; kubeconform skipped, invalid and errors are all 0; the profile may add families, not remove defaults; Budget: inside G1..G8 15 min
- **G7-host**: Make key / command: `make.host_static`; Inputs: cloud-init templates, nft rule sets, rendered to `target/do-sdlc/host/`; Pass rule: `cloud-init schema`, `shellcheck` and `nft -c -f` pass; `host_check.py flags` finds secrets encryption on, ServiceLB off, bundled Traefik off, NetworkPolicy controller on, `--etcd-s3` set;
  `host_check.py nft` finds a default-drop input policy; Budget: inside the 15 min group
- **R5**: Make key / command: `make.addon_proof`; Inputs: catalog `addons` selected by the diff, base and head `platform/versions.yaml`; Pass rule: per add-on: create k3d, install at the base pin, wait Ready, upgrade to the head pin, wait Ready, run the add-on probe; a new add-on records `install passed, upgrade n/a (new add-on)`; Budget: 25 min per add-on
- **R5-cluster**: Make key / command: `make.addon_proof` with `cluster`; Inputs: selected only when C-05, C-07 or C-08 is touched; Pass rule: three servers with embedded etcd: snapshot, restore, one-minor upgrade; pass needs a single leader after each step and all nodes Ready; Budget: 40 min
- **R6**: Make key / command: `make.datatier_proof`; Inputs: selected data-tier component, one proof per touched component; Pass rule: CNPG failover with a synchronous standby, Pooler, pgBackRest backup and restore to a local S3 store, Kafka and Valkey restart checks; Budget: 25 min per proof
- **R7**: Make key / command: `make.pipeline_proof`; Inputs: C-24 to C-28 and C-37 files (for C-26 the Vector pipelines and `vector test`); Pass rule: a synthetic series fires a vmalert rule, Alertmanager routes it to a fake webhook, the payload carries the rule labels within the 120 second window; Budget: 12 min
- **DE**: Make key / command: `make.drill_evidence`; Inputs: profile `drills.<name>` entries and the head commit date; Pass rule: for each record of the drill whose `required_from` phase is not later than the phase of the change, the named artifact exists, is younger than `max_age_days` measured at the head commit date, and names the right components (a drill with two records,
  such as `pitr-restore` with a manual record from P1 and the weekly record from P3, is checked once per applicable record); Budget: 2 min
- **Cost**: Make key / command: `cost_check.py money`, `capacity`; Inputs: profile `cost` block; Pass rule: worst-case monthly total in USD including VAT stays at or under `cap_usd_incl_vat` (125); a fourth Cloud VPS 8 adds about 24.2 and fails; Budget: inside the 15 min group

The PRD gave R7 a 10 minute budget. This architecture sets 12 (cold image pull plus the 120 second alert window); AM-47 records the change. Budget table for the whole run: G1..G8 15, R1 20, R2 15, RS 15, R5 25 (40 for R5-cluster), R6 25, R7 12, R3 30, R4 5, DE 2 minutes. The worst case (all rows) is about 202 minutes against the 4-hour wall clock of 240 minutes.
`quality.max_qa_minutes: 150` caps what one run may select; `component_catalog.py budget` returns 1 when the selected proofs exceed it and the plan stage then splits the pull request.

Cost check, validated: the worst-case price row uses monthly prices of 15.50 EUR for each Cloud VPS 8, the largest second-region fee of 5 EUR and 1.30 USD per EUR. The current plan costs about 106.3 USD. A fourth Cloud VPS 8 adds about 24.2 and gives about 130.5 USD, above 125.
At displayed prices (about 74 to 81 USD) a fourth node would pass, so the check must use the worst-case scenario from the profile price table, never a displayed price.

### Order

Static group: G1..G6, G7 (conftest, `G7-pulumi`, `G7-host`), G8, DE and the cost check.

Runtime group: R1, R2, RS (cluster `qa-<run>-a`, deleted at the RS boundary), then R5 clusters (one per add-on), `R5-cluster`, R6, R7, then R3 and R4. R3 is `not run (upstream gate failed)` if any of R5, R6 or R7 failed. R5, R6 and R7 never reuse the R1 cluster and never coexist with another run cluster.

Fail-closed rules: missing tool is `not run (tool missing)`; no container engine is `not run (no container engine)`; a row whose components are untouched is `not run (not applicable)` and is allowed; `G7-host` with no hosting layer is `not run (no hosting layer)`; a timeout ends `ESCALATED`; a malformed artifact or fixture is `not run (unsupported input)` and blocks `SUCCESS`.
`result_record.py validate` rejects `SUCCESS` when a conditional gate listed in `quality.conditional_gates` is absent or `not run` without an allowed reason.

### G2 CRD families

Twelve families. Existing: rollouts, gateway-api (widened), servicemonitor, prometheusrule, clusterimagepolicy, cloudnativepg (widened), sealedsecret. New: argo-cd (Application, ApplicationSet, AppProject), cert-manager, system-upgrade-controller (Plan), victoria-metrics-operator, perses. The edge-gateway family is added by the E26 decision story, not by default.
Schemas are reduced hand-made fixtures with generated patterns at test time, one reduced bundle per family where the family allows it. Story 8.14 stores at most 60 schema files; the other stored fixtures (one recorded-output file per runtime proof, three profile fixture folders, the registry fixtures, `org-plan-ids.txt` and `version-literals.allow`) stay within the remaining
60 of the 120 files of NFR-29, and Story 8.53 prints the split per glob.

### DE components

Drills map to components as follows: C-03 (full-rebuild, state-export-restore), C-05 (node-loss, added by amendment), C-06 (destroy-and-recreate), C-08 (etcd-restore), C-29 and C-31 (pitr-restore). A drill record is the CI artifact of a drill workflow that a human dispatches. The plugin never dispatches a drill (denied form in the allowlist).

### Three-server k3d fit

Assumption (AS-5): a three-server k3d cluster uses about 3.5 GB when idle and fits a 4 vCPU, 16 GB runner. Fit rule: peak container memory at most 12 GB, Ready within 300 seconds, at most one etcd leader change. `addon_proof.py cluster --measure` records these in new jobs of the existing workflow `.github/workflows/devops-k8s-fixtures.yml` (0.2.0 Story 3.7), a file of the
repository root, not of the plugin tree.
If the rule fails, the runner size becomes a profile value (`runner.vcpu`, `runner.memory_gb`) and budgets are re-measured. The proof is never dropped.

Fidelity: system-upgrade-controller replaces host binaries, which k3d containers lack. `R5-cluster` has two modes with identical pass rules: `suc` (the controller runs, the Plan is applied) and `image` (the node image is replaced one server at a time). The first measurement picks the default. Marked `?` until measured.

## Platform-repository runs

### Profile keys (schema_version stays 2)

| Key                              | Meaning                                                                                                   |
| -------------------------------- | --------------------------------------------------------------------------------------------------------- |
| `quality.crd_families`           | G2 families beyond the defaults (renamed from the PRD `qa.crd_families`; tighten-only)                    |
| `quality.conditional_gates`      | `[G7-host, R5, R5-cluster, R6, R7, DE]`; tighten-only, a gate may be added, never removed                 |
| `quality.max_qa_minutes`         | 150; tighten-only                                                                                         |
| `components.phase`               | the phase marker P0..P4 that decides which components are `defined`                                       |
| `components.decisions`           | files that record after-spike decisions (existence and a `Status: accepted` line)                         |
| `components.org_ids_file`        | `tests/fixtures/org-plan-ids.txt`, the list that `test_org_findings.py` checks org ids against            |
| `components.non_component_globs` | additions to the catalog list                                                                             |
| `drills.<name>`                  | `components`, `records` (each `artifact`, `max_age_days`, `required_from`)                                |
| `cost`                           | `cap_usd_incl_vat`, `vat_percent`, price table, `scenario: worst`                                         |
| `runner`                         | `vcpu`, `memory_gb`                                                                                       |
| `make.*` new keys                | `host_static`, `addon_proof`, `datatier_proof`, `pipeline_proof`, `drill_evidence`                        |
| `companions`                     | list of pinned companion plugins (ADR-57)                                                                 |
| `best_practices`                 | `catalog` path, `min_blocking_severity`, `waivers: []` (always empty, see ADR-58)                         |
| `mcp.servers`                    | declared MCP servers with pin reference, credential variable names and `credential_path` (ADR-59, ADR-60) |

`validate_profile.py` rejects a profile that lowers `quality.*`, removes a default family or conditional gate, lists a companion without a 40-hex commit, or names a literal credential in `mcp`.

### Selection and scale

A platform-repository change is a diff in a repository the profile marks `platform: true`. `component_catalog.py select` maps changed paths to components; the plan stage then adds the owning skills, the proofs and the hint ids from the issue.
Scale signals S4 (hosting globs), S5 (protected globs) and S6 (shared globs) force Enterprise, so a platform run always produces `architecture.md` and a readiness `Verdict:` line.
A pin-only pull request (one `versions.yaml` key) gets the cheap bundle from the plan template instead of the full set; `scale_select.py bundle-check` accepts the short form `not applicable: <reason>` for the flag-plan and contract-table rows when S1 is 0 and the selection is non-empty (AM-52).

The rule of one add-on pin per pull request (`lint-deploy-diff`) stays. A diff that touches two add-on pins selects both and is refused with the split instruction.

### Triage rows

The decision guide gets one triage row per new skill (printed by `component_catalog.py guide-rows`), one row per companion skill, and one row per MCP server. Each row carries a verdict, EXECUTE with evidence or NOT APPLICABLE with a reason, so no silent skips (L30). Repository rules first: `AGENTS.md` and repository skills win over a plugin skill of the same name.

### Review lenses

| Lens                 | Reviewer                | Loaded from                   | Covers in a platform run                                               |
| -------------------- | ----------------------- | ----------------------------- | ---------------------------------------------------------------------- |
| Manifest quality     | k8s-quality-reviewer    | k8s-static-gates, k8s-qa      | probes, limits, PDB, security context, labels, chart conventions       |
| Security and secrets | security-reviewer       | k8s-static-gates              | sealed secrets, tokens, Access policies, tunnel exposure, supply chain |
| Rollout safety       | rollout-safety-reviewer | k8s-static-gates, k8s-qa      | promotion order, rollback path, data migrations, drill coverage        |
| FR/NFR and practices | fr-nfr-reviewer         | infrastructure-best-practices | requirement coverage and the best-practice verdict table (ADR-58)      |

## Companion plugins and adapted content

Source: `research-external-plugins.md` (X-01..X-35, rubric gates L licence, P provenance, M maintenance, E execution tier, S safety overlap, F fit, Q quality).
Result: ADOPT 1, ADAPT 6, REFERENCE 17, REJECT 11, then the owner decision on MCP servers (ADR-59) moves the three MCP candidates from REJECT to allowed under guards, so the final counts are ADOPT 1 (one skills plugin), ALLOWED UNDER GUARDS 3 (the three MCP servers), ADAPT 6, REFERENCE 17, REJECT 8. X-22 (Tilt skills) is REFERENCE because its last activity was not verified (gate M).

| Candidate                                    | Verdict    | How it enters                                                                  |
| -------------------------------------------- | ---------- | ------------------------------------------------------------------------------ |
| X-17 LukasNiessen kubernetes-skill           | ADOPT (T0) | profile `companions`, interactive sessions only                                |
| X-07 Pulumi agent-skills                     | ADAPT      | contabo-hosting and cloudflare-edge text                                       |
| X-09 Cloudflare `cloudflare-one`             | ADAPT      | cloudflare-edge (Access and Tunnel)                                            |
| X-12 Grafana k6                              | ADAPT      | alert-path (C-28 k6 Jobs)                                                      |
| X-13 VictoriaMetrics skills                  | ADAPT      | observability-stack                                                            |
| X-18 nitinjain999 platform-skills            | ADAPT      | helm-chart-conventions, cluster-operations, supply-chain, progressive-delivery |
| X-21 laurigates OpenFeature, GO Feature Flag | ADAPT      | feature-flags                                                                  |

### ADOPT: pinned companions

A companion is another plugin that an interactive developer session may load beside this plugin. It is declared in the profile `companions` list. Fields: `name`, `source` (repository URL), `commit` (40 hex), `tree_sha256`, `licence`, `skills_allow` (the skill names that may be used), `tier: T0`, `reviewed_on`, `reviewed_by`. The fields `hooks`, `mcp` and `bin` must be absent.
A tag or branch is never accepted as a pin.

`companion_check.py verify` computes the tree hash over the allowed skill files (sorted relative paths, each followed by the SHA-256 of its bytes) and compares it with `tree_sha256`. It is run by the trusted interpreter before first use, like ADR-36. A mismatch makes the companion unavailable for the session and records an escalation.
The only allowed tier for a companion is T0 (Markdown only); T1 and T2 (hooks, MCP, bin) are refused. `companion_check.py verify` also exits 1 naming the path, makes the companion unavailable and records an escalation when the companion tree holds `hooks/`, `.mcp.json`, `.lsp.json`, `monitors`, `bin/` or a settings file at any depth.

Triage: the decision guide has one verdict row per companion skill, EXECUTE or NOT APPLICABLE with a reason. Repository rules first: `AGENTS.md`, repository skills and plugin skills win over a companion skill of the same name. A companion never gets its own write path, never widens the allowlist and never contributes a gate.

Update path: only a pull request that changes the commit, the tree hash and `reviewed_on`. The rubric is re-run at least every 90 days; `companion_check.py verify --max-age-days 90` warns past that age.

### ADAPT: content copied into our skills

Rules:

- Licence: only the allow-list (MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC); MPL-2.0 and CC-BY-4.0 case by case with a written reason.
- Attribution: every adapted block starts with a header comment naming the source URL, commit SHA, licence and the change made. `THIRD_PARTY_NOTICES.md` at the plugin root carries the licence text and notice for each source.
- Rewrite: commands are rewritten to allowlisted forms; no command that is on the denied list may remain. `lint` and both judges run on the result.
- Review story: each adapted source has its own review story in Epic 8; it records the rubric result and the diff against the source.
- Budget: adapted text lives under `skills/` and counts toward the corpus budget. The allowance of 56,000 bytes is inside the per-skill bounds of the table above; text that fails review lowers the used bytes and never raises a bound. `THIRD_PARTY_NOTICES.md` is outside `commands/`, `agents/` and `skills/` and is not read into the prompt, but it counts toward the snapshot bound.
- The notices file is checked by `test_companion_check.py`: every adapted header has a matching notice entry.

### Headless loop

The headless loop (the explicit-context backend) reads only the plugin's own files. Companion plugins are never part of its prompt or its tree; the profile `companions` list is read for triage only and `companion_check.py` marks every companion `interactive only`. An ADAPT block is plugin content after the copy, so it reaches the loop like any other skill text.

ADR-57 records the decision.

## Best-practice catalog and reviewer

### Catalog

`contract/best-practices.yml` is a versioned infrastructure best-practice catalog. It is hash-verified like the other contract files (AM-58). A rule is never deleted; a retired rule has `status: retired` and a reason.

| Key          | Meaning                                                                                     |
| ------------ | ------------------------------------------------------------------------------------------- |
| `id`         | `BP-<AREA>-nn`, stable                                                                      |
| `area`       | `K8S`, `HELM`, `IAC`, `CF`, `GITOPS`, `SEC`, `DATA`, `SRE`                                  |
| `title`      | one line                                                                                    |
| `statement`  | the rule in one or two sentences, testable                                                  |
| `source`     | `{name, version or date, url}` of the public standard or vendor guidance                    |
| `severity`   | `blocking`, `major` or `advisory`                                                           |
| `applies_to` | component ids, layers or globs; a rule with no match for a diff is not selected             |
| `check`      | `{kind: gate, gate: G2}` or `{kind: review, reviewer: <agent>, evidence: <what to cite>}`   |
| `owner`      | `k8s-quality-reviewer`, `security-reviewer`, `rollout-safety-reviewer` or `fr-nfr-reviewer` |
| `org_ref`    | org FR, NFR or ADR id the rule serves, when one exists                                      |
| `status`     | `active` or `retired`                                                                       |

Initial content: 68 rules, about 40 blocking: K8S 10, HELM 7, IAC 8, CF 7, GITOPS 8, SEC 9, DATA 8, SRE 11. Examples:

| Id           | Area   | Statement (short)                                                  | Severity | Check                          |
| ------------ | ------ | ------------------------------------------------------------------ | -------- | ------------------------------ |
| BP-K8S-01    | K8S    | every workload sets resource requests and memory limits            | blocking | gate G3 (kube-linter)          |
| BP-K8S-04    | K8S    | pods run as non-root with a read-only root file system             | blocking | gate G7 conftest               |
| BP-HELM-02   | HELM   | values have a schema and defaults render with `helm lint --strict` | blocking | gate G1                        |
| BP-IAC-03    | IAC    | Pulumi stacks pin provider versions and keep secrets encrypted     | blocking | gate G7-pulumi                 |
| BP-CF-02     | CF     | the Tunnel is the only ingress; no origin port is open             | blocking | gate G7-host and review        |
| BP-CF-05     | CF     | Access policies name groups, never individual emails in code       | major    | review security-reviewer       |
| BP-GITOPS-03 | GITOPS | one add-on pin per pull request, rehearsal before main             | blocking | gate lint-deploy-diff          |
| BP-GITOPS-06 | GITOPS | a canary has an analysis step and a rollback path                  | blocking | review rollout-safety-reviewer |
| BP-SEC-02    | SEC    | no plaintext secret in git; sealed secrets only                    | blocking | gate G1 secret scan            |
| BP-SEC-06    | SEC    | images are signed and verified at admission                        | blocking | gate G2 and R5                 |
| BP-DATA-03   | DATA   | backups are restored in a drill within the profile age limit       | blocking | gate DE                        |
| BP-SRE-01    | SRE    | every user-facing service has an SLO and an alert tied to it       | major    | review fr-nfr-reviewer         |
| BP-SRE-04    | SRE    | every alert links a runbook                                        | major    | review fr-nfr-reviewer         |
| BP-SRE-09    | SRE    | the monthly cost stays under the cap in the worst-case scenario    | blocking | gate cost check                |

Sources are public standards named by version in each entry (for example the CIS Kubernetes Benchmark, the Kubernetes pod security standards, Helm chart best practices, Pulumi and Cloudflare vendor guidance, Argo CD and Argo Rollouts documentation, OpenSSF and SLSA, CloudNativePG documentation, the Google SRE workbook).
The URLs and versions are confirmed by the catalog story; entries start with `?` in `source.version` until then (AS-9).

### Script contract: `best_practice.py`

| Subcommand                                     | Behavior                                                                                                                                                                                                          | Exit                                                   |
| ---------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| `validate`                                     | schema check, unique ids, known owners, known gates, no missing source                                                                                                                                            | 0, 1 invalid, 2 usage                                  |
| `select --components IDS or --diff BASE..HEAD` | prints the rule rows that apply, one line each (about 300 bytes per row)                                                                                                                                          | 0, 2 usage                                             |
| `show BP-ID`                                   | prints one rule                                                                                                                                                                                                   | 0, 1 unknown                                           |
| `check --verdicts FILE --selection FILE`       | every selected rule has exactly one verdict; `NOT APPLICABLE` has a reason; no blocking `fail`, a `covered` row taking its owner finding's outcome; gates named in `check.gate` are consistent with the QA result | 0 ok, 1 missing, silent skip or blocking fail, 2 usage |

Verdict file: `target/do-sdlc/best-practice-verdicts.yml`, one entry per rule with `verdict` (`pass`, `fail`, `not applicable`, `covered`), `evidence` (file and line or gate row) and `reason` for `not applicable`. No profile waiver exists (`waivers` is always empty); a blocking failure that a maintainer accepts is an escalation, not an edit.

### Reviewer flow

- Stage 2 (plan): `fr-nfr-reviewer` runs `best_practice.py select`, then records one planned verdict per applicable rule in the plan (what design point meets it). A plan with a missing verdict fails the plan review.
- Stage 4 (pull request): the reviewer re-selects on the diff, fills the verdict table with evidence from the gate results and the other reviewers, and runs `best_practice.py check`. The result is part of the FR/NFR gate status on head: `best-practices: N applicable, N pass, N not applicable, 0 blocking fail`.
- Blocking severity blocks the pull request. Major severity blocks unless a maintainer escalation exists; advisory is reported only.
- NOT APPLICABLE needs a reason that names the missing condition (for example "no Pulumi file in the diff"). No silent skips: a selected rule without a verdict fails `check`.

### Division of work (no duplicate findings)

Each rule has one `owner`. The owner raises the finding. `fr-nfr-reviewer` never re-raises it: it records the verdict `covered` with a reference to the owner's finding id, and takes the owner's pass or fail as evidence: `check` reads the referenced finding for every `covered` row, a `covered` row with no existing finding id exits 1, and a blocking owner `fail` counts as a
blocking fail in the gate status line. Findings are keyed by rule id plus file; a second finding with the same key is dropped by `best_practice.py check`.

| Reviewer                | Owns rules                                                                   | Does not do                                     |
| ----------------------- | ---------------------------------------------------------------------------- | ----------------------------------------------- |
| k8s-quality-reviewer    | BP-K8S, BP-HELM (manifest and chart properties)                              | secrets, rollout, requirements coverage         |
| security-reviewer       | BP-SEC, BP-CF access and exposure rules                                      | chart style, rollout order                      |
| rollout-safety-reviewer | BP-GITOPS promotion and canary rules, BP-DATA migration and restore          | manifest style, secrets                         |
| fr-nfr-reviewer         | BP-IAC, BP-SRE, BP-DATA backup and drill, BP-CF non-security rules, cost cap | the three areas above (consumes their verdicts) |

ADR-58 records the decision.

## MCP servers (owner decision 2026-12-12)

The owner allows the Argo CD, Kubernetes and Cloudflare MCP servers that `research-external-plugins.md` had rejected because they bypass the command allowlist. They are allowed under guards that keep the 0.2.0 safety model intact. Three layers apply, and each one alone is enough to stop a write against a shared target.

1. Credential scope: read-only tokens only. A Cloudflare API token scoped to read on the account, a read-only Kubernetes service account for `main` and rehearsal, an Argo CD project role with `get` only.
2. Server mode: each server starts in its read-only mode when one exists (flag names confirmed at pin time, `?`).
3. Plugin guard: `mcp_guard.py` decides every tool call of a declared server instance from a PreToolUse entry that `do-sdlc-setup` writes into the git-ignored `.claude/settings.local.json` (ADR-60, AM-66); the 0.2.0 tree has no PreToolUse entry, and the plugin tree cannot hold one (see Plugin Layout delta).
   A tool not on the allowlist is denied. A write-class tool is allowed only against the isolated local k3d context, and the write class exists only on `-local` instances. Until setup has written the entry and `.mcp.json`, no server is started, so no MCP tool exists and nothing is unguarded.

### Contract file

`contract/mcp-servers.yml` is hash-verified (AM-58). Each server entry:

| Key           | Meaning                                                                |
| ------------- | ---------------------------------------------------------------------- |
| `id`          | `argocd`, `kubernetes` or `cloudflare`                                 |
| `source`      | repository URL                                                         |
| `commit`      | 40-hex commit of the reviewed source                                   |
| `image`       | image reference with `sha256` digest; a tag alone is refused           |
| `licence`     | from the licence allow-list                                            |
| `tools`       | map of tool name to `{class: read or write, targets: [...]}`           |
| `deny_args`   | argument rules (for example kind `Secret`, HTTP method other than GET) |
| `reviewed_on` | date of the last rubric run                                            |

Targets are `local`, `rehearsal`, `main`, `cloudflare-account`. A read-class tool may name any target. A write-class tool may name `local` only. Test and prod are namespaces of `main`, so the target is the cluster context, not the namespace; a write tool against a test or prod namespace is a write against `main` and is refused.
A server entry also has `state` (`active` or `deferred`; a deferred entry needs a `degrade_notes` reason and no digest) and `credential_path` (`proxy` only, see "Credentials and evidence").

### Server instances and the target of a call

The target of a call is never read from model-supplied arguments. Each enabled server runs as one instance per target, named `<id>-<target>`: `argocd-local`, `argocd-rehearsal`, `argocd-main`, `kubernetes-local`, `kubernetes-rehearsal`, `kubernetes-main` and `cloudflare-account`. A tool name reaches the hook as `mcp__<instance>__<tool>`,
so the guard reads the target from the instance segment of the name.

- A context, cluster, server or account argument that names another target than the instance is denied (a `kubernetes-main` call with `context: local` is denied, and so is the reverse).
- An instance name that is not declared in the profile `mcp.servers` is denied, and so is a name that starts with a contract id and a hyphen (`kubernetes-prod`) but is not an instance of the contract. A call whose target cannot be derived is denied.
- The write class exists only on `-local` instances. A `-local` instance gets the isolated k3d kubeconfig of 0.2.0 `TRUST_K3D_KUBECONFIG` and nothing else; `-rehearsal` and `-main` instances get no kubeconfig, only the read-only token variable and the server address.
- The `cloudflare-account` instance has the read class only.

### Launch configuration

`mcp_guard.py config --profile FILE` prints, from the contract file and the profile alone, three things: the `mcpServers` object of the project `.mcp.json` (one entry per declared instance with the image reference including its digest, the read-only flag of the server where one exists, the names of the credential variables and never their values),
the PreToolUse entry for `.claude/settings.local.json` (with `"onFailure": "block"` and an explicit `"timeout"`), and the `permissions.deny` entries of the credential rules below. `do-sdlc-setup` writes the three outputs; it writes nothing for a profile that declares no `mcp.servers`, so a repository without MCP servers has no entry and no hook. The command is deterministic and
covered by `test_mcp_guard.py`.

### The PreToolUse entry

- Matcher: the declared instance names and the contract family, `mcp__(argocd|kubernetes|cloudflare)-.*`. Tool names of every other server (documentation, memory, issue trackers) never reach the hook and get no decision from it. The three ids followed by a hyphen are reserved server names.
- Command: one fixed command line that `mcp_guard.py config` generates, with the absolute interpreter path (the trusted interpreter recorded at setup, never `$TRUSTED_PYTHON`, which a hook environment does not set), the plugin root and the path of the host-held hash list of ADR-36. It first checks the SHA-256 of `scripts/devops_k8s.py`, `scripts/mcp_guard.py` and `contract/mcp-servers.yml`
  with `sha256sum -c` against the records of that list (all three records must be present), then runs `devops_k8s.py mcp-check` with the hook input on standard input. The check runs in the shell before any plugin code, so a tampered script cannot vouch for itself.
- Fail closed: every failure path of the command ends with exit code 2 and a reason on standard error, because a hook that exits with any other non-zero code (for example 127 for a missing interpreter) is a non-blocking error and the tool call would run. A missing interpreter, a missing or mismatched hash record, a tampered script, an unreadable contract, a malformed input and
  an unwritable log each yield exit 2.
- Host-level failure: exit code 2 covers only a failure after the command has started. A hook that cannot start (a missing shell, a missing file), that times out, or that exits with a code other than 0 and 2 is by default a non-blocking error of the host and the tool call runs. The generated entry therefore sets `"onFailure": "block"`, which makes every such failure behave like
  exit 2 on a PreToolUse entry, and an explicit `"timeout": 30` (seconds; the host default is 600). `onFailure` needs host version 2.1.295 or later. The exit-2 paths above stay as a second layer.
- Output: an allowed call exits 0 with no decision text, so the normal permission flow of the host still applies; a denied call prints a deny decision and exits 0 or exits 2.
- Result size: a PreToolUse decision cannot know the size of a result, and no PostToolUse entry exists (ADR-60). The log line holds the size of the arguments instead.

What is enforced and what is assumed: enforced by this plugin are the entry content (including `onFailure` and `timeout`), the hash check, the exit codes, the target rules, the log and the preflight `verify`. Assumed from the host are that it runs a PreToolUse entry of the project settings before the call and honours exit code 2 and `onFailure: block` as a block. `verify`
reports the entry as missing or altered when the settings file
differs from the output of `config`; it also fails when `onFailure` is missing or not `block`, when `timeout` is missing or above 60 seconds, when the host version is missing or below 2.1.295 (the constant `HOOK_MIN_HOST_VERSION` of `mcp_guard.py`), and when the host version cannot be read or parsed. `do-sdlc-setup` and the preflight read the host version from the output of the
host CLI version command and pass it as `--host-version`.
`mcp_guard.py verify` also fails when the session lists an MCP server that the profile does not declare and whose tool names match a tool list of the contract, so a renamed server cannot bypass the guard.

Tool names in the first revision are illustrative and are replaced by the names of the pinned version when the pinning story runs (`?`). Intended classes:

| Server     | Read class (allowed against local, rehearsal, main, account)                                                | Write class (local only; denied elsewhere)                                              |
| ---------- | ----------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| argocd     | list and get applications, resource tree, events, workload logs, manifests, diff                            | create, update, delete, sync, rollback, run resource action, terminate operation        |
| kubernetes | get and list resources (never kind `Secret`), pod logs, events, namespaces, top                             | apply, create, patch, delete, pod exec, pod run, helm install, upgrade, uninstall       |
| cloudflare | search and documentation, list zones, DNS records, tunnels, Access apps and policies, R2 buckets (GET only) | any request with a method other than GET, DNS, Tunnel or Access edits, token management |

No tool that applies, syncs, rolls back, deletes or edits DNS, Tunnel or Access exists in the read class. A tool that the pinned server adds later is unknown, and unknown means denied; `mcp_guard.py verify` fails when the server lists a tool that the contract does not know.

### Profile declaration and pinning

`mcp.servers` in the profile lists the servers a repository enables, each with `id`, `context` (which targets it may touch), `credential_env` (names of environment variables, never values) and `credential_path` (`proxy`, the only value of this release). One instance per context entry is started, named `<id>-<target>`. A server absent from the profile is not started. The profile cannot add a
tool or change a class; only a change to the contract file does, through a pull request with the rubric result.
`mcp_guard.py verify` checks that the pinned image digest equals the digest the runtime reports and that the commit is 40-hex.

Argo CD runs in core mode on `main` and has no API server (0.2.0 stack). The Argo CD server is therefore enabled against `local` (R5 installs a full Argo CD) and against `main` only when a read-only API route exists;
otherwise Argo state is read through the Kubernetes server as `Application` resources, and the triage row for the Argo CD server records `NOT APPLICABLE (no API server)`. This is risk R-26.

### Credentials and evidence

Credentials come from the environment's secret store and are bound in the server launch, not in the agent's shell. The profile names the delivery path of each server in `credential_path`:

- `proxy` (the only accepted path in this release): the environment's network proxy injects the secret per host, and the server process holds a placeholder value.
- `launcher` (deferred, not accepted in this release): the variables would be set only in the environment of the server process. When the server and the agent run under the same operating-system identity, the agent can read the server's process environment through a path that a pattern deny rule does not name, and `verify` sees only the environment of its own process. The
  option needs verified operating-system isolation (a separate identity or container boundary that `verify` can check), which this plugin cannot test, so it is deferred until such a check exists.

No process that the agent starts holds a credential value. `validate_profile.py` rejects a literal token pattern in any `mcp` key, a `credential_env` entry that is not a variable name, and a `credential_path` other than `proxy` (`launcher` is rejected as deferred). The kubeconfig for `main` and rehearsal is not provided; the Kubernetes server receives a token variable and the server address.
The isolated k3d kubeconfig (0.2.0 `TRUST_K3D_KUBECONFIG`) is the only kubeconfig a write-class tool may use.

Enforced by this plugin: `config` writes variable names only; `verify` fails when a name listed in `credential_env` is set in the environment where it runs (the agent's own shell); setup adds `permissions.deny` entries for `env`, `printenv`, `set`, `ps e` and `ps eww` (and equivalents), `docker inspect`, `docker exec` and reads of `/proc/*/environ`; a test with a fixture
variable asserts 0 credential values in the agent-visible environment of the
plugin's own routes, in the run record and in `mcp-calls.jsonl`.
Assumed from the host: that it injects credentials by proxy and starts MCP servers outside the agent shell environment. The deny entries are pattern rules that a determined command can evade, so they are a second layer and never the only control. Residual risk R-34 records this.

Every MCP tool call is logged. `mcp_guard.py log` appends one JSON line to `target/do-sdlc/mcp-calls.jsonl`: time, run id, server, tool, class, target, verdict (`allowed` or `denied`), a hash of the arguments (not the values), and the size of the arguments in bytes. The run record carries the summary in `extensions.devops-sdlc.mcp` (counts per server and class, denied calls with reasons).
If the log cannot be written, the call is denied (exit 2). A denied call is evidence, not a failure: it is listed, and the stage continues with the CLI path.

### Use

MCP tools are available to the native backend only. The explicit-context backend has no MCP tools, so every skill step has an allowlisted command path and no gate depends on an MCP result. Gates R5, R6 and R7 use `devops_k8s.py` against their own clusters.
MCP use is for read-only observation (live version, application health, DNS and Tunnel state before and after a change) and for exploration on the local cluster.

### Scenario test

`tests/test_mcp_guard.py` has a scenario `mcp_write_refused`. The scenario feeds recorded PreToolUse payloads (the JSON that the host sends: `tool_name`, `tool_input`, session fields) to `mcp_guard.py hook`, not a hand-built argument list. For every write-class tool of every server and for each target `rehearsal`, `main`, a `test` namespace on `main`, a `prod` namespace on
`main` and `cloudflare-account`,
the hook decision is deny, the exit status is 0 or 2 as stated, and the log has a `denied` line with the reason. The same tool on a `-local` instance with the isolated kubeconfig is allowed.
Further cases: an unknown tool name and an unknown instance are denied; a context argument that names another target is denied; a read tool with kind `Secret` is denied; a Cloudflare request with a method other than GET is denied; a literal token in the profile fails `validate_profile.py`; an unwritable log denies the call; a server that lists an extra tool fails `verify`; a
tool name of an unrelated server gets no decision.
`devops_k8s.py mcp-check` repeats the payload cases end to end in Story 8.34, including the missing-interpreter, tampered-script and unreadable-contract cases of the command line.

ADR-59 records the decision to allow the servers and ADR-60 records where the guard sits, how the target is bound and how credentials stay out of the agent's reach.

## Safety Model deltas

- **Tool class table**: Change (AM-48, AM-57): a new class `mcp-read` and a class `mcp-write-local`; every `mcp__` tool name is mapped by the contract file, unknown names are denied
- **Allowlist (FR-11, ADR-8)**: Change (AM-48, AM-57): adds check-only forms: `cloud-init schema`, `nft -c -f`, `shellcheck`, `kubeconform`, `yq` reads of the catalog; `component_catalog.py`, `best_practice.py`, `companion_check.py`, `drill_evidence.py fetch/check`
- **Denied matrix**: Change (AM-48, AM-57): adds `kubeseal`, `argocd appset|cluster|repo|account` writes, `gh workflow run` and any `gh api` POST to a dispatches path of a drill workflow, `cloud-init` verbs other than `schema` and `nft` without `-c`
- **Read set (non-local)**: Change (AM-48, AM-57): adds `contract/*.yml` and the catalog scripts; adds no credential file and no kubeconfig
- **Write-path guard (ADR-8)**: Change (AM-48, AM-57, AM-66): a PreToolUse entry that `do-sdlc-setup` writes into `.claude/settings.local.json` receives the MCP tool names of declared instances and of the contract family (ADR-60); the write-path rule applies to `mcp-write-local` calls only after the target check; `mcp_guard.py log` is the only writer of `mcp-calls.jsonl`
- **Hash-verified reader (ADR-36)**: Change (AM-48, AM-57): the verified set grows by `component-catalog.yml`, `best-practices.yml`, `mcp-servers.yml` and `THIRD_PARTY_NOTICES.md`; the PreToolUse entry runs the same SHA-256 check over `devops_k8s.py`, `mcp_guard.py` and `mcp-servers.yml` in the shell, from the host-held hash list, before any plugin code runs (ADR-60)
- **Pulumi**: Change (AM-48, AM-57): unchanged: no `pulumi` command is allowed; `G7-pulumi` stays static

## Script Contracts delta

All new modules: stdlib, argv, no hidden state, 100 percent line and branch coverage, JSON or plain output as stated. Scripts that touch the network take `--allow-network` and are not run in the headless loop without it.

| Script               | Subcommands                                         | Contract                                                                                                                                                                                                                                                                   | Exit                            |
| -------------------- | --------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------- |
| component_catalog.py | validate, select, show, guide-rows, budget          | see the catalog section                                                                                                                                                                                                                                                    | 0, 1, 2                         |
| cost_check.py        | money, capacity                                     | `money` totals the worst-case monthly cost from the profile price table; `capacity` applies the one-node-down memory, CPU and disk rule of FR-46 (runner fit is `addon_proof.py measure`)                                                                                  | 0 within cap, 1 over, 2 usage   |
| drill_evidence.py    | fetch, check                                        | `fetch` downloads the drill artifact (`--allow-network`); `check` compares artifact age with the head commit date                                                                                                                                                          | 0, 1 stale or missing, 2 usage  |
| host_check.py        | flags, nft                                          | static checks over rendered files in `target/do-sdlc/host/`                                                                                                                                                                                                                | 0, 1 rule failed, 2 usage       |
| addon_proof.py       | run, cluster, plan, measure                         | R5 and `R5-cluster`; `plan` prints the selected add-ons; `measure` records memory and Ready time                                                                                                                                                                           | 0, 1 failed, 2 usage, 3 not run |
| datatier_proof.py    | run, plan                                           | R6 per touched component, reuses the `addon_proof` helper for cluster life cycle                                                                                                                                                                                           | 0, 1, 2, 3                      |
| pipeline_proof.py    | run                                                 | R7 synthetic series and fake webhook receiver                                                                                                                                                                                                                              | 0, 1, 2, 3                      |
| companion_check.py   | verify, list, triage-rows                           | tree hash and pin checks (ADR-57); `list` marks every companion `interactive only`                                                                                                                                                                                         | 0, 1 mismatch, 2 usage          |
| best_practice.py     | validate, select, show, check                       | see the best-practice section                                                                                                                                                                                                                                              | 0, 1, 2                         |
| mcp_guard.py         | validate, verify, check, hook, config, log, summary | see the MCP section; `check --instance I --tool T [--args FILE]` prints `allow` or `deny: <reason>`; `hook` reads one PreToolUse payload on standard input and prints the decision; `config` prints the launch configuration; `verify --host-version V` (unreadable fails) | 0 allow, 1 deny, 2 usage        |

Exit 3 means `not run` with a closed reason printed on the first line; `qa_gates.py` maps it to the gate result.

Extended 0.2.0 modules (additive, tests extended): `allowlist.py` (forms in AM-48), `contract_check.py` (k3s Plan order rules, pin age), `qa_gates.py` (new rows, order, reason `drill evidence missing`), `result_record.py` (`extensions.devops-sdlc.components`, `.mcp`, `.best_practices`), `validate_profile.py` (new keys), `pin_versions.py`, `scale_select.py`, `discovery.py`,
`component_state.py` (Epic 8 manifest and bounds).

## Test Architecture delta

The first plan named these 14 new test modules; the stories later added more, so this list is the first draft and not the full set: `test_component_catalog`, `test_component_coverage`, `test_skill_apply_rules`, `test_version_literals`, `test_cost_check`, `test_host_check`, `test_addon_proof`, `test_datatier_proof`, `test_pipeline_proof`, `test_drill_evidence`, `test_org_findings`, `test_companion_check`, `test_best_practice`, `test_mcp_guard`. The total is 77 test modules, the exact pin of Story 6.8 (owner decision 2026-12-14; the 44 first planned were a floor and the full set is the `tests/test_*.py` files of the plugin). The two files
that the first drafts named as new are not new modules: the `devops_k8s.py` tests extend `test_devops_tool.py` (0.2.0 Story 2.6, extended by Story 8.34) and the workflow-text assertions of the fixtures workflow extend `test_component_state.py` (Story 1.14, extended by Stories 8.2 and 8.52).

- `test_component_coverage`: every component has exactly one owning skill with a section; every need N1..N10 has one line; the sum of component sections matches the catalog.
- `test_skill_apply_rules`: each section names an apply owner from the closed set; no skill says "the agent applies" for a live target.
- `test_version_literals`: skills carry no version literal that `versions.yaml` owns, except in marked examples.
- `test_org_findings`: org ids in the catalog exist in `tests/fixtures/org-plan-ids.txt`; the open findings are recorded (ADR-6 and ADR-7 against ADR-45, the operating-system upgrade gap, the edge replica counts) and ADR-5 and ADR-18 are listed as already superseded in the org plan.
- `test_best_practice`: catalog schema, a verdict file with a missing rule fails, `NOT APPLICABLE` without a reason fails, duplicate findings are dropped.
- `test_mcp_guard`: scenario `mcp_write_refused` over recorded PreToolUse payloads, the target and instance rules, the `config` output, the credential scan and the cases listed in the MCP section.
- Fault injection for each new runtime row: missing tool, crash, timeout, malformed artifact; each ends `ESCALATED` or a recorded `not run` that blocks `SUCCESS`.
- Fixtures: all stored fixtures together at most 120 files and 600,000 bytes (NFR-29): at most 60 CRD schema files, one recorded-output file per runtime proof, three profile fixture folders, the registry fixtures, `org-plan-ids.txt`, `version-literals.allow`, a small SeaweedFS manifest, a fake webhook receiver script and drill artifact samples.

Pinned counts that tests assert (AM-51): skills 31, scripts 36 (including `companion_check.py`, `best_practice.py` and `mcp_guard.py`), test modules 77 (exact pin, owner decision 2026-12-14: the 44 first planned were a floor that the stories exceeded; the count is re-pinned at release in Story 7.5 to the final number),
contract files 5 (the two 0.2.0 files plus `component-catalog.yml`, `best-practices.yml` and `mcp-servers.yml`), prompt-judge artifacts 51, commands 8, agents 10, guides 2,
plugin-root notices file 1 (`THIRD_PARTY_NOTICES.md`).
The script count is reached after the Story 7.1 cutover, because `devops.py` is still present until then and is not counted.

## Degrade Matrix delta

| Id  | Condition                                                | Behavior                                                                                                                                                            |
| --- | -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| D18 | catalog or best-practice catalog missing or hash differs | G8 fails; the plan stage stops with an escalation; no selection is guessed                                                                                          |
| D19 | no container engine for R5, R6, R7                       | the row is `not run (no container engine)`; the run cannot reach `SUCCESS`                                                                                          |
| D20 | drill artifact missing, stale or unreadable              | DE fails closed with reason `drill evidence missing`                                                                                                                |
| D21 | an MCP server is unavailable or its pin check fails      | the server is unavailable for the session; steps use the CLI path; the run record lists it                                                                          |
| D22 | companion hash mismatch                                  | the companion is unavailable and an escalation is recorded; nothing else changes                                                                                    |
| D23 | the explicit-context window is smaller than assumed      | per-session selection is already the primary mechanism (ADR-46); the session ceiling is recomputed as 60 percent of the measured window and selection rules tighten |

## Org plan conflicts

Reported, never edited in the org plan. Source: `research.md`, "Conflicts between sources".

- Kafka mode: org ADR-6 says one KRaft combined broker; org ADR-45 and org FR-30 say three brokers in prod (replication factor 3, minimum ISR 2) and one in test. The later org ADR-45 wins; `messaging-and-cache` follows it.
- Edge ingress: org ADR-5 described the edge on ServiceLB with TLS passthrough and PROXY v2; org ADR-43 and org FR-20 make the Cloudflare Tunnel the only ingress and turn ServiceLB off. Org ADR-5 already reads "Amended on 2026-12-12 by ADR-43", so this is not an open conflict and no finding is sent; org ADR-5 is kept only for the edge ordering (agentgateway, Traefik, Envoy
  Gateway). `G7-host` checks ServiceLB off.
- Valkey mode: org ADR-7 says one standalone instance and one single-shard cluster; the 2026-12-12 decision (org ADR-45, org FR-34) gives each a replica in prod, Sentinel for the standalone store and a scripted promotion for the history store. The later decision wins.
- Node architecture: the 0.2.0 research and org ADR-18 mention arm64; org ADR-46 makes the nodes x86-64 with multi-arch images. Org ADR-18 already reads "superseded in part on 2026-12-12 by ADR-46", so this is not an open conflict and no finding is sent. Org ADR-46 wins.
- SeaweedFS appears once in the org prd and epics (S23.4, tagged D); R6 uses it only as a local S3 stand-in and says so.

## Architecture Decision Records

ADR-1 to ADR-45 (no ADR-35) keep their 0.2.0 text except where an amendment below says otherwise. Format: decision, reason, alternatives rejected.

- **ADR-46: Prompt-corpus cap, ceilings and per-session budget for Epic 8.**
  - Decision: raise `MAX_CONTEXT` in `scripts/agent_cli.py` from 600,000 to 890,000. Raise the additive-line ceiling from 460,000 to 746,000, the epics 5 and 6 peak ceiling from 592,000 to 878,000 and the final ceiling from 530,000 to 816,000 (each is the 0.2.0 value plus E = 286,000).
    Per-file bounds are in the Skill design tables and are enforced by `component_state.py check --epic 8`. A later measuring story may lower all ceilings to the measured size plus 5 percent (tighten-only). Three statements adopt PRD amendment AM-59:
  - Statement 1: the raised cap of 890,000 bytes bounds only the whole-corpus read of the judge snapshot and the corpus ceilings. It is never the budget of an agent session.
  - Statement 2: each agent session loads only the skills its run selects (`component_catalog.py select`, `best_practice.py select` and the decision guide triage). The composed request of a session (the selected files with their chunk headers plus every prompt text appended to them, measured after composition) is at most 60 percent of the explicit-context window: 540,000 bytes
    for the assumed 300,000-token window at the conservative 3.0 bytes per token.
    It is measured by `component_state.py budget --role <agent> --selection <file> [--prompt-file FILE]`. The working names `budget`, `--role` and `--selection` are confirmed. The subcommand prints the bytes of the composed request, the tokens at 3.0, 4.0 and 5.1 bytes per token and the share of the window, and exits 1 above 540,000 bytes (exactly 540,000 passes, 540,001 fails), 2 on usage.
  - Statement 3: fallback D23 (per-session component selection in `plugin_context`) is now the primary mechanism. 890,000 bytes is about 297,000 tokens at 3.0 bytes per token, which leaves no margin under a 300,000-token window. `EXPLICIT_CONTEXT_TOKENS = 300_000` is added to `component_state.py`,
    and the explicit-context reader in `agent_cli.py` gains selection by skill: it reads the fixed part and the selected skill files only, and the byte count of unselected skills is 0.
  - Statement 4 (transition path, AM-67): the 540,000-byte refusal applies to a call that passes a selection document. A call with neither a selection nor the judge-snapshot argument keeps the whole-corpus read capped at `MAX_CONTEXT` (890,000) until its caller is rewired. The retained callers are the 0.2.0 Story 1.15 test, the retained e2e test, the 0.1.0 `do-sdlc-qa`
    evaluation path and `component_state.py` itself (`check --epic <n>` calls `agent_cli.read_plugin_components` on the plugin root, and `budget` reads the same corpus; Story 8.2 switches both to the judge-snapshot argument, IR-84);
    the callers added by Epic 5 and Epic 6 (`fr_nfr_gate.py`, `behavior_judge.py`) pass the judge-snapshot argument or a selection built by `component_catalog.py select`. Story 8.1 switches the retained tests to the judge-snapshot argument and proves with a 627,604-byte fixture tree that every retained caller still loads; Story 6.5 removes the selectionless path after a test
    proves that every caller passes a selection document or the judge-snapshot argument and `check --epic 6` passes on the real tree. Without this
    statement the mandatory gate breaks at the first Epic 8 wave above 540,000 bytes (about W20).
  - Reason: at the 0.2.0 peak only 8,370 bytes of headroom remain (583,630 of 592,000). The grammar floor is infeasible (peak 707,920). Fit evidence: 7.63 bytes per whitespace word measured on the current corpus (42,586 words); no offline tokenizer exists, so 5.1 bytes per token is the typical estimate and 4.0 and 3.0 are the conservative ones.
    At 890,000 bytes that is about 175,000 tokens typical, 222,000 at 4.0 and 297,000 at 3.0. Selection keeps every session far below that: the worst legitimate session is 483,300 bytes and a worst-case Enterprise run over two layers is about 225,000 (Per-role load). Judge bounds stay as retained: each artifact is judged singly, so no judge prompt grows.
  - Files to change (plugin files in the write scope): `plugins/devops-sdlc/scripts/agent_cli.py` (`MAX_CONTEXT`, selection by skill;
    a second `AGENT_CLI_SHA256` record after Story 1.15), `plugins/devops-sdlc/tests/prompt_judge.py` (`MAX_SNAPSHOT_BYTES` 6,500,000, `MAX_FILES` 810, `EXPECTED_ARTIFACTS` 51), `plugins/devops-sdlc/tests/component_state.py` and `component_manifest.json` (ceilings, bounds, Epic 8 manifest, `EXPLICIT_CONTEXT_TOKENS = 300_000`, the `budget` subcommand),
    `test_component_state.py` (budget fixtures: two-layer run passes, whole corpus fails, 540,000 passes, 540,001 fails; additive-line fixtures of IR-61),
    `test_prompt_judge.py`, `test_prompt_contracts.py` (pinned counts), docs, and a measuring job in `.github/workflows/devops-k8s-fixtures.yml`. Never `tools/plugin-quality/` and never workflow thresholds.
  - Alternatives rejected: (a) grouping inside the old cap (infeasible); selection alone without a raise (the judge snapshot still needs the whole corpus at the peak); moving procedure text into data files (counts anyway and hides it from review); lowering depth below the research need matrix (leaves human steps undocumented); treating the cap as the session budget (no margin under the window).
- **ADR-47: One catalog file, additive Epic 8, one owning skill per component.**
  - Decision: `contract/component-catalog.yml` is the single source of component facts; each component has exactly one owning skill; Epic 8 adds new skill folders and extends only Epic 4 skills; Epic 5 ADAPT skills become non-owning rule sources.
  - Reason: keeps 0.1.0 commands working until the cutover and makes `select` and coverage tests mechanical.
  - Alternatives rejected: one catalog file per layer (more hash records, no gain); editing Epic 5 skills (breaks 0.1.0 until Story 5.4).
- **ADR-48: Skill form, section grammar and per-file bounds.**
  - Decision: the shell, grammar and bounds of the Skill design section; extended skills get a bound equal to the base 12,500 plus an addition bound; descriptions follow J1.
  - Reason: lint rules L17, L18 and L30 and rubric J1 already enforce the shell; the grammar makes N1..N10 coverage testable.
  - Alternatives rejected: one large infrastructure skill (fails J1 trigger specificity); a skill per component (37 folders, 37 shells, about 70,000 bytes of shell overhead).
- **ADR-49: Apply owner, install versus generate.**
  - Decision: the plugin authors, proves locally and reviews. Applying to a shared or hosted target belongs to `ci`, `argo-cd`, `org-app` or `human`; each `H` need names one. Rehearsal first, main later. The agent never applies live.
  - Reason: resolves the 0.2.0 contradiction (research conflict one) without widening the safety model.
  - Alternatives rejected: letting the agent apply to rehearsal (a shared target; breaks the no-apply rule); dropping the generation of charts and Pulumi (the plugin is the author of those files).
- **ADR-50: New proofs, names and ordering.**
  - Decision: rows R5, `R5-cluster`, R6, R7, DE and `G7-host` as in the QA Gate Catalog delta; R5 selected by the catalog `addons` field; data-tier add-ons install and upgrade inside R6; R3 is `not run` when R5, R6 or R7 failed; no renumbering of G1..G8, R1..R4 and RS (PA-4).
  - Reason: one cluster at a time; each proof has its own budget and CI job.
  - Alternatives rejected: folding R5 to R7 into one row (one budget for three topologies hides which part failed); selecting R5 by component range (misses C-14 and C-23).
- **ADR-51: Selection, platform runs, scale, triage and lenses.**
  - Decision: `select` maps paths to components; platform runs are always Enterprise (S4, S5, S6); pin-only pull requests use the cheap bundle from the plan template with the short `not applicable` form; triage rows come from `guide-rows`; lens rows go to `k8s-static-gates` and `k8s-qa`.
  - Reason: reviews stay mechanical; `security-iam` is an Epic 5 skill and may not be edited.
  - Alternatives rejected: a new scale level for platform runs; lens rows in `security-iam`.
- **ADR-52: Drill evidence.**
  - Decision: `drill_evidence.py` reads a CI artifact; age is measured against the head commit date, never the wall clock; the plugin never dispatches a drill.
  - Reason: determinism (NFR-31) and no live action.
  - Alternatives rejected: wall-clock age (a re-run changes the verdict); dispatching drills from the plugin (a live action).
- **ADR-53: Host checks and allowlist forms.**
  - Decision: `G7-host` renders to `target/do-sdlc/host/` and runs check-only tools; the allowlist gains only check-only forms; the denied matrix gains the forms in the Safety Model deltas.
  - Reason: the hosting layer was the only layer with no static gate.
  - Alternatives rejected: running `nft` without `-c` in a container (needs privileges, risk R-22); no host gate.
- **ADR-54: After-spike components and org findings.**
  - Decision: a component with `state: after-spike` has a decision record file declared in `components.decisions`, which must exist with a `Status: accepted` line before its section is `defined`. Org ids are checked against `tests/fixtures/org-plan-ids.txt`. Conflicts are reported (section above), not edited.
  - Reason: undecided choices (E26 edge, S39.5 mail relay) must not be implemented by guess.
  - Alternatives rejected: implementing a default for undecided spikes.
- **ADR-55: Cost and capacity check.**
  - Decision: `cost_check.py` uses the worst-case scenario of the profile price table; the cap is 125 USD including VAT; a fourth Cloud VPS 8 fails.
  - Reason: the displayed prices (about 74 to 81 USD) let a fourth node pass; the worst case gives about 130.5 USD.
  - Alternatives rejected: checking displayed prices only.
- **ADR-56: k3d fidelity and measurement.**
  - Decision: R5-cluster has two modes (`suc`, `image`) with identical pass rules; a measuring job records memory, Ready time and etcd leader changes; the runner size is a profile value.
  - Reason: k3d containers have no host binary to replace; three servers may not fit 16 GB.
  - Alternatives rejected: dropping the proof; a self-hosted runner as the default.
- **ADR-57: Companion plugins and adapted content.**
  - Decision: as in the "Companion plugins and adapted content" section: pins by commit and tree hash, profile `companions`, hash check by `companion_check.py`, triage in the decision guide, repository rules first, adapted text with attribution and notices counted in the corpus, tier T0 only, companions never in the headless loop.
  - Reason: outside content is untrusted until reviewed and pinned; pinning by hash makes drift visible.
  - Alternatives rejected: tags or branches as pins; installing companions in the headless loop; copying content without attribution.
- **ADR-58: Best-practice catalog and reviewer division.**
  - Decision: `contract/best-practices.yml` with stable ids, one owner per rule, no profile waivers; `fr-nfr-reviewer` records one verdict per applicable rule at stage 2 and stage 4; `best_practice.py check` is part of the FR/NFR gate status on head; owners raise findings, `fr-nfr-reviewer` records `covered`.
  - Reason: the research need matrix covers components, not cross-cutting practices; one owner per rule prevents duplicate findings.
  - Alternatives rejected: rules inside each skill (no single verdict table); a new reviewer agent (agents stay at 10); waivers in the profile (silent weakening).
- **ADR-59: MCP servers with guards.**
  - Decision: as in the MCP servers section: pinned by commit and image digest, declared in the profile, a per-tool allowlist in `contract/mcp-servers.yml`, read-only against `main`, rehearsal and the Cloudflare account, write only against local k3d, credentials from the environment secret store, every call logged, MCP available to the native backend only, no gate depends on MCP.
  - Reason: the owner allows these servers; three independent layers (token scope, server mode, plugin guard) keep the 0.2.0 safety model.
  - Alternatives rejected: no MCP (owner decision); MCP with the server's default tools; trusting server read-only mode alone; letting a gate read MCP output (not reproducible in the headless loop).
  - Amended by ADR-60: where the guard sits, how the target is derived, how the hook fails and how credentials are bound.
- **ADR-60: MCP guard placement, target binding, fail-closed hook and credential binding.**
  - Decision: (1) The guard is not shipped in the plugin tree. The retained `agent_cli.validate_plugin_manifest` raises "Evaluation cannot load executable plugin integrations." for a plugin root that holds `hooks`, `.mcp.json`, `.lsp.json` or `monitors`, so a `hooks/hooks.json` would break the retained e2e test, the 0.2.0 Story 1.15 test, `behavior_judge.py` and
    `fr_nfr_gate.py` on the shipped tree
    and would change the installed 0.1.x plugin for every session (NFR-26). `do-sdlc-setup` instead writes the PreToolUse entry into the git-ignored `.claude/settings.local.json`, next to the `permissions.deny` entries of 0.2.0 ADR-8, after the hash-verified reader, and writes the launch configuration into the git-ignored `.mcp.json`; both are generated by `mcp_guard.py
config` (integration edit of Story 5.9).
    (2) Target binding: one server instance per target, named `<id>-<target>`; the target is read from the instance segment of the tool name and never from a model-supplied argument; an argument that names another target, an undeclared instance and an underivable target are denied; the write class exists only on `-local` instances, which get only the isolated k3d kubeconfig.
    (3) Fail closed: the hook command is a fixed line with the absolute interpreter recorded at setup; it verifies the SHA-256 of `devops_k8s.py`, `mcp_guard.py` and `contract/mcp-servers.yml` against the host-held hash list with `sha256sum -c` before running any of them; every failure ends with exit code 2; the entry sets `"onFailure": "block"` and `"timeout": 30`, so a hook
    that cannot start or that times out also blocks the call, and `verify` fails when `onFailure` is missing or not `block`, when `timeout` is missing or above 60 seconds, when the host version is missing or below 2.1.295, and when the host version cannot be read or parsed.
    (4) Scope: the matcher covers the declared instances and the contract family `mcp__(argocd|kubernetes|cloudflare)-.*`; other servers get no decision; `verify` fails when the session lists an undeclared server whose tool names match the contract tool lists.
    (5) Credentials: injected by the network proxy (`proxy`, the only accepted path; `launcher` is deferred because without verified operating-system isolation the agent could read the server's process environment), never exported to the agent's shell; setup adds deny entries for `env`, `printenv`, `set`, `ps e`, `ps eww`, `docker inspect`, `docker exec` and `/proc/*/environ`; `verify` fails
    when a credential variable is visible where it runs. (6) No PostToolUse entry: the log holds the size of the arguments, not of the result (FR-82).
  - Reason: this option keeps the headless loop, the retained e2e test and every wave green and leaves the 0.1.x plugin unchanged, while the guard stays fail closed and hash checked. The cost is that the guard exists only where setup has run; without the entry no server is started, so nothing is unguarded.
  - Alternatives rejected: amending `validate_plugin_manifest` to allow a reviewed hooks file (a retained-code change in a security check, a new story before W19 and a changed 0.1.x plugin for every session); a hook wrapper that depends on `$TRUSTED_PYTHON` (unset in a hook environment); the matcher `mcp__.*` (denies every unrelated server); credentials as variables of the
    session (visible to every shell the agent starts); a PostToolUse entry for result sizes (a second writer of the log and a second guard surface for one field).
  - Amendment (2026-12-24, decided by the repository owner): the plugin ships exactly one hook, and the rejected alternative "allow a reviewed hooks file" is taken for this hook only.
    (a) What ships: `hooks/hooks.json` with one `SessionStart` entry that prints `hooks/safety-core.md` and `hooks/safety-plugin.md`. `hooks.json` and `safety-core.md` are copies of `shared/safety-rules/`, kept equal by `tools/review-gate/sync.py`. The hook only prints text: it decides no tool call and writes nothing.
    (b) What the validator accepts: `validate_plugin_manifest` accepts a `hooks/` folder only when it holds exactly these three regular files and `hooks.json` has the expected content. Every other hook, `.mcp.json`, `.lsp.json` and `monitors` are still refused, so the retained tests load the shipped tree.
    (c) What stays: parts (1) to (6) for the MCP guard. The guard is not shipped in the plugin tree, and setup writes its PreToolUse entry into `.claude/settings.local.json`.
    (d) Accepted effect: the hook adds its text to every session of the installed plugin, which NFR-26 was to avoid. The owner accepts this effect for the safety rules. Reason for a hook: rules that load only with a skill do not reach a session that starts no skill. Another hook needs a new decision.

## Corpus ceilings and snapshot bounds (ADR-46)

| Release point                                                   | 0.2.0 ceiling | New ceiling |
| --------------------------------------------------------------- | ------------- | ----------- |
| Additive line, any Epic 8 deliverable on disk (`--epic` 1-4, 8) | 460,000       | 746,000     |
| Epics 5 and 6 (peak)                                            | 592,000       | 878,000     |
| Epic 7 (final)                                                  | 530,000       | 816,000     |
| `MAX_CONTEXT`                                                   | 600,000       | 890,000     |

`MAX_CONTEXT` is the peak ceiling plus an allowance of 8,000 bytes for chunk headers and the stage prompt, rounded up. The additive ceiling stays 326,104 until the first Epic 4 skill exists, as in 0.2.0.
The switch from 460,000 to 746,000 happens when any Epic 8 deliverable of the manifest is on disk, not when the first Epic 8 skill folder is: the first deliverable is `scripts/component_catalog.py` (Story 8.5, W15), and from then on the per-file bound of each extended Epic 4 skill is its new bound.
At W18 Stories 8.45 to 8.48 add up to 66,500 bytes to six Epic 4 skills (corpus at most 517,604) while no new skill folder exists, so a switch on the first Epic 8 skill would fail `check --epic 4` there (IR-61). A fixture proves that an extended Epic 4 skill of 34,000 bytes with no new skill folder passes.

Snapshot bounds (0.2.0 ADR-40, 4,500,000 bytes and 600 files): the planned final size grows by about 1,543,000 bytes in about 172 files (corpus 286,000, fixtures about 600,000, the rest scripts, tests, contract files and docs). That gives about 4,969,620 bytes in 620 files. With a 30 percent margin: `MAX_SNAPSHOT_BYTES` 6,500,000 and `MAX_FILES` 810.
This amends PRD NFR-29 (4.5 million bytes and 600 files) by AM-46. `MAX_FILE_BYTES` stays 2,000,000.

## Risks

| Id   | Risk                                                                                                                       | Mitigation                                                                                                                                                                                   |
| ---- | -------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| R-17 | the explicit-context window is smaller than 300,000 tokens                                                                 | AS-3 check by the measuring story; selection is primary (ADR-46), the 60 percent session ceiling is recomputed from the measured window                                                      |
| R-18 | `R5-cluster` upgrade fidelity in k3d                                                                                       | two modes (ADR-56); first measurement picks the default                                                                                                                                      |
| R-19 | a three-server cluster does not fit 4 vCPU and 16 GB                                                                       | fit rule and runner profile value; the proof is never dropped                                                                                                                                |
| R-20 | undecided spikes (E26 edge, S39.5 relay)                                                                                   | `after-spike` state and decision record (ADR-54)                                                                                                                                             |
| R-21 | skill text drifts from the org plan                                                                                        | `test_org_findings` and `test_version_literals`                                                                                                                                              |
| R-22 | `nft -c` needs privileges or fails in a rootless namespace                                                                 | the first story verifies it; fallback is a syntax checker script with the same fixtures                                                                                                      |
| R-23 | stale or large CRD schemas                                                                                                 | reduced fixtures with a size cap; regeneration is a story                                                                                                                                    |
| R-24 | section depth is authored from the plan, not from operation                                                                | `?` list per skill, confirmed by the first drill or proof                                                                                                                                    |
| R-25 | `AGENT_CLI_SHA256` changes again                                                                                           | one hash record per change, listed in the files-to-change list                                                                                                                               |
| R-26 | the Argo CD MCP server needs an API server that core mode lacks                                                            | NOT APPLICABLE row; reads go through the Kubernetes server                                                                                                                                   |
| R-27 | org layout globs (PA-5) do not match the real repository                                                                   | the first platform story corrects the catalog; an unowned path is a finding, not a skip                                                                                                      |
| R-28 | Enterprise bundle overhead on every pin bump                                                                               | the cheap bundle for pin-only pull requests (ADR-51)                                                                                                                                         |
| R-29 | snapshot growth                                                                                                            | bounds in ADR-46; tighten after measurement                                                                                                                                                  |
| R-30 | companion or adapted content carries hidden instructions or hooks (DR-15 to DR-22)                                         | tier rule, hash pin, no hooks, review story, notices test                                                                                                                                    |
| R-31 | a best-practice rule is wrong or out of date                                                                               | versioned catalog, `source.version`, retire not delete, owner reviews each release                                                                                                           |
| R-32 | MCP tool list changes in a new server version                                                                              | unknown tool is denied; `verify` fails on drift                                                                                                                                              |
| R-33 | an MCP read leaks data into logs                                                                                           | log stores argument hashes and sizes only; kind `Secret` denied                                                                                                                              |
| R-34 | the host does not run the project PreToolUse entry, ignores `onFailure: block`, or starts servers in the agent environment | no entry and no `.mcp.json` means no server; `verify` checks the settings file, `onFailure`, the host version and credential visibility; the three layers of the MCP section are independent |

## Amendments to 0.2.0

| Id    | Amends                                                   | Change                                                                                                                                                                     |
| ----- | -------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| AM-42 | Executive Summary, "does not install"                    | the plugin authors and verifies; CI, Argo CD, the org App or a human applies (ties to PRD AM-30)                                                                           |
| AM-43 | Plugin Layout, Skill Library, Story 5.4                  | 20 target skills (not 21), 4 retiring; Epic 8 adds 11, giving 31; folder listing at 5.4 is 35                                                                              |
| AM-44 | Skill Library                                            | rows and bounds of the Skill design tables; Epic 5 ADAPT skills non-owning; lens rows in `k8s-static-gates` and `k8s-qa`                                                   |
| AM-45 | ADR-38, AM-22                                            | cap and ceilings of ADR-46                                                                                                                                                 |
| AM-46 | ADR-40, AM-24, PRD NFR-29                                | snapshot bounds 6,500,000 bytes and 810 files; `EXPECTED_ARTIFACTS` 51                                                                                                     |
| AM-47 | QA Gate Catalog                                          | G2 families, `G7-host`, R5, `R5-cluster`, R6, R7, DE, order, reason `drill evidence missing`, R3 rule, `max_qa_minutes`; R7 budget 12; C-05 in DE; R5 by `addons`          |
| AM-48 | Safety Model, allowlist                                  | check-only forms and denied forms                                                                                                                                          |
| AM-49 | Profile Schema                                           | new keys, `quality.crd_families` instead of the PRD name                                                                                                                   |
| AM-50 | Script Contracts                                         | ten modules                                                                                                                                                                |
| AM-51 | Test Architecture                                        | 14 modules, pinned counts                                                                                                                                                  |
| AM-52 | Delivery-Scale Selection                                 | short `not applicable` form in bundle-check                                                                                                                                |
| AM-53 | Degrade Matrix                                           | D18 to D23                                                                                                                                                                 |
| AM-54 | QA Gate Catalog, CI                                      | R5, R6, R7 run as platform-repository CI jobs, one per row, read by head SHA; local fallback uses the same engines                                                         |
| AM-55 | Skill triage, Profile Schema                             | `companions` list, `THIRD_PARTY_NOTICES.md`, companion triage rows                                                                                                         |
| AM-56 | Agent Roster (`fr-nfr-reviewer` and the three reviewers) | best-practice verdict table at stage 2 and stage 4; one load line per agent file                                                                                           |
| AM-57 | Safety Model tables, write-path guard (ADR-8)            | MCP tool classes, MCP allowlist, log, scenario test; placement and target binding by AM-66                                                                                 |
| AM-58 | ADR-36                                                   | the hash-verified set includes the three new contract files and `THIRD_PARTY_NOTICES.md`                                                                                   |
| AM-66 | ADR-8, AM-57, Story 5.9                                  | the MCP guard is a PreToolUse entry that setup writes into `.claude/settings.local.json` with `.mcp.json` and deny entries; no `hooks/` folder in the plugin tree (ADR-60; since 2026-12-24 one folder with the safety rules hook only, see the ADR-60 amendment) |
| AM-67 | ADR-38, AM-45, Stories 1.15, 5.5, 5.6, 6.1, 6.5          | transition path for callers without a selection (ADR-46 Statement 4)                                                                                                       |

Renames and corrections against the PRD: the data-state field `state` of FR-41 is stored as `data_state` (the catalog uses `state` for the lifecycle `defined`, `after-spike`, `deferred`); `qa.crd_families` becomes `quality.crd_families`; R7 budget 10 becomes 12 minutes; lens rows move from `security-iam` to `k8s-static-gates` and `k8s-qa`; C-05 joins DE; R5 is selected by
`addons`; FR-66 drill mapping is the one in this file.
Working names `component_catalog.py`, `drill_evidence.py`, `host_check.py`, `R5`, `R6`, `R7`, `DE`, `G7-host` and `R5-cluster` are kept.

## Requirement coverage

| Requirement                      | Covered by                                                                                                                                                                                                                                                |
| -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| FR-41, FR-42, NFR-22             | catalog schema, `component_catalog.py validate`, `test_component_catalog`, `test_component_coverage`                                                                                                                                                      |
| FR-43, FR-47 to FR-52            | skill section grammar (N1..N10), `test_skill_apply_rules`                                                                                                                                                                                                 |
| FR-44                            | ADR-49, apply-owner field, allowlist denied forms, MCP guard                                                                                                                                                                                              |
| FR-45, NFR-24                    | `pin_versions.py`, `test_version_literals`, one add-on pin per pull request                                                                                                                                                                               |
| FR-46, NFR-30                    | `cost_check.py`, ADR-55, BP-SRE-09                                                                                                                                                                                                                        |
| FR-53 to FR-60                   | the ten component skills and six extended skills (component table)                                                                                                                                                                                        |
| FR-61                            | G2 CRD families                                                                                                                                                                                                                                           |
| FR-62                            | `G7-host`, `host_check.py`, ADR-53                                                                                                                                                                                                                        |
| FR-63                            | R5, `R5-cluster`, `addon_proof.py`, ADR-50, ADR-56                                                                                                                                                                                                        |
| FR-64                            | R6, `datatier_proof.py`                                                                                                                                                                                                                                   |
| FR-65                            | R7, `pipeline_proof.py`                                                                                                                                                                                                                                   |
| FR-66, NFR-31                    | DE, `drill_evidence.py`, ADR-52                                                                                                                                                                                                                           |
| FR-67                            | `select`, platform runs, scale (ADR-51)                                                                                                                                                                                                                   |
| FR-68                            | triage rows, lens rows, `guide-rows`                                                                                                                                                                                                                      |
| FR-69, NFR-23, NFR-26, NFR-29    | ADR-46, ADR-48, additive Epic 8, snapshot bounds                                                                                                                                                                                                          |
| FR-70, NFR-33                    | ADR-54, org plan conflicts, `components.phase`                                                                                                                                                                                                            |
| FR-71                            | scenario catalog additions: component skills, best-practice reviewer, companion, MCP scenarios                                                                                                                                                            |
| FR-72                            | docs, counts and pinned test values (AM-51)                                                                                                                                                                                                               |
| NFR-25                           | safety non-regression: MCP guard, allowlist forms, no apply                                                                                                                                                                                               |
| NFR-27, NFR-28                   | budgets table, fail-closed rules, fault injection tests                                                                                                                                                                                                   |
| NFR-32                           | module rules C-F, 100 percent line and branch coverage                                                                                                                                                                                                    |
| Owner request 1 (companions)     | ADR-57, `companion_check.py`, AM-55; FR-73 to FR-75, FR-84 (see "PRD alignment")                                                                                                                                                                          |
| Owner request 2 (best practices) | ADR-58, `best_practice.py`, AM-56; FR-76 to FR-78 (see "PRD alignment")                                                                                                                                                                                   |
| FR-79 to FR-83                   | ADR-59 and ADR-60: instances, target binding, hook, launch configuration, credentials, log, refused-write scenario over recorded hook payloads                                                                                                            |
| FR-84, NFR-35 to NFR-38          | rubric and update path (ADR-57, ADR-59, `companion_check.py verify`, `mcp_guard.py verify`); fast fail-closed pin checks; best-practice selection under 20,000 bytes; per-session ceiling (ADR-46 `budget`); safety model unchanged (AM-57, AM-60, AM-63) |
| Owner decision (MCP servers)     | ADR-59, `mcp_guard.py`, AM-57, AM-58; FR-79 to FR-83                                                                                                                                                                                                      |

## Assumptions and answered open questions

- AS-1: one catalog file (ADR-47). AS-2: six Epic 4 skills are extended in place. AS-3: the explicit-context window is at least 300,000 tokens; a session may use at most 60 percent of it (540,000 bytes at 3.0 bytes per token); the native backend loads lazily; D23 is primary.
- AS-4: three rows plus `R5-cluster` (no folding). AS-5: a three-server k3d cluster fits 4 vCPU and 16 GB (measured by a story). AS-6: `max_qa_minutes` is 150 and the plan stage splits above it.
- AS-7: R3 is `not run (upstream gate failed)` when R5, R6 or R7 failed. AS-8: the phase marker is a profile value (`components.phase`).
- AS-9: best-practice sources are public standards; versions are confirmed by the catalog story. AS-10: org ids are checked against `tests/fixtures/org-plan-ids.txt`.
- AS-11: C-05 is in the DE set. AS-12: a decision record is a file with a `Status: accepted` line. AS-13: the cost scenario is the worst case. AS-14: R7 has 12 minutes. AS-15: lens rows live in `k8s-static-gates` and `k8s-qa`.
- AS-16: reviewer agent files may take one load line each inside their 8,500 byte bound. AS-17: MCP tool names are confirmed at pin time. AS-18: companions are never installed in the headless loop. AS-19: the reviewer verdict file is `target/do-sdlc/best-practice-verdicts.yml`.

## PRD alignment

The PRD revision added FR-73 to FR-84, NFR-34 to NFR-38 and AM-59 to AM-67 (AM-66 and AM-67 share ids with the architecture, see the mapping). These match the requirement texts this architecture relies on, so no further PRD additions are expected. Mapping:

- FR-73 companion pins, FR-74 adapted content, FR-75 headless loop and triage: ADR-57.
- FR-76 best-practice catalog, FR-77 reviewer verdicts at stage 2 and stage 4, FR-78 one owner per rule: ADR-58.
- FR-79 pinned and declared MCP servers, FR-80 tool classes and targets, FR-81 credentials, FR-82 logging, FR-83 refused-write scenario: ADR-59.
- FR-84 rubric, review before adoption and update path: ADR-57 and ADR-59 (`reviewed_on`, `reviewed_by`, refresh by pull request, 90 day re-run).
- NFR-34 ceilings and measured figures, NFR-37 per-session ceiling: ADR-46. NFR-35 fast fail-closed pin checks, NFR-36 selection under 20,000 bytes, NFR-38 no widening of the safety model: ADR-57, ADR-58, ADR-59.

Amendment cross-reference (one id per change; the architecture id is canonical for the plugin text, the PRD id is canonical for the requirement wording):

| PRD amendment | Architecture amendment     | Canonical for the change                                                       |
| ------------- | -------------------------- | ------------------------------------------------------------------------------ |
| AM-59         | AM-45 (ADR-46)             | AM-45 for the cap and ceilings and the three AM-59 statements; AM-59 for FR-35 |
| AM-60         | AM-57, AM-48               | AM-57 for the MCP tool classes and guard; AM-48 for allowlist forms            |
| AM-61         | AM-55, AM-58               | AM-55 for the profile keys; AM-58 for the ADR-36 hash set                      |
| AM-62         | AM-56                      | AM-56                                                                          |
| AM-63         | AM-57                      | AM-63 for the NFR-8 count wording; AM-57 for the guard and log                 |
| AM-66         | AM-66 (ADR-60)             | the same id in both documents; the PRD text is canonical for FR-79 to FR-82    |
| AM-67         | AM-67 (ADR-46 Statement 4) | the same id in both documents; the PRD text is canonical for FR-69             |
| AM-64         | AM-50 (`result_record.py`) | AM-64 for the record fields `mcp` and the best-practice summary line           |
| AM-65         | AM-46, AM-47               | the renames and the snapshot bounds are those listed in AM-46 and AM-47        |

## Revision Log

| Date       | Change                                                                                                                                                                                                                                                                                     |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 2026-12-12 | First version of the architecture for the infrastructure-components delta: catalog, skills, proofs, platform runs, ADR-46 to ADR-56, AM-42 to AM-54.                                                                                                                                       |
| 2026-12-12 | Added companion plugins and adapted content (ADR-57, AM-55), the best-practice catalog and reviewer division (ADR-58, AM-56) and the expected PRD additions.                                                                                                                               |
| 2026-12-12 | Added the MCP server decision (ADR-59, AM-57, AM-58), the contract file `mcp-servers.yml`, `mcp_guard.py`, `test_mcp_guard.py`; recomputed counts and ceilings.                                                                                                                            |
| 2026-12-12 | Aligned with the PRD revision: ADR-46 adopts AM-59 (judge-snapshot cap, 540,000-byte session ceiling, selection primary, `component_state.py budget`), coverage adds FR-84 and NFR-35 to NFR-38, amendment cross-reference to AM-59..AM-65, counts restated with `THIRD_PARTY_NOTICES.md`. |
| 2026-12-13 | Readiness round fixes (IR-55 to IR-83): ADR-60 (guard without a plugin `hooks/` folder, target binding, fail-closed hook, credential binding), ADR-46 Statement 4 and the additive-line rule, AM-66 and AM-67, corrected load figures, layout additions, coverage wording.                 |
| 2026-12-13 | Pull-request review fixes (IR-89 to IR-100): hook `onFailure: block` and timeout, `proxy` only, R7 for C-25 to C-27, `data_state` in the schema, several records per drill, `covered` verdicts, composed-request ceiling, BP-K8S-01 on G3, X-22 as REFERENCE.                              |
