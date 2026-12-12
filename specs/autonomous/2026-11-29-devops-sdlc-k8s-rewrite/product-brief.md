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
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/research.md
  - specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/product-brief.md (format reference)
date: 2026-11-29
author: Mary (BMAD analyst agent), autonomous run for the product owner's surrogate
mode: autonomous (no interactive prompts; open questions resolved as Assumptions)
workflowType: product-brief
---

# Product Brief: Kubernetes-native `devops-sdlc` Claude Code plugin (v0.2.0)

Path conventions follow `research.md` (`repo/` = marketplace root, `plugin/` = `plugins/devops-sdlc/`). "A n" cites the assumptions of `research.md`.

## Executive Summary

`devops-sdlc` is rewritten from a Terraform/Terraspace/Pulumi helper into the worker for the Kubernetes-native VilnaCRM platform defined by the org plan (bootstrap-infrastructure PR #311). It drives a platform change from a GitHub issue to a finished pull request along the same flow as the php, rust and react plugins (issue, BMAD planning, bmalph/Ralph implementation,
multi-lens review with the mandatory BMAD FR/NFR gate, QA, CI auto-fix, AI review-comment resolution), but its QA and its safety model are built for Helm, Argo CD, Argo Rollouts, GO Feature Flag, k3d and Tilt. Every run ends in one machine-readable `SUCCESS` or `ESCALATED` result written to the issue and the PR. It also owns the platform contract that the future `sdlc-team-lead` depends on.

The platform is greenfield and cost-capped: three Contabo Cloud VPS 8 nodes run HA k3s with test and prod as per-service namespaces on one cluster plus one rehearsal node, Cloudflare Free provides Tunnel, Access and R2, Pulumi (Python) is the only infrastructure-as-code engine, and the hard cap is 125 USD a month including 20% VAT.

The roadmap follows the org phases: P0 Decide, P1 Clusters and platform, P2 Pilot to prod, P3 PHP services, P4 Static sites, P5 Plugin retirement and close-out. This plugin rewrite is the worker that builds P1 to P4 and is dispatched by the `sdlc-team-lead` plugin; the local k3d + Tilt whole-product stack is org epic E10 (P2).

## Problem Statement

