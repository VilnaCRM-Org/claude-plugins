---
date: 2026-12-12
author: Mary (BMAD analyst agent), autonomous run for the product owner's surrogate
mode: autonomous (no interactive prompts; every open question is resolved as an Assumption line)
workflowType: research
inputDocuments:
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/ (research.md, product-brief.md, prd.md, architecture.md, epics.md, implementation-readiness.md)
  - plugins/devops-sdlc (v0.1.0 tree, read at inventory level)
  - org platform plan export (architecture.md, epics.md, prd.md, migration-strategy.md, research.md, implementation-readiness-report.md; read-only)
---

# Research: infrastructure components that the `devops-sdlc` plugin must be able to implement

Path conventions follow the 0.2.0 research: `repo/` = the marketplace root (`/home/user/claude-plugins`); `plugin/` = `plugins/devops-sdlc/`. "0.2.0 bundle" = `specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/`.
"Org plan" = the read-only export of the platform plan of bootstrap-infrastructure PR #311 and issue #307; its ids are written as FR-n, NFR-n, ADR-n (org numbering), E<n> (epic) and S<n>.<m> (story).

Evidence tags: V = read in the org export or in the 0.2.0 bundle during this run; D = declared by one org document and not cross-checked in another; `?` = unverified, pin at implementation time. Org FR and ADR numbers are always the org's; the plugin's own ids are marked "0.2.0 FR-n" or "0.2.0 ADR-n" when both could be meant.

Delivery codes: PU = Pulumi (Python) program of `pulumi/clusters`; CI = cloud-init user data and the first-boot script; AD = platform add-on under `platform/addons/<name>`, synced by Argo CD; UC = umbrella chart `vilna-platform`; LC = library chart `vilna-service`; SC = per-service chart; WF = GitHub Actions workflow; RB = runbook; HM = human step of the org plan (strategy 10.7).

## Summary

The owner's request (2026-12-12) is that the plugin can implement, change, upgrade and operate every part of the new platform. The 0.2.0 bundle (40 FRs, 21 NFRs, 71 stories, readiness `Verdict: ready`) makes the plugin a safe SDLC loop with guards, QA gates and a release path, plus a Pulumi scope guard. It carries almost no implementation know-how for the platform parts themselves.

Headline findings:

1. The org plan names 37 components that a worker has to build or change, grouped here in eight layers (C-01 to C-37). Against the 0.2.0 skill library and gates, 4 have usable coverage (class C), 24 have partial coverage (class P: a convention, a gate or a passing mention but no implementation know-how) and 9 have none (class F).
2. The nine uncovered components are the host network (C-02), k3s and its HA install (C-05), k3s and OS upgrades (C-07), Cloudflare DNS (C-10), Tunnel and cloudflared (C-11), the edge gateway (C-14), cert-manager (C-15), probes and notifications (C-28) and Valkey (C-33).
   This is consistent with the coverage grep of the owner's request; Access, the umbrella chart, the SMTP relay and etcd snapshots are class P here only because a skill or a check names them, and no 0.2.0 story gives their implementation content.
3. The 0.1.0 tree has no Kubernetes content at all: a search of its skills, agents, commands, docs, scripts and README for k3s, Kubernetes, Helm, Argo, Cloudflare, Contabo, Kafka, Valkey, CloudNativePG and VictoriaMetrics finds nothing. Its reusable value is machinery (ledger, evidence, redaction, agent CLI, judges) and the generic operational skills, not component knowledge.
4. The 0.2.0 architecture contains two statements that must be reconciled: "the plugin generates, reviews and verifies changes to this platform; it does not install it" and "built by this plugin acting as the worker during the platform phases P1 to P4".
   The consistent reading, used here, is: the plugin authors, tests and reviews the pull request (Pulumi code, charts, values, workflows, runbooks); CI, Argo CD and the org GitHub App apply it (see the product brief).
5. A hard budget limit applies to any new skill text. The retained agent CLI reads every `.md` file under `commands/`, `agents/` and `skills/` (sub-folders included) into one prompt capped at 600,000 bytes (0.2.0 A14, AM-22); the final 0.2.0 corpus is planned at no more than 530,000 bytes.
   That leaves about 70,000 bytes, and about 62,000 after the 8,000-byte allowance for the composed request, which is about five skills of 12,500 bytes. 37 components cannot get 37 skills (DR-1).
   This is the premise of the research, not the final budget: the architecture of this bundle answers it with 0.2.0 ADR-46 (the cap `MAX_CONTEXT` becomes 890,000 bytes for the judge snapshot only, and a session reads a selection of at most 540,000 bytes) and 0.2.0 AM-46 (snapshot bounds of 6,500,000 bytes and 810 files).
6. The org plan has no component for operating-system upgrades of the nodes (patching, reboots, image refresh) although the owner's request lists them. Only the reinstall script (S1.8, S39.11) and the one-minor-at-a-time k3s Plans (S4.5, S29.5) exist. This is an org plan gap, recorded as DR-3 and answered by assumption DA-6.
7. Several components cannot be proven by any existing gate: nothing in G1 to G8 or R1 to R4 and RS exercises cloud-init, nftables, an etcd snapshot restore, a k3s upgrade, a database failover or a backup restore. Seven new proof needs (NG-1 to NG-7) are listed in "Gates and new gate needs".

## Sources and method

- The org export was read by section, not whole: architecture (overview, components table, hosting layer, cluster topology, namespaces, data, eventing, ingress, secrets, observability, supply chain, repository layout, Argo CD, shadow canary, greenfield sections, ADR-1 to ADR-51, phase plan), epics (epic index, every story title and phase line, the stories named below),
  prd (FR-1 to FR-124 table), migration-strategy (section 3.3 add-on table and pin policy, 3.4 compute) and research (stack tables).
- Ids were taken from those documents, not from memory. Where the org documents disagree, the later and more specific one wins and the disagreement is listed under "Conflicts between sources".
- The 0.2.0 coverage was read from the Skill Library table, the Safety Model, the QA Gate Catalog, Stories 2.1 to 2.11, 3.1 to 3.7, 4.1 to 4.5 and 5.1 to 5.4 of the 0.2.0 bundle. Nothing in the 0.2.0 plugin exists as code yet: "gives" below means "is planned and traced in the 0.2.0 bundle".
- Phases: P0 decide and spikes; P1 clusters and platform; P2 website first then pilot services to prod; P3 PHP services; P4 crm and hardening; P5 close-out. A component has the phase of the org story that builds it; spikes in P0 are named separately.

## Component inventory

### Identity, delivery and phase

| Id   | Component                                                                                                  | Layer       | Delivered by | Phase      |
| ---- | ---------------------------------------------------------------------------------------------------------- | ----------- | ------------ | ---------- |
| C-01 | Contabo servers and the Pulumi hosting project `pulumi/clusters`                                           | L1 hosting  | PU           | P1         |
| C-02 | Host firewall, nftables, WireGuard (Flannel wireguard-native)                                              | L1 hosting  | PU, CI       | P1         |
| C-03 | Hosting pipeline from empty accounts (stages, approval gate, state export, escrow, GitHub secrets as code) | L1 hosting  | WF, PU, HM   | P1         |
| C-04 | SMTP relay, its DNS records and sealed key                                                                 | L1 hosting  | PU, AD, HM   | P0, P3     |
| C-05 | k3s HA cluster `main`: three servers, embedded etcd                                                        | L2 cluster  | CI, PU       | P1         |
| C-06 | Rehearsal node: one-node k3s in a second region                                                            | L2 cluster  | PU, CI       | P1         |
| C-07 | k3s and operating-system upgrades                                                                          | L2 cluster  | AD, RB       | P1, P2     |
| C-08 | etcd snapshots to R2 and cluster-reset restore                                                             | L2 cluster  | CI, RB       | P1         |
| C-09 | Node loss, grow rule, capacity telemetry, quotas and priority                                              | L2 cluster  | RB, PU, AD   | P1, P2     |
| C-10 | Cloudflare zones, DNS records, cache rules                                                                 | L3 edge     | PU           | P1, P2     |
| C-11 | Cloudflare Tunnel and cloudflared                                                                          | L3 edge     | PU, AD       | P1         |
| C-12 | Cloudflare Access and the host-level admin tunnel                                                          | L3 edge     | PU           | P1         |
| C-13 | Cloudflare R2 buckets, tokens and bucket locks                                                             | L3 edge     | PU, HM       | P1, P2     |
| C-14 | Edge gateway (agentgateway, Traefik fallback), Gateway API, Coraza                                         | L3 edge     | AD, UC       | P0, P1, P2 |
| C-15 | cert-manager with the Cloudflare DNS-01 solver                                                             | L3 edge     | AD, UC       | P1         |
| C-16 | Argo CD core, AppProjects, app-of-apps, ApplicationSet, Notifications                                      | L4 gitops   | CI, AD       | P1, P2     |
| C-17 | Umbrella chart `vilna-platform` and `platform/versions.yaml`                                               | L4 gitops   | UC, WF       | P1         |
| C-18 | Library chart `vilna-service` and its Job templates                                                        | L4 gitops   | LC           | P1         |
| C-19 | Argo Rollouts, Gateway API plugin, AnalysisTemplates, `github-verify` plugin                               | L4 gitops   | AD, LC       | P1, P2     |
| C-20 | Sealed Secrets (fixed key) and kubernetes-replicator                                                       | L5 security | AD, HM       | P1         |
| C-21 | sigstore policy-controller and ValidatingAdmissionPolicy                                                   | L5 security | AD           | P1, P2     |
| C-22 | GHCR, cosign, SBOM, provenance, `service-publish.yml`                                                      | L5 security | WF           | P1         |
| C-23 | GO Feature Flag relay proxy                                                                                | L6 observe  | AD, SC       | P0, P1     |
| C-24 | alert-bridge and `flag-kill.yml`                                                                           | L6 observe  | AD, WF       | P2         |
| C-25 | VictoriaMetrics, vmagent, vmalert, Alertmanager, operator CRDs                                             | L6 observe  | AD           | P1         |
| C-26 | VictoriaLogs, Vector and the locked log archive                                                            | L6 observe  | AD           | P1, P2     |
| C-27 | Perses dashboards as code                                                                                  | L6 observe  | AD, LC       | P2         |
| C-28 | Probes and notifications: k6 Jobs, Better Stack, Slack, watchdog                                           | L6 observe  | AD, WF       | P2, P3     |
| C-29 | CloudNativePG operator and cluster `pg` on PostgreSQL 19                                                   | L7 data     | AD           | P0, P1     |
| C-30 | PgBouncer Pooler                                                                                           | L7 data     | AD           | P1         |
| C-31 | pgBackRest plugin to R2, PITR and restore drills                                                           | L7 data     | AD, RB       | P0, P1, P3 |
| C-32 | Kafka StatefulSet and the `kafka-provision` Job                                                            | L7 data     | AD, LC       | P1         |
| C-33 | Valkey: `valkey` and `valkey-history`                                                                      | L7 data     | AD           | P1         |
| C-34 | k3d and Tilt local stack, `stack-*` targets                                                                | L8 delivery | WF, SC       | P2         |
| C-35 | static-web-server for the website and crm                                                                  | L8 delivery | SC, LC       | P2, P4     |
| C-36 | Release and promotion workflows, the org GitHub Apps                                                       | L8 delivery | WF           | P2         |
| C-37 | Owner-principle hooks: shadow canary, experiments, QA hooks                                                | L8 delivery | LC, WF       | P2         |

### Owner and version source