1. The plugin cannot do the work the platform needs. It has no Helm, Argo, flag-service, cosign or local-stack content, and its QA harness is a Terraform/Pulumi preview. Today no VilnaCRM service has a chart, a GitOps repository, an image signature or a cross-repo local stack.
2. Its outputs are not machine-consumable by a team lead. It reports PASSED/FAILED/SKIPPED/BLOCKED, keeps counters only in `attempts.json`, has no issue state comment and no shared result format, so a team lead cannot read it next to the other workers.
3. Its safety model is wrong for this target. It centres on credentialed Pulumi preview grants. The new model needs a git-only write path to test and prod (pull requests, with the org GitHub App owning the release file, kill pull requests and `deploy/prod`) and read-only cluster access for agents.
4. It violates the model-routing rule (`infrastructure-implementer` is Opus, QA is Sonnet) and skips the mandatory FR/NFR gate that every PR in the other plugins passes.
5. The platform's zero-downtime promise (no downtime, no errors) is not encoded anywhere an agent or reviewer can check: replicas, PDBs, drain, expand/migrate/contract, N/N-1 contracts and default-off flags are tribal knowledge.
6. Delivery effort is not sized: every task runs the full planning chain, or none, with no recorded reason.
7. Two tracking issues (notification-service #26, bootstrap-infrastructure #307) predate the org platform plan and must be re-scoped to it.

## Target Users

| User                                                          | Needs                                                                                                                                                                     | Interaction                                                                                              |
| ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| Product owner                                                 | Predictable, safe, auditable delivery of platform work without direct prod access; a clear stop when a human is needed                                                    | opens issues, reads the result record and PR, approves protected changes, decides escalations            |
| `sdlc-team-lead` plugin (machine consumer)                    | one stable dispatch input and one parseable result format across all workers; platform contract values (stack commands, URLs, labels, metric and log names, naming rules) | dispatches by issue URL; reads the `<!-- sdlc-result -->` comment and the state comment                  |
| Human reviewers (maintainers, the org GitHub App's approvers) | small PRs with evidence, a green FR/NFR gate, resolved threads, a visible scale decision                                                                                  | review PRs; merge application PRs; the release PR and the prod promotion are owned by the org GitHub App |

Secondary: service-repo developers who run `make stack-up` locally; on-call engineers who use the incident, drift and backup skills with a read-only kubeconfig.

## Proposed Solution

- **Same flow, new content.** Keep the eight commands and their stage machine; adapt each to the k8s target (research.md, Reuse map). Replace `do-sdlc-qa` with static gates, an ephemeral k3d deploy, Rollout analysis dry-runs, shadow e2e on canary pods and a full local-stack E2E.
- **Delivery scale from signals.** A deterministic function over seven measurable signals picks Quick Flow, BMad Method or Enterprise and records the reason (A: scale selection).
- **Result and state as contract.** One issue state comment (the ledger mirrored, A2) and one result record with `schema_version`, always posted on the issue and, when a PR exists, also on the PR (FR-5), on every path.
- **Platform contract.** A versioned, machine-readable definition of stack commands, environment URLs and labels, metric and log names, Rollout and flag naming rules, validated by a script.
- **Safety by construction.** The write path to test and prod is git only: pull requests on service repositories and the platform repository, with the org GitHub App owning the release file, the kill pull requests and `deploy/prod`. Agents get read-only kubeconfigs there and a writable local k3d; the command allowlist denies write verbs against the main cluster contexts.
- **Zero-downtime rules as review rows.** Replicas, PDB, probes, `preStop` drain, expand/migrate/contract, N/N-1 contracts, default-off flags and the exposure ladder become checkable lens rows and QA gates.
- **Model routing in agent definitions.** Sonnet for planning, implementation and fixing; Opus only for orchestration, QA, the FR/NFR gate and review.
- **Reuse over rewrite.** Ledger, evidence and coverage, redaction, `agent_cli`, the judges and the operational skills stay; the Terraform-only parts are removed and Pulumi (Python) is the only engine (A1).
- **Owner principles as rows and gates.** GitHub CI first, shadow e2e on canary pods, A/B testing through flags, QA agents and fast static sites become lens rows and QA gates (FR-40).

Stack decisions (research.md): Contabo k3s with Cloudflare Free, Pulumi only, Argo CD with signed OCI charts, Argo Rollouts, agentgateway with a Traefik fallback, GO Feature Flag with OpenFeature, VictoriaMetrics with VictoriaLogs and Perses, cert-manager, Sealed Secrets, sigstore policy-controller, GHCR with dual cosign signing, CloudNativePG on PostgreSQL 19, Kafka as a plain
StatefulSet and Valkey.

## Goals

| Id  | Goal                                                                                                                    |
| --- | ----------------------------------------------------------------------------------------------------------------------- |
| G1  | A platform task goes from issue to a finished PR with no human steps except protected-config approval and merge         |
| G2  | The same flow, vocabulary and gates as the php, rust and react plugins, including the mandatory FR/NFR gate on every PR |
| G3  | Every run ends in a valid `SUCCESS` or `ESCALATED` result record on the issue and the PR                                |
| G4  | No agent action can write to test or prod except through a pull request on a governed repository                        |
| G5  | Zero-downtime rules are checked, not remembered                                                                         |
| G6  | The team lead can depend on a versioned platform contract                                                               |
| G7  | Maximum reuse of the existing plugin; no rewrite for its own sake                                                       |
| G8  | Delivery effort is sized from measurable signals with the reason recorded                                               |

## Success Metrics

| Id  | Metric                                                                                            | Target                                                      | Observable by                                |
| --- | ------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- | -------------------------------------------- |
| K1  | Plugin lint (`tools/plugin-quality`) findings                                                     | 0                                                           | lint command exit code                       |
| K2  | Script line coverage (`devops.py`, `agent_cli.py`, `automation_coverage.py`, new scripts)         | 100%                                                        | coverage report                              |
| K3  | Behavioral scenario catalog (k8s scenarios plus calibration controls)                             | all scenarios pass, calibration controls behave as labelled | judge run output                             |
| K4  | Runs ending in exactly `SUCCESS` or `ESCALATED` with a schema-valid result record on issue and PR | 100% of runs in the scenario catalog                        | `result_record.py validate` on every fixture |
| K5  | Commands that can write to a test or prod context under the allowlist                             | 0                                                           | allowlist unit tests, denied-verb matrix     |
| K6  | Agent definitions whose model matches the routing rule                                            | 100%                                                        | agent frontmatter check                      |
| K7  | PRs in the plugin's own repo with a green `BMAD FR/NFR Review Gate` status on the head SHA        | 100%                                                        | commit status                                |
| K8  | Platform-contract validator errors on the shipped contract                                        | 0                                                           | `contract_check.py` exit code                |
| K9  | Scale decisions recorded with signals and reason                                                  | 100% of planned tasks                                       | state comment and bundle check               |
| K10 | Re-baselined automation rate over k8s task families (observed rows only)                          | at least 90%, honesty rules kept                            | `automation_coverage.py` report              |
| K11 | Skills with a recorded verdict in the review triage table                                         | 100%, no silent skips                                       | triage table row count equals skill count    |
| K12 | Tracking issues #26 and #307 carrying the re-scope comment                                        | 2 of 2                                                      | GitHub comments with the managed marker      |

## Scope

### In scope (v0.2.0)

1. Rewrite of the eight `do-sdlc` commands, ten agents (renamed and added as in research.md) and the skill library for the k8s target, with `terraform-terraspace` and `state-migration` planned for removal.
2. YAML profile `.claude/devops-sdlc.yml` (`schema_version: 2`) with validation, migration from the JSON profile, governance block injection and protected-config handling.
3. State comment, ledger mirror, run report and the `SUCCESS` or `ESCALATED` result record on issue and PR.
4. BMAD scale selection from signals.
5. The platform contract (document, machine-readable file and validator).
6. The FR/NFR gate script, commit status and finish-pr counter.
7. k8s QA: static gates, ephemeral k3d deploy, Rollout analysis dry-runs, shadow e2e on canary pods, E2E against the local stack.
8. The GitOps write-path policy, the read-only verification rules and the `devops_k8s.py` allowlist.
9. Zero-downtime, database, N/N-1, flag-ladder, supply-chain, secrets and hosting-scope review rows, plus the owner-principle rows and an idempotent-pipeline gate (second run makes no change).
10. Re-scope mode for tracker issues and the re-scope of #26 and #307 to the org plan.
11. Reuse of ledger, evidence and coverage, redaction, `agent_cli`, judges; adapted operational skills; re-baselined tests and docs; marketplace and manifest updates.
12. A `pin-versions` step that resolves and records tool and chart versions.

### Out of scope

- Building charts, the platform repository, the platform Tiltfile repository, the flag service, Argo CD or the observability stack themselves (org phases P1 to P4; the plugin ships the rules and gates they follow, A6).
- The `sdlc-team-lead` plugin, production canary and A/B execution tooling run at scale, and the learning loop.
- Application changes in service repos (Kafka replacing SQS, OpenFeature providers, `/metrics` endpoints); the plugin plans and reviews them as ordinary tasks.
- Any cloud service beyond the Contabo, Cloudflare and GitHub providers and no AWS service.
- Deciding the production mail provider (product-owner decision; SMTP DSN is the interface).
- Buying a paid flag-service tier or Kargo.
- Agent merges of any PR, direct `kubectl` writes to the main cluster, and Pulumi applies by an agent.
- Any engine other than Pulumi (Python).

## Constraints

- Hosting: Contabo (three Cloud VPS 8 running HA k3s plus one rehearsal node), Cloudflare Free (Tunnel, Access, R2), no cloud-managed Kubernetes or database; hard cap 125 USD a month including 20% VAT; images on GHCR signed with cosign.
- Make is the only command surface in every VilnaCRM repository; stack commands are Make targets.
- Quality bars of the repository and of the plugin marketplace may only be tightened.
- The plugin scripts remain stdlib Python with no new runtime dependency.
- Model routing is fixed by the product owner and encoded in agent definitions.

## Risks

See `research.md` (Risks). Highest: the flag service has no built-in rollback, so guardrails are vmalert queries and the kill is a pull request; the Rollouts Gateway API plugin is alpha; admission policy is on the critical path; `api-gateway-service` does not yet exist beyond the template, so full-stack E2E depends on api-gateway-service#17; single-provider hosting and the 125 USD cap.

## Assumptions

> Assumption: this brief inherits A1 to A9 of `research.md` (Pulumi only; ledger mirrored into the state comment; `do-sdlc` prefix and YAML profile; sibling vocabulary; issue-URL dispatch; platform repos out of scope; pinned Kubernetes minor with fallback; k3s servers that run workloads; one policy directory).
>
> Assumption: success metric targets only tighten existing bars: 100% script coverage and zero lint findings are the existing bars of the plugin and marketplace; the 90% automation rate is the existing 90% target re-baselined.
>
> Assumption: "measurable signals" for scale selection are the seven signals S1 to S7 of `research.md`, computed by a script, not by model judgement.