| Id   | Owning repository                                               | Version source                                                           |
| ---- | --------------------------------------------------------------- | ------------------------------------------------------------------------ |
| C-01 | bootstrap-infrastructure                                        | Provider pins in the Pulumi program (Contabo 0.1.44 at planning time, D) |
| C-02 | bootstrap-infrastructure                                        | cloud-init template; nftables rules in the stack                         |
| C-03 | bootstrap-infrastructure                                        | Workflow pins (S36.31 one pin rule)                                      |
| C-04 | bootstrap-infrastructure                                        | Relay choice recorded by S39.5 (Brevo provisional, ADR-50)               |
| C-05 | bootstrap-infrastructure                                        | k3s version pinned in the stack config                                   |
| C-06 | bootstrap-infrastructure                                        | Same k3s pin as `main`                                                   |
| C-07 | bootstrap-infrastructure                                        | k3s pin plus `Plan` objects; `versions.yaml` for the controller          |
| C-08 | bootstrap-infrastructure                                        | k3s flags in the cloud-init template                                     |
| C-09 | bootstrap-infrastructure                                        | Stack values; quota values per environment                               |
| C-10 | bootstrap-infrastructure                                        | `pulumi_cloudflare` pin                                                  |
| C-11 | bootstrap-infrastructure                                        | cloudflared chart or image digest in `versions.yaml`                     |
| C-12 | bootstrap-infrastructure                                        | `pulumi_cloudflare` pin                                                  |
| C-13 | bootstrap-infrastructure                                        | `pulumi_cloudflare` pin                                                  |
| C-14 | bootstrap-infrastructure                                        | `versions.yaml` (edge chosen by the E26 ADR)                             |
| C-15 | bootstrap-infrastructure                                        | `versions.yaml`                                                          |
| C-16 | bootstrap-infrastructure                                        | `versions.yaml`; first-boot script applies the first install             |
| C-17 | bootstrap-infrastructure                                        | `platform/versions.yaml` itself                                          |
| C-18 | bootstrap-infrastructure                                        | Chart version and digest; consumers pin it in `Chart.lock`               |
| C-19 | bootstrap-infrastructure                                        | `versions.yaml` (plugin versions pinned by digest, S37.4)                |
| C-20 | bootstrap-infrastructure                                        | `versions.yaml`                                                          |
| C-21 | bootstrap-infrastructure                                        | `versions.yaml`; policies in `platform/policies/`                        |
| C-22 | bootstrap-infrastructure                                        | Reusable workflow ref; tool versions in the workflow                     |
| C-23 | bootstrap-infrastructure and each service repo (flag files)     | `versions.yaml`; flags in `deploy/flags/<env>.yaml`                      |
| C-24 | bootstrap-infrastructure                                        | alert-bridge image digest in `versions.yaml`                             |
| C-25 | bootstrap-infrastructure                                        | `versions.yaml`                                                          |
| C-26 | bootstrap-infrastructure                                        | `versions.yaml`                                                          |
| C-27 | bootstrap-infrastructure                                        | `versions.yaml`; dashboards in git                                       |
| C-28 | bootstrap-infrastructure                                        | `versions.yaml` for k6; external services                                |
| C-29 | bootstrap-infrastructure                                        | CloudNativePG 1.31 and PostgreSQL 19.x image tag pinned in full          |
| C-30 | bootstrap-infrastructure                                        | Pooler spec in the cluster values                                        |
| C-31 | bootstrap-infrastructure                                        | Plugin pin; pgBackRest 2.59.2 or later (D)                               |
| C-32 | bootstrap-infrastructure                                        | Official `apache/kafka` image digest in `versions.yaml`                  |
| C-33 | bootstrap-infrastructure                                        | Valkey image digest in `versions.yaml`                                   |
| C-34 | bootstrap-infrastructure and every service repo (Tilt fragment) | Same `versions.yaml` as the clusters                                     |
| C-35 | website, crm (images); bootstrap-infrastructure (chart profile) | static-web-server digest in the image                                    |
| C-36 | bootstrap-infrastructure and each service repo                  | Workflow refs; App keys in protected environments                        |
| C-37 | bootstrap-infrastructure; qa-hooks for the hooks repository     | Chart and workflow versions                                              |

### Org ids that implement each component

| Id   | FR                 | ADR                                        | Epic         | Stories                                      |
| ---- | ------------------ | ------------------------------------------ | ------------ | -------------------------------------------- |
| C-01 | 1, 4, 5, 104       | 41, 42, 49                                 | E1, E38      | S1.1, S1.2, S1.4, S1.7, S1.10, S38.1         |
| C-02 | 3, 8               | 42, 43                                     | E1           | S1.3                                         |
| C-03 | 113 to 121, 124    | 47, 48, 49                                 | E39          | S39.2, S39.4, S39.6 to S39.13                |
| C-04 | 122                | 50                                         | E39          | S39.5, S39.14                                |
| C-05 | 2, 7, 8, 10        | 42                                         | E1, E29      | S1.7, S1.8, S29.3, S29.4                     |
| C-06 | 105                | 42                                         | E1, E38      | S1.6, S1.13, S38.7, S38.8, S39.11            |
| C-07 | 9                  | 42                                         | E4, E29      | S4.5, S29.5                                  |
| C-08 | 7, 8, 108          | 44                                         | E29          | S29.1, S29.2, S36.14                         |
| C-09 | 10, 11, 106, 111   | 42                                         | E29, E38     | S29.6, S38.5, S38.10, S38.11                 |
| C-10 | 23, 83             | 43                                         | E3, E36      | S3.7, S3.10, S36.12                          |
| C-11 | 20, 107            | 43                                         | E3, E38      | S1.11, S3.1, S38.3                           |
| C-12 | 3, 20              | 43                                         | E1, E38      | S1.3, S38.3                                  |
| C-13 | 5, 108             | 44                                         | E1, E36, E38 | S1.5, S36.13, S38.4                          |
| C-14 | 19, 21, 22, 25, 82 | 5, 27, 43                                  | E26, E3, E36 | S26.1 to S26.5, S3.1, S36.7, S36.8, S36.10   |
| C-15 | 24                 | 43                                         | E3, E4       | S3.2, S4.3, S4.11                            |
| C-16 | 44, 47             | 8, 9                                       | E4, E8       | S4.2, S8.1, S8.2, S8.4, S36.38               |
| C-17 | 26, 27, 28, 42, 78 | 8                                          | E4, E7, E23  | S4.1, S4.6, S4.8, S4.9, S7.9, S7.10          |
| C-18 | 41, 43, 48, 49     | 10, 17                                     | E7           | S7.1 to S7.8, S7.11 to S7.13                 |
| C-19 | 48, 94, 95, 96     | 9, 38                                      | E4, E37      | S4.3, S8.9, S37.1, S37.4, S37.6, S37.7       |
| C-20 | 13, 38             | 12, 21                                     | E4, E1       | S1.9, S4.3, S39.9, S36.36                    |
| C-21 | 36, 37             | 11, 25                                     | E6           | S6.4, S6.5, S6.6, S6.8                       |
| C-22 | 35, 39, 40         | 25                                         | E6, E24      | S6.1, S6.2, S6.3, S6.7, S24.2                |
| C-23 | 52, 53             | 14                                         | E28, E9      | S28.1 to S28.5, S9.6                         |
| C-24 | 51, 53, 98         | 14, 39                                     | E9, E37      | S9.4, S9.7, S37.13                           |
| C-25 | 50                 | 13                                         | E9           | S9.1, S9.2, S9.12                            |
| C-26 | 50, 84             | 13, 29                                     | E9, E36      | S9.3, S36.10, S36.15, S36.16                 |
| C-27 | 85                 | 31                                         | E36          | S36.18, S36.19                               |
| C-28 | 46, 54, 85         | 30                                         | E9, E36      | S9.8, S9.9, S36.17, S36.23                   |
| C-29 | 12, 13, 17, 18     | 2, 22, 45                                  | E25, E2      | S2.1, S2.2, S2.3, S2.9, S2.11                |
| C-30 | 14                 | 4                                          | E2           | S2.4                                         |
| C-31 | 15, 16, 108        | 3, 34, 44                                  | E31, E2, E22 | S31.1 to S31.5, S2.5 to S2.8, S22.1 to S22.3 |
| C-32 | 30, 31, 32, 33     | 6, 45                                      | E27, E5      | S27.1 to S27.5, S5.2 to S5.4, S7.6           |
| C-33 | 34                 | 7, 45                                      | E5, E36      | S5.1, S5.5, S36.42                           |
| C-34 | 55                 | none (the org plan has no local-stack ADR) | E10          | S10.1 to S10.5                               |
| C-35 | 22, 60, 61, 74, 83 | 15, 51                                     | E19, E18     | S19.1, S19.3, S19.5, S19.7, S7.8, S18.1      |
| C-36 | 44 to 47, 93       | 9, 37                                      | E8, E37      | S8.3 to S8.8, S37.2, S37.3                   |
| C-37 | 94 to 103          | 37, 38, 39, 40                             | E37          | S37.5 to S37.21                              |

Notes on the table. (a) E39 is listed for C-03 although the org epic index shows it interleaved with E1 and E3 (PA2). (b) The org plan has no story for the operating-system part of C-07 (DR-3).

### Sizing, state and backup notes

- C-01: three Cloud VPS 8 NVMe (8 vCPU, 24 GB, 150 GB NVMe, 600 Mbit/s) in the EU region and one in a second region; the whole infrastructure is capped at 125 USD a month including 20% VAT (NFR-23, ADR-41). State: Pulumi Cloud Free under the owner's personal account, age-encrypted stack export to R2 `pulumi-state-backup`, monthly import drill (FR-116, S1.14).
- C-02: no inbound public port; inter-node ports 6443, 2379 to 2380, 10250 and the WireGuard UDP port open only from the three peer IPs. State: none; rules are code.
- C-03: target is empty accounts to a holding page in 2 hours or less and a zero-change second run (P1 exit); RTO of a full rebuild 4 hours (S39.13). State: the stack state of C-01 and the sealing-key escrow of C-20; human steps H1 to H8 stay human.
- C-04: free tier of 300 emails a day (Brevo, provisional; D). Needs an outbound port 587 check from a Contabo server (S39.5) and a daily-limit alert. State: relay key as a SealedSecret; SPF, DKIM and DMARC records in Cloudflare.
- C-05: capacity 72 GB and 24 vCPU, 48 GB and 16 vCPU with one node down; steady use about 17.5 GB and about 21 GB at peak, disk about 100 of 150 GB per node. State: etcd on each server; see C-08.
- C-06: 24 GB and 8 vCPU; about 1 GB scratch memory for the weekly restore drill; carries no user traffic; has its own R2 buckets `backups-etcd-rehearsal` and `backups-pg-rehearsal`.
- C-07: one minor at a time, servers one at a time, rehearsal cluster first and the main cluster two weeks later, an etcd snapshot before each prod upgrade; a new Kubernetes minor is adopted within 90 days of its k3s release (D, strategy 3.3).
- C-08: `--etcd-s3` snapshot every 6 hours, 14 days kept, R2 `backups-etcd`; the locked 30-day copy `backups-copy-locked` holds a second copy (S36.14). Loss of two servers needs `--cluster-reset-restore-path`, tried in P1 (S29.2).
- C-09: grow rule fires when, with one node assumed down, requests exceed 60% of memory or 70% of CPU, or a disk passes 70%, for a week; the step is Cloud VPS 12 or a fourth node by one stack change, checked against the cap first. Node-loss target is recovery within 5 minutes with no data loss.
- C-10, C-11, C-12, C-13: Cloudflare Free; cloudflared 2 replicas on different nodes in prod (1 on the rehearsal node); Access on Zero Trust Free; R2 buckets `backups-etcd`, `backups-pg`, locked `log-archive`, locked `backups-copy-locked`, `pulumi-state-backup`, locked `key-escrow`. Records, tunnel and buckets carry `protect` and `retainOnDelete` (FR-4).
- C-14: edge replicas are 2 in prod and 1 in test in the architecture and S3.1, but 2 shared by both environments in strategy 3.3 (DR-6). The 100-second Cloudflare read timeout bounds SSE heartbeats (FR-25). State: none; Coraza rules and the GeoIP database are versioned content.
- C-15: ACME account key and issued certificates in Secrets; certificates are re-issued by DNS-01, so no backup is needed; staging issuer in test, prod issuer in prod; Cloudflare token scoped to the zone, sealed.
- C-16: stateless in core mode (no UI, no Dex, no API server); git is the state. Argo CD must pin Helm OCI charts by digest, or a PreSync digest check is used (OQ-ARGO, verified in P2).
- C-17: one pin file, a version at least 14 days old when adopted, one add-on per pull request, rehearsal first and the main cluster two weeks later (FR-26, FR-28). The umbrella chart installs on any conformant cluster with kind and k3d CI installs (S23.1).
- C-18: 2 replicas in prod, 1 in test, PDB, hostname spread, probes, `preStop`, HPA, ServiceMonitor, NetworkPolicy; a library-chart change goes to one consumer service first. Jobs: PreSync migration, `kafka-provision`, `route-register`.
- C-19: Rollouts canary with `maxUnavailable: 0`; the Gateway API plugin is alpha and its features are checked by the capability check (S37.1); fallback is the basic canary without traffic routing.
- C-20: one fixed key per cluster, `--key-renew-period=0`, strict scope; offline with two custodians, as an encrypted Pulumi secret and as an age-encrypted escrow copy in `key-escrow`. Loss of the key makes every SealedSecret unreadable (R12 of the org plan, D). Agents never seal or read secrets.
- C-21: `ClusterImagePolicy` in warn mode in P1 and enforce from P2; system namespaces excluded; policies and fixtures in one directory (0.2.0 A9).
- C-22: public GHCR, images and charts by digest, multi-arch (linux/amd64 and linux/arm64) although the nodes are amd64 (ADR-46); keyless and key cosign signatures; SBOM by syft; Trivy blocks critical findings.
- C-23: one replica, no database, no UI, about 50 MB; definitions are read from git by the `github` retriever (poll about 60 s); the flag service has no built-in guardrails (org R26, D).
- C-24: alert-bridge is a Rust service (ours), 5 days of org work (S9.4); `flag-kill.yml` must put a flag into the kill shape within 2 minutes; keys of the Apps `vilna-dispatch` and `vilna-hook-relay` never enter the cluster except as a SealedSecret of `vilna-dispatch`.
- C-25, C-26: single-node VictoriaMetrics with 7 days in prod and 3 days in test and a 10 GB prod volume; VictoriaLogs 3 days and 2 days; archive buckets keep access and WAF logs 365 days and audit logs 400 days (ADR-29). The platform group is about 3.0 GB of memory in total. State: retention only, no backup of hot data.
- C-27, C-28: Perses is required (ADR-31); synthetic k6 load in test runs at least 2 times the minimum-traffic thresholds off peak; Better Stack free tier and the out-of-cluster watchdog (S36.23) must not depend on the cluster.
- C-29: prod has 3 instances (one per node, one synchronous standby), test 1; `io_method = worker`, data checksums, `shared_buffers` about 25% of the pod memory limit, `local-path` NVMe; prod uses PostgreSQL 19 only when 19.1 or later is released and CloudNativePG 1.31 is stable, otherwise 18 then `pg_upgrade` (R40, PA1).
- C-30: Pooler with 2 replicas in prod; transaction mode for the two PHP services; the gateway connects directly in session mode (advisory locks, LISTEN and NOTIFY).
- C-31: continuous WAL archiving plus a daily full backup; PITR 14 days in prod and 3 days in test; `repo1-retention-full-type=time`; R2 token per cluster and purpose, created by a maintainer outside Pulumi state; restore drill manual in P1 and weekly CronJob on the rehearsal cluster from P3; WAL archive lag alert at 5 minutes.
- C-32: prod 3 KRaft combined brokers, RF 3, min ISR 2, 20 GB each, heap 512 MB; test 1 broker, RF 1; SCRAM-SHA-512 over TLS with certificates from the cert-manager CA `kafka-ca`; deny-by-default ACLs. State: no volume snapshots; recovery is RF 3 plus outbox replay.
- C-33: `valkey` standalone with Sentinel and `valkey-history` in one-shard cluster mode, each with a replica in prod (scripted promotion for the history store), single instances in test; `maxmemory` about 100 MB each. State: no backup is claimed; loss is accepted and drilled (S5.5).
- C-34: slim observability profile, a 4 vCPU and 16 GB runner for R1 to R3 (0.2.0 gate budgets); the whole-product fit is unmeasured until `make stack-test` exists (0.2.0 assumption in the QA catalog).
- C-35: static-web-server images with a runtime-config init container that renders `index.html` and `serve.json`; cache rules at Cloudflare; first serve of the website in P2 (ADR-51, milestone M-WEB), crm in P4. State: none.
- C-36, C-37: six GitHub Apps with narrow scopes; the org App is the only writer of `deploy/chart/release.yaml` and `deploy/prod`; shadow tokens rotate every 30 days; the QA agents themselves belong to the future team-lead plugin and are out of scope.

## Current plugin coverage per component

Classes: C = usable coverage (a skill or convention, a script check and a gate exist in the 0.2.0 plan); P = partial (a convention, a gate or a mention exists, but no implementation know-how); F = none. "0.1.0" shows what the 0.1.0 tree gives; for every component it is nothing component-specific, so the column names only reusable parts.

| Id   | Class | What 0.2.0 gives (skill, script, gate, story)                                                   | Gap                                                                       |
| ---- | ----- | ----------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| C-01 | P     | `python-pulumi` (5.1), `hosting_scope.py` (2.9), G7 and its fixtures (3.1, 3.3)                 | Program authoring, provider guards, protect, credentials, rehearsal stack |
| C-02 | F     | none (G7 conftest reads workflows only)                                                         | cloud-init, nftables, WireGuard, firewall                                 |
| C-03 | P     | second-run `--expect-no-changes` read from CI artifact (G7, NFR-21)                             | Stages, approval gate, escrow, drills, human-step table                   |
| C-04 | P     | hosting scope allows Cloudflare records; `security-iam` names the sealed relay key (5.1)        | Choice check, DNS records, port check, alert                              |
| C-05 | F     | none                                                                                            | HA install, join, secrets encryption, reinstall                           |
| C-06 | P     | rehearsal-first staging rule in `progressive-delivery` (4.3); drills in `backup-recovery` (5.2) | Rebuild, reinstall, drill procedure                                       |
| C-07 | F     | staging rule only (4.3); `lint-deploy-diff` one-pin rule (2.3)                                  | Plans, order, snapshot, OS path                                           |
| C-08 | P     | `backup-recovery` lists etcd snapshots (5.2)                                                    | Flags, restore, retention, copy                                           |
| C-09 | P     | `cost-optimization` cap and grow rule (5.3); NetworkPolicy lint (2.2)                           | Quotas, priority, telemetry, runbooks                                     |
| C-10 | F     | allowed provider only (FR-31)                                                                   | Zones, records, cache rules                                               |
| C-11 | F     | none                                                                                            | Tunnel, replicas, credentials                                             |
| C-12 | P     | `security-iam` names Access (5.1); `observe.py` uses an Access token (2.7)                      | Applications, policies, admin tunnel                                      |
| C-13 | P     | R2 named in `backup-recovery` (5.2)                                                             | Buckets, locks, tokens, lifecycle                                         |
| C-14 | F     | HTTPRoute CRDs in G2; edge namespace in the contract                                            | Install, routes, WAF, rate limit, timeouts                                |
| C-15 | F     | one mention in the staging rule                                                                 | Issuers, solver, certificates                                             |
| C-16 | P     | `gitops-promotion` (4.4); read verbs in the allowlist (2.5)                                     | Install, projects, ApplicationSet, notifications                          |
| C-17 | P     | pin-count check in `lint-deploy-diff`; staging rule (4.3); `pin_versions.py` (1.12)             | Umbrella authoring, pin file, switches                                    |
| C-18 | C     | `helm-chart-conventions` (4.1), `lint-manifests` (2.2, 2.3), G1 to G3, G8                       | Job templates authoring                                                   |
| C-19 | P     | `progressive-delivery` (4.3), `analysis_dryrun.py` (3.5), R2                                    | Install, plugin pins, `github-verify`                                     |
| C-20 | P     | `supply-chain` (4.5), `security-iam` (5.1)                                                      | Controller config, placement, key runbooks                                |
| C-21 | P     | `supply-chain` (4.5), G4, R1 unsigned fixture (3.4)                                             | Install, policy authoring, warn to enforce                                |
| C-22 | C     | `supply-chain` (4.5), G5, image rules in `lint-manifests`                                       | Workflow authoring                                                        |
| C-23 | P     | `feature-flags` (4.3), `flag_files.py` (2.8, 2.11)                                              | Relay deployment, retriever, token                                        |
| C-24 | P     | kill-shape check (2.11), `incident-response` (5.2)                                              | alert-bridge itself, workflow authoring                                   |
| C-25 | P     | `observability` (5.2), G6, `observe.py` (2.7)                                                   | Install, retention, sizing, operator CRDs                                 |
| C-26 | P     | `observability` (5.2), `observe.py`                                                             | Install, Vector pipelines, archive                                        |
| C-27 | P     | `observability` names Perses (5.2)                                                              | Dashboards as code, provisioning                                          |
| C-28 | F     | none                                                                                            | k6, Better Stack, Slack, watchdog                                         |
| C-29 | P     | CNPG CRD schemas in G2; `zero-downtime-database` (4.4)                                          | Operator, cluster spec, roles, upgrades                                   |
| C-30 | P     | PostgreSQL mode of `zero-downtime-database` (4.4)                                               | Pooler spec, sizing                                                       |
| C-31 | P     | `backup-recovery` (5.2)                                                                         | Plugin config, PITR, drills, copy                                         |
| C-32 | P     | Kafka rebalance rule (4.4), outbox replay (5.2)                                                 | Chart, KRaft, SCRAM, ACLs, provision Job                                  |
| C-33 | F     | none                                                                                            | Instances, Sentinel, ACL users, history store                             |
| C-34 | C     | `local-stack` (4.5), `environment-lifecycle` (5.3), R1 to R4, make targets (2.4)                | Per-add-on proof                                                          |
| C-35 | P     | static-site profile named in `helm-chart-conventions` (4.1)                                     | Image, runtime config, headers, routes                                    |
| C-36 | C     | `gitops-promotion` (4.4), `lint-deploy-diff`, safety model                                      | Workflow authoring                                                        |
| C-37 | P     | lens rows (FR-40), RS gate, `feature-flags` (4.3)                                               | Shadow route, tokens, hooks                                               |

Counts: 4 class C (C-18, C-22, C-34, C-36), 24 class P and 9 class F.

What is reusable from 0.1.0 and from the 0.2.0 machinery for every row:
the atomic ledger, the evidence and coverage rows, redaction, `agent_cli.py`, the prompt and behavior judges, the generic operational skills `backup-recovery`, `observability`, `incident-response`, `drift-management`, `cost-optimization`, `environment-lifecycle` and `security-iam` (all rewritten in 0.2.0 Epic 5), and `bmad-autonomous-planning`.
The 0.1.0 `devops.py` Terraform engine allowlists and the skills `terraform-terraspace`, `state-migration`, `infrastructure-quality` and `delivery-and-rollback` have no subject here and are retired in 0.2.0 Epic 7.

## What an implementing skill needs per component

Needs (the ten the owner's request lists): N1 install; N2 configure; N3 size; N4 check health; N5 upgrade; N6 back up and restore; N7 observe; N8 secure; N9 runbook; N10 QA proof. A skill must state, for each need that applies, the files to change, the rules and the evidence that proves the result.

Legend of the matrix: Y = the skill carries content and the plugin produces the change (a pull request); H = the action is performed by CI, Argo CD, the org App or a human, and the skill carries the checks and the evidence to read; - = not applicable (reason below).

| Id   | N1  | N2  | N3  | N4  | N5  | N6  | N7  | N8  | N9  | N10 | Proof                |
| ---- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | -------------------- |
| C-01 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | G7, preview artifact |
| C-02 | H   | Y   | -   | H   | Y   | -   | Y   | Y   | Y   | Y   | G7, NG-2             |
| C-03 | H   | Y   | -   | H   | Y   | H   | Y   | Y   | Y   | Y   | G7 second run        |
| C-04 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G7, G8               |
| C-05 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | NG-2, NG-3           |
| C-06 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | NG-3, drill artifact |
| C-07 | H   | Y   | -   | H   | Y   | H   | Y   | Y   | Y   | Y   | G2 with NG-1, NG-3   |
| C-08 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | NG-2, NG-3           |
| C-09 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G1, G6, G8           |
| C-10 | H   | Y   | -   | H   | Y   | H   | Y   | Y   | Y   | Y   | G7                   |
| C-11 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G7, G2, R1           |
| C-12 | H   | Y   | -   | H   | Y   | -   | Y   | Y   | Y   | Y   | G7                   |
| C-13 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | G7                   |
| C-14 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G1, G2, G4, R1, RS   |
| C-15 | H   | Y   | -   | H   | Y   | -   | Y   | Y   | Y   | Y   | G2 with NG-1, R1     |
| C-16 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G2 with NG-1, R1     |
| C-17 | H   | Y   | -   | H   | Y   | -   | Y   | Y   | Y   | Y   | G1, G8               |
| C-18 | Y   | Y   | Y   | Y   | Y   | -   | Y   | Y   | Y   | Y   | G1, G2, G3, G8, R1   |
| C-19 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G2, R1, R2           |
| C-20 | H   | Y   | -   | H   | Y   | H   | Y   | Y   | Y   | Y   | G2, G5, G8           |
| C-21 | H   | Y   | -   | H   | Y   | -   | Y   | Y   | Y   | Y   | G4, R1               |
| C-22 | Y   | Y   | -   | Y   | Y   | -   | Y   | Y   | Y   | Y   | G5, G7               |
| C-23 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G8, R1               |
| C-24 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G6, G7, G8           |
| C-25 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G6, R2               |
| C-26 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | G6, G7               |
| C-27 | H   | Y   | -   | H   | Y   | -   | Y   | -   | Y   | Y   | G1, G2               |
| C-28 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G6, G7               |
| C-29 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | G2 with NG-1, NG-4   |
| C-30 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G2, NG-4             |
| C-31 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | NG-4, drill artifact |
| C-32 | H   | Y   | Y   | H   | Y   | H   | Y   | Y   | Y   | Y   | G1, G3, NG-4         |
| C-33 | H   | Y   | Y   | H   | Y   | -   | Y   | Y   | Y   | Y   | G1, NG-4             |
| C-34 | Y   | Y   | Y   | Y   | Y   | -   | Y   | Y   | Y   | Y   | R1 to R4             |
| C-35 | H   | Y   | -   | H   | Y   | -   | Y   | Y   | Y   | Y   | G1, G8, RS, R3       |
| C-36 | H   | Y   | -   | H   | Y   | -   | Y   | Y   | Y   | Y   | G7, G8               |
| C-37 | H   | Y   | -   | H   | Y   | -   | Y   | Y   | Y   | Y   | G8, R2, RS           |

Reasons for `-`: N3 is not applicable where the component has no resource footprint of its own (rules, records, workflows) and, as a stated exception, for the small pod components C-15, C-20, C-21 and C-35, whose requests and limits are the fixed defaults of the shared chart profile and are summed by the capacity check of FR-46 without a sizing decision of their own; N6 is not
applicable where the component holds no state that is not rebuilt from git or from another component's backup (the edge, the controllers, the policies, the relay, the observability engines apart from the log archive);
N8 for C-27 because dashboards hold no secret or privilege beyond the shared Perses access.

Notes on N1 and N4. N1 is `H` for almost every component because the owner's constraint and the 0.2.0 safety model make the agent author the pull request while CI, Argo CD or the org App performs the install; the worker's N1 content is the change set (files, order, pins, values), not the apply.
N4 is `H` for the same reason: the worker reads health from Argo CD, `kubectl` read verbs, `observe.py` and CI artifacts. Only C-18, C-22 and C-34 are run to completion by the worker, in a local k3d cluster that it may write to.

## Gates and new gate needs

Existing gates (0.2.0 QA Gate Catalog): G1 `helm lint` and `helm template` over local, test and prod values; G2 `kubeconform` with CRD schemas; G3 `kube-linter`; G4 policy tests; G5 Trivy; G6 `promtool`; G7 `conftest` on workflows, flag files and the Pulumi preview artifact plus `make.pulumi_validate`; G8 platform contract lint, flag ladder and chart parity;
R1 ephemeral k3d cluster with the platform add-on profile and an unsigned-pod refusal; R2 Rollout analysis dry run; RS shadow e2e; R3 `make stack-test`; R4 cleanup sweep.

What each gate can and cannot prove for the components:

- G1, G2, G3 and G8 prove rendered Kubernetes objects: the library chart, the umbrella chart, the add-on values, the Job templates, the data-tier specs (as manifests) and flag files.
  G2 lists seven CRD schema families (Rollouts, Gateway API, ServiceMonitor, PrometheusRule, ClusterImagePolicy, CloudNativePG, SealedSecret) and misses the families of Argo CD, cert-manager, system-upgrade-controller, the VictoriaMetrics operator beyond the two named kinds, and Perses (NG-1).
- G7 proves the Pulumi layer only through the preview artifact and an offline validate target, and workflow files through conftest. It cannot prove cloud-init, nftables or the first-boot script (NG-2), nor a restore (NG-4).
- G4 and R1 prove admission behaviour for the policy-controller and ValidatingAdmissionPolicies. R1 installs "the platform add-on profile" without a per-add-on health, upgrade or failover check (NG-3).
- R2 proves the analysis templates against local VictoriaMetrics; nothing proves the other observability components work together, for example vmalert firing into Alertmanager into alert-bridge (NG-5).
- Drills against the real clusters (node loss, etcd restore, PITR restore, site-loss, destroy-and-recreate, disaster rebuild) are run by humans or CI and are not agent actions (0.2.0 NFR-8). The plugin can only read their recorded evidence (NG-6).

New gate needs, to be decided in the PRD and architecture of this bundle:

- **NG-1**: Extend the G2 CRD schema set to every CRD kind that the inventory renders:
  Argo CD (Application, ApplicationSet, AppProject), cert-manager (Issuer, ClusterIssuer, Certificate), system-upgrade-controller (Plan), the CloudNativePG kinds beyond Cluster (Pooler, ScheduledBackup, plugin configuration) and the Gateway API kinds (Gateway, HTTPRoute) in full, and Perses if it ships CRDs (`?`). The set is data, pinned in the profile, so no new gate id is needed.
- **NG-2**: Host-layer static checks as a sub-row of G7 (like the existing Pulumi sub-row):
  cloud-init schema validation of the user-data template, a lint of the first-boot and reinstall scripts, `nft -c -f` on the nftables rules, and a check of the k3s flags against the contract (secrets encryption on, ServiceLB and bundled Traefik off, NetworkPolicy controller on, `--etcd-s3` set).
  It needs new tools on the allowlist (a 0.2.0 FR-11 amendment) and a new `not run` reason only if a tool is missing (the existing `tool missing` reason covers it).
- **NG-3**: A per-add-on proof inside the R1 cluster: install the add-on at the pin of the PR from `platform/versions.yaml`, wait healthy, then upgrade from the previous pin and wait healthy again; also a multi-server k3d cluster (k3d can run three servers with embedded etcd) for the etcd snapshot, restore and one-minor k3s upgrade through system-upgrade-controller.
  It fits R1 if its budget is raised or a second runtime row is added; the choice is for the architecture (DR-4).
- **NG-4**: Data-tier proofs in k3d against a local S3-compatible store (SeaweedFS is the org plan's on-prem default store, S23.4): CloudNativePG failover with a synchronous standby, a PITR restore to a timestamp, a Kafka rolling restart with min ISR 2, a Valkey replica promotion. These prove the specs and the procedures, not the Contabo disks or the real R2.
- **NG-5**: An observability pipeline proof: a test alert goes vmalert, Alertmanager and a fake webhook, and a recording rule is checked by `promtool test rules` (already G6) together with a Vector pipeline unit test (`vector test`, `?`).
- **NG-6**: A drill-evidence reader: the plugin reads the recorded drill artifacts (PITR drill S2.8, node-loss S29.4, etcd restore S29.2, state-export restore S1.14, destroy-and-recreate S39.11, rebuild S39.13) the way it reads the Pulumi preview artifact, and requires them fresh for the change class that touches the component. Without it the skill can only say "a human ran a drill".
- **NG-7**: A coverage gate on the plugin itself: every component of the inventory has exactly one owning skill, every need that applies has content, and every skill names the proof for each component it owns. This is a structural test (like the 0.2.0 triage-count test), not a runtime gate.

## Risks

| Id    | Risk                                                                                                                              | Effect                                                             | Mitigation                                                                                                                                                                              |
| ----- | --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| DR-1  | Prompt-corpus budget: about 62,000 usable bytes against 37 components                                                             | New skills cannot all be written at the 0.2.0 size of 12,500 bytes | Group components into a few skills, keep each compact, or record an ADR that raises the cap or selects components per session (the fallback named in 0.2.0 A14); measure before writing |
| DR-2  | Plugin snapshot budget: 4,500,000 bytes and 600 files in the 0.2.0 plan                                                           | Fixtures per component add many files                              | Generate fixtures at test time; count files in the PRD                                                                                                                                  |
| DR-3  | The org plan has no operating-system patching story                                                                               | The owner's "OS upgrades" has no source of truth                   | Assumption DA-6; raise as an org finding; escalate, never invent a procedure                                                                                                            |
| DR-4  | R1 budget (20 minutes) and the 4 vCPU runner cannot hold per-add-on upgrade proofs                                                | Gates time out or are skipped                                      | Run the component proof as its own runtime row with its own budget and CI job; keep fail-closed behaviour                                                                               |
| DR-5  | Skill content drifts from the org plan and from `platform/versions.yaml`                                                          | Wrong versions or flags in agent output                            | Skills carry rules and the file to read, never version numbers; `pin_versions.py` and the profile hold versions                                                                         |
| DR-6  | Org documents disagree on edge replica counts (2 shared, or 2 prod and 1 test)                                                    | A skill states a wrong number                                      | Skill states the rule "read the replica value from the chart values"; record the conflict for the org owners                                                                            |
| DR-7  | Component work is `H` for the agent but a skill could tempt it to apply                                                           | A violation of the 0.2.0 safety model                              | Every skill states the apply owner; the allowlist and preflight stay the control (0.2.0 ADR-8); review lens row for "agent applies"                                                     |
| DR-8  | Spikes in P0 are undecided (edge E26, backup plugin E31, state home S39.4, mail relay S39.5)                                      | A skill documents an option that the spike rejects                 | Skills document the ordered preference and a decision-record hook; stories for undecided components are marked "after spike"                                                            |
| DR-9  | Alpha or experimental pieces (Rollouts Gateway API plugin, Dalibo CNPG-I plugin, `github-verify` plugin)                          | Procedures change between versions                                 | Capability checks and fallbacks (S37.1, E31); skill names the fallback                                                                                                                  |
| DR-10 | Human-only steps (key custody, first apply, name-server move, spike acceptance) cannot be done by the worker                      | Runs would stall                                                   | Closed escalation block with owner `maintainer`; skills list the human step and stop                                                                                                    |
| DR-11 | Contabo provider defects (empty firewall CIDR panic, ignored `product_id`, 422 on destroy, no cancellation reversal)              | Hosting changes fail late                                          | Pre-apply guard (S1.2) and checklist in the hosting skill                                                                                                                               |
| DR-12 | Single provider and the 125 USD cap                                                                                               | Any grow step may exceed the cap                                   | Cost lens and `cost-optimization` check the cap before any sizing change                                                                                                                |
| DR-13 | The count of target skills differs inside the 0.2.0 bundle (20 in the architecture and PRD; "21 target skills" in Story 5.4 text) | A structural test could be off by one                              | Reconcile in the architecture of this bundle as an amendment; do not renumber 0.2.0 stories                                                                                             |
| DR-14 | Readiness finding ids already reach IR-54 in the 0.2.0 bundle (the common brief named IR-48 as the next number)                   | Id collision in traceability                                       | New findings of this bundle start at IR-55                                                                                                                                              |

Note on DR-1 and DR-2: 0.2.0 ADR-46 sets the per-session ceiling at 540,000 bytes and the judge-snapshot cap at 890,000 bytes, and 0.2.0 AM-46 raises the snapshot bounds to 6,500,000 bytes and 810 files.

## Conflicts between sources and their resolution

- **Install versus generate.** The 0.2.0 architecture says the plugin "does not install" the platform and also that it builds the charts, the umbrella chart, the Pulumi project and the local stack as the worker. Resolved: authoring, local k3d proof and review are the plugin's; every apply on a shared or hosted target belongs to CI, Argo CD, the org App or a human (DA-1).
- **Kafka mode.** ADR-6 of the org plan says one KRaft combined broker; ADR-45 and FR-30 say three in prod (RF 3, min ISR 2) and one in test. The later ADR-45 and the PRD win.
- **Edge ingress.** ADR-5 of the org plan describes the edge on ServiceLB with TLS passthrough and PROXY v2; ADR-43 and FR-20 make the Cloudflare Tunnel the only ingress and ServiceLB is off. ADR-43 wins; ADR-5 is kept only for its edge ordering (agentgateway, Traefik, Envoy Gateway).
- **Valkey mode.** ADR-7 says one standalone instance and one single-shard cluster; the later decision of 2026-12-12 (ADR-45, FR-34) gives each a replica in prod, Sentinel for the standalone store and a scripted promotion for the history store.
- **Edge replicas.** See DR-6.
- **Node architecture.** The 0.2.0 research and the org ADR-18 mention arm64; ADR-46 makes the nodes x86-64 with multi-arch images. ADR-46 wins.

## Open questions resolved as assumptions

> Assumption (DA-1, meaning of implement): "implement a component" means that the plugin produces and verifies the pull request that changes its code, chart, values, workflow or runbook, proves it as far as local k3d and the offline gates can, and hands the apply to CI, Argo CD or the org App.
> No agent installs anything on a hosted target, which is the 0.2.0 safety model (ADR-8) and the owner's constraint.
>
> Assumption (DA-2, one owning skill per component): every inventoried component has exactly one owning skill, and a skill may own several components. The number of skills is bounded by the prompt-corpus budget (DR-1), not by the number of components.
>
> Assumption (DA-3, scope of the inventory): the 37 components are all the org plan lists that a worker builds or changes.
> Excluded as not worker-built: the AWS account kept only for the domain registration, the legacy repository close-out (E11, human-only), the Doctrine ORM moves (E32, E33), the shard-ready rules (E34), the core-service roadmap (E35) and the QA-agent logic (team-lead plugin). Service application changes remain ordinary tasks that the 0.2.0 plan and review stages already handle.
>
> Assumption (DA-4, no version numbers in skills): skills state rules and name the file that holds a version (`platform/versions.yaml`, the Pulumi provider pins, the profile `versions` block); they never copy a version number, so an add-on bump does not stale a skill.
>
> Assumption (DA-5, phases): the phase of a component is the phase of the org story that builds it; a skill states the phase because the P0 spikes and the P2 enforcement flip change the allowed procedure (for example policy `warn` in P1 and `enforce` from P2).
>
> Assumption (DA-6, operating-system upgrades): until the org plan adds a story, the skill states the only paths that exist: the reinstall script on a node (rehearsal first), the rolling replacement of one server at a time with an etcd snapshot before it, and an escalation to a maintainer for any package or kernel change on a live node. No unattended-upgrade or reboot automation is proposed.
>
> Assumption (DA-7, new gates are additive): any new gate or sub-row is added next to G1 to G8 and R1 to R4 and RS without renumbering them; a new `not run` reason is added only when no existing reason fits.
>
> Assumption (DA-8, Epic 8 placement): the delta work is additive like 0.2.0 Epic 4 and lands before Story 5.4 and before the Epic 5 cutover, so the meta-guides list every skill once.
>
> Assumption (DA-9, ids): the delta bundle continues the 0.2.0 numbering: 0.2.0 FR-41, 0.2.0 NFR-22, 0.2.0 ADR-46 (the 0.2.0 bundle has ADR-1 to ADR-45 without ADR-35), AM-30, Epic 8, and readiness findings from IR-55 because IR-48 to IR-54 are already used (DR-14).
