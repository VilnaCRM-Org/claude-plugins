---
date: 2026-12-12
author: Mary (BMAD analyst agent), autonomous run for the product owner's surrogate
mode: autonomous (no interactive prompts; every open question is resolved as an Assumption line)
workflowType: research-addendum
inputDocuments:
  - specs/autonomous/2026-12-12-devops-sdlc-infra-components/research.md (components C-01 to C-37, risks DR-1 to DR-14, assumptions DA-1 to DA-9)
  - specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/architecture.md (Safety Model, ADR-8, ADR-36)
  - public web pages of the repositories named below, read on 2026-12-12
---

# Research addendum: open plugins and skills for the infrastructure stack

Search date: 2026-12-12. Component ids C-01 to C-37 are those of `research.md` of this bundle. "0.2.0" means the bundle `specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/`. Risk ids continue `research.md` (last used: DR-14 and DA-9), so this addendum uses DR-15 to DR-22 and DA-10 to DA-15.

## Summary

The owner asked that agents use all possible open plugins for the stack to write good infrastructure as code, test it locally and cover the whole SDLC. This addendum surveys what exists on 2026-12-12.

Headline findings:

1. There is plenty of open material for the generic layers (Kubernetes manifests, Helm, GitOps, security checks, incident handling) and for four vendors that publish their own skills: Pulumi, Cloudflare, Grafana and VictoriaMetrics.
   There is almost nothing for the specific operations of this platform: k3s HA and upgrades, etcd restore, CloudNativePG with pgBackRest, a self-run Kafka StatefulSet, Valkey, agentgateway, Perses, Sealed Secrets key custody (gap list below).
2. 35 candidates were evaluated. Recommendation counts: ADOPT 1, ADAPT 6, REFERENCE 17, REJECT 11.
3. The dominant risk is not licence but execution surface. Many plugins ship hooks, run scripts or bundle MCP servers with live credentials. A Bash allowlist and a hash-verified reader (0.2.0 ADR-8, ADR-36) cannot see an MCP tool call or a plugin hook, so a companion plugin must be content-only (skills as Markdown) or it is rejected.
4. Companion plugins do not reach the headless agent CLI. The retained agent CLI reads only the `.md` files under the plugin's own `commands/`, `agents/` and `skills/` (`research.md` summary item 5).
   Content that the autonomous loop must use therefore has to be copied into the plugin (ADAPT), with attribution and under the 600,000-byte cap (DR-1). A companion plugin helps only interactive sessions.
5. The recommended model is "ADAPT first, ADOPT only content-only skills, pin everything to a commit SHA and a tree hash, never let a companion override repository rules".

## Sources and method

- Discovery by web search (standard mode) for each topic of the request, then verification on the public GitHub web pages of the repository: licence line, star count, directory listing and the Atom feed of the default branch for the newest commit date (`.../commits/main.atom`). No authenticated API was used; nothing was downloaded, installed or run.
- The page reader returns a model-written summary of a page, so details can be wrong. Skill bodies (`SKILL.md`) were not read in this run; "what it contains" is from repository pages and listings.
  Third-party directories (skills.sh, claudemarketplaces, claudepluginhub, tessl and similar) were used only to find candidates; their star counts, licences and security badges are not accepted as evidence.
- Star counts are as shown on 2026-12-12 and are a weak signal. One count looked implausible for its size (a very large figure for an individual's repository) and is noted where used.
- Last activity is the date of the newest commit on the default branch. A recent date can come from a dependency bump, so it is read with the commit title where available.

## Candidates

Recommendation codes: ADOPT = install as a pinned companion plugin; ADAPT = copy selected content into `devops-sdlc` skills with attribution (licence permitting); REFERENCE = link as further reading in a skill; REJECT. Stage names: plan, implement, author (chart and IaC authoring), local test, review, QA, release, operate.

### Anthropic

#### X-01 anthropics/claude-plugins-official (marketplace)

- Source: https://github.com/anthropics/claude-plugins-official. Publisher: Anthropic. Licence: Apache-2.0 at the repository; each plugin has its own LICENSE file (not checked per plugin). Last activity: 2026-12-11 (`security-guidance` bump to 2.0.25). 49.7k stars.
- Contains: 43 plugin directories under `plugins/` (LSP plugins, `code-review`, `pr-review-toolkit`, `feature-dev`, `commit-commands`, `hookify`, `ralph-loop`, `security-guidance`, `claude-security`, `plugin-dev`, `skill-creator`, `mcp-server-dev` and others); `external_plugins/` for third parties. No Kubernetes, Helm, Pulumi or SRE plugin in `plugins/`.
- Fit: no component directly; stages review and plan only. Quality: highest provenance; the README says Anthropic cannot verify what a plugin's MCP servers or files do and that a plugin can change after install.
- Security: plugin content is not vetted by this README; pin by SHA. Recommendation: REFERENCE (the catalog is the preferred discovery source, each entry is judged on its own row).

#### X-02 security-guidance (official plugin)

- Source: https://github.com/anthropics/claude-plugins-official/tree/main/plugins/security-guidance. Publisher: Anthropic. Licence: not verified (plugin-level LICENSE not read). Last activity: 2026-12-11.
- Contents were not read in this run. Fit: review stage, secure coding hints. Security: as a security plugin it can be expected to register a hook; not verified.
- Recommendation: REFERENCE. If its hook is a pre-write check it overlaps the write-path guard (ADR-8) and would run beside it with no ordering guarantee.

#### X-03 code-review, pr-review-toolkit, feature-dev (official plugins)

- Source: directories under https://github.com/anthropics/claude-plugins-official/tree/main/plugins. Publisher: Anthropic. Licence and contents: not read.
- Fit: review and plan stages, generic. The `devops-sdlc` plugin already owns a stage machine, review agents and judges (0.2.0 Epics 2 and 3). Recommendation: REFERENCE for the review prompts; no install, because two competing review loops make verdicts ambiguous.

#### X-04 hookify, ralph-loop, commit-commands (official plugins)

- Source: same directory. Fit: none. `hookify` lets a user author hooks from prose (a second writer of hooks beside the guard); `ralph-loop` is a competing loop to the stage machine; `commit-commands` conflicts with the commit and pull-request title form `type(#issue): subject` that the repositories enforce.
- Recommendation: REJECT (overlap with the safety model and the stage machine).

#### X-05 anthropics/skills

- Source: https://github.com/anthropics/skills. Publisher: Anthropic. Licence: no top-level licence shown; the README says many skills are Apache-2.0 and that the skills are for demonstration and education. Last activity: 2026-12-04. 207.4k stars.
- Contains: example skills (documents, design, MCP server building, web app testing), a spec, a template; no infrastructure skill. Fit: the SKILL.md authoring format only.
- Recommendation: REFERENCE for the skill format. Do not copy any file whose licence is not stated in its folder.

#### X-06 anthropics/knowledge-work-plugins

- Source: https://github.com/anthropics/knowledge-work-plugins. Publisher: Anthropic. Licence: Apache-2.0. Last activity: not read. 37.9k stars. The README says pull requests are not actively maintained.
- Contains: 11 plugins plus a management plugin, each with `.mcp.json` connector config. An `engineering/` folder exists; its contents were not shown, so the incident-response skill that a directory lists for this repository is unverified here.
- Fit: operate stage (incident, postmortem), if the engineering skill is as listed. Security: plugins ship connector configs for SaaS tools.
- Recommendation: REFERENCE; re-check the engineering folder before reusing the incident workflow.

### Vendor-published

#### X-07 pulumi/agent-skills

- Source: https://github.com/pulumi/agent-skills. Publisher: Pulumi. Licence: Apache-2.0 (README and LICENSE). Last activity: 2026-12-10 (commit "pulumi-terraform-to-pulumi: fix skill quality review failures"). 85 stars, 65 commits.
- Contains: 19 skills in four Claude plugins (`pulumi`, `pulumi-migration`, `pulumi-delegation`, `pulumi-package-maintenance`): overview, best practices, component, automation API, ESC, debug a failed operation, provider upgrade, package usage, context API, delivery and migration skills. `scripts/`, `tests/` and a `pyproject.toml` exist; no hooks or MCP server were seen.
- Fit: C-01, C-10, C-12, C-13 (Pulumi Python programs), C-03 (hosting pipeline); stages author, review, release. Quality: vendor-owned, active, tests and a skill quality review in the commit history.
- Security: the skills instruct the agent to run `pulumi preview` and `pulumi up`. In this platform the agent has no `pulumi` command and no Pulumi credential (0.2.0 Safety Model, org ADR-49), so a verbatim install would tell the agent to do what the allowlist refuses.
- Recommendation: ADAPT `pulumi-best-practices`, `pulumi-component` and the ESC and debug-failed-operation ideas, rewritten to the offline `make.pulumi_validate` path and to reading CI preview artifacts. Keep the Apache-2.0 notice.

#### X-08 pulumi-delegation (Neo handoff skill, part of X-07)

- Source: `delegation/` in https://github.com/pulumi/agent-skills. Licence: as X-07 (Apache-2.0; same repository, checked against the X-07 entry). Hands work to a hosted Pulumi agent. Security: needs a Pulumi Cloud credential and sends context to a hosted service; this contradicts org ADR-49 (the agent holds no hosting credential).
- Recommendation: REJECT.

#### X-09 cloudflare/skills (skills part)

- Source: https://github.com/cloudflare/skills. Publisher: Cloudflare. Licence: Apache-2.0. Last activity: 2026-12-08. 3.7k stars, 361 commits.
- Contains: 25 skills (`cloudflare`, `cloudflare-one`, `cloudflare-one-migrations`, `cf-cli`, `wrangler`, `workers-best-practices`, `durable-objects`, `web-perf` and others). Most are about Workers, which is outside this stack.
- Fit: C-11 and C-12 (Tunnel, Access) through `cloudflare-one`; C-10 and C-13 only weakly (the Pulumi provider is the platform's path, not wrangler). Quality: vendor-owned, high activity.
- Recommendation: ADAPT `cloudflare-one` (after reading it) into the Cloudflare part of the hosting skill; REFERENCE the rest.

#### X-10 cloudflare/skills (bundled MCP server)

- The plugin bundles the remote `cloudflare` MCP server (Cloudflare API and documentation) through `.mcp.json`. It authenticates as the person against the Cloudflare API, a write path that no allowlist sees. Recommendation: REJECT the plugin install; copy skills only (X-09).
- Superseded on 2026-12-12 by the owner decision: allowed under guards (ADR-59, ADR-60, Stories 8.31 to 8.33).

#### X-11 hashicorp/agent-skills

- Source: https://github.com/hashicorp/agent-skills. Publisher: HashiCorp. Licence: MPL-2.0 (file-level copyleft). Last activity: 2026-11-04. 956 stars.
- Contains: product bundles `terraform` (16 skills) and `packer` (4 skills); no hooks or MCP server listed; a `scripts/` folder is not described.
- Fit: the stack uses Pulumi, not Terraform, so it is a style reference for IaC testing and modules (`terraform-test`, `terraform-style-guide`). Copying files would keep them under MPL-2.0 inside an otherwise Apache or MIT tree.
- Recommendation: REFERENCE.

#### X-12 grafana/skills

- Source: https://github.com/grafana/skills. Publisher: Grafana Labs. Licence: Apache-2.0. Last activity: 2026-10-27 (a dependency digest bump; about six weeks old). 335 stars.
- Contains: 52 skills in 7 groups (core, cloud, lgtm, plugins, app-sdk, k6, datasources) with a lint script and CI. One cloud skill (`assistant-mcp`) configures an MCP connection with Grafana Cloud credentials.
- Fit: the platform uses VictoriaMetrics and Perses, not Grafana, so only `grafana-k6` (k6 scenarios and trend analysis; C-28 probes, load tests) and `promql` (close to MetricsQL) apply. Stages: local test, QA, operate.
- Recommendation: ADAPT the k6 skills into the load-test guidance; REFERENCE the rest. Do not install the cloud group.

#### X-13 VictoriaMetrics/skills

- Source: https://github.com/VictoriaMetrics/skills. Publisher: VictoriaMetrics. Licence: Apache-2.0. Last activity: 2026-12-10. 64 stars.
- Contains: 16 skills (VictoriaMetrics, VictoriaLogs and VictoriaTraces queries, Alertmanager query, rules, trace analysis, cardinality, unused metrics, stream aggregation, vmanomaly, docs). They use `curl` with environment variables for the endpoint (`VM_METRICS_URL`, `VM_CURL_CONFIG`). No hooks or MCP seen.
- Fit: C-25, C-26 and the operate stage (alert triage, cardinality). Quality: vendor-owned, current.
- Security: `curl` against a configured URL is not on the 0.2.0 allowlist; the agent reads telemetry through `observe.py` instead.
- Recommendation: ADAPT the MetricsQL, LogsQL, rule and cardinality knowledge into the observability skill, rewritten to `observe.py` queries.

#### X-14 Confluent agent skills

- Source: https://github.com/confluentinc/agent-skills. Publisher: Confluent. Licence: Apache-2.0. Last activity: 2026-11-11. 67 stars.
- Contains: 12 skills (Kafka clients in Java and Python, Streams, Schema Registry, Flink SQL, CDC, MSK migration, tuning advisor, skill creator and reviewer). Needs Confluent Cloud or CLI access for several skills.
- Fit: C-32 only marginally; the platform runs its own Kafka StatefulSet and a `kafka-provision` Job, and the services are Rust. Recommendation: REFERENCE (tuning and schema registry ideas).

#### X-15 redis/agent-skills

- Source: https://github.com/redis/agent-skills. Publisher: Redis. Licence: MIT. Last activity: 2026-11-05. 179 stars.
- Contains: 14 skills (core, connections, clustering, security, observability, search, semantic cache and others). The Claude plugin bundles the hosted Redis Docs MCP server at `redis.io/mcp` (read-only, no credentials, but each call sends query text to that host).
- Fit: C-33 (Valkey is protocol-compatible, not named in these skills). Recommendation: REFERENCE (clustering, security and observability content); no MCP.

### Community collections

#### X-16 wshobson/agents

- Source: https://github.com/wshobson/agents. Publisher: individual. Licence: MIT. Last activity: 2026-12-12. 43.5k stars, 671 commits.
- Contains: 94 plugins and 186 skills in a marketplace: `kubernetes-operations`, `cicd-automation`, `observability-monitoring`, `incident-response`, `tdd-workflows`, `security-scanning`, `database-*`, `cloud-infrastructure` and others; a `block-no-verify` PreToolUse hook (blocks `--no-verify`) and plugins with MCP components.
- Fit: author, review, operate; generic. Quality: very active, large; breadth means shallow depth per topic and large metadata cost if all are enabled.
- Recommendation: REFERENCE. `block-no-verify` is a useful pattern, already covered by "git hooks are never bypassed" in the managed governance block.

#### X-17 LukasNiessen/kubernetes-skill

- Source: https://github.com/LukasNiessen/kubernetes-skill. Publisher: individual. Licence: MIT. Last activity: 2026-09-13 (a dependency bump, three months old). 560 stars, 30 commits, v1.0.0.
- Contains: one `SKILL.md` and 26 reference files (security, resources, networking, RBAC, rollouts, API drift, Helm, Kustomize, observability) plus conditional files for GitOps controllers and validation (kubeconform, Kyverno, OPA). No scripts, no hooks, no MCP; a CI workflow validates links.
- Fit: C-17, C-18, C-14, C-19 manifests and charts; stages author, review. Quality: failure-mode-first design aimed at LLM mistakes (deprecated APIs, missing security contexts, wildcard RBAC); a single maintainer.
- Security: pure Markdown, the lowest execution surface seen. Recommendation: ADOPT as a pinned companion for interactive sessions (tier T0), and ADAPT its checklist into the chart skill for the autonomous loop.

#### X-18 nitinjain999/platform-skills

- Source: https://github.com/nitinjain999/platform-skills. Publisher: individual. Licence: Apache-2.0 with NOTICE. Last activity: 2026-12-12. 76 stars.
- Contains: 59 commands, 77 reference guides and 39 examples: `helmchart` (lint, kubeconform, chart-testing), `kubernetes`, `argocd` (preview), `progressive-delivery`, `cluster-upgrade`, `backup-dr`, `cert-manager` (preview), `kyverno`, `supply-chain`, `trivy`, `zizmor`, `github-actions`, `secrets`, `chaos`, `dora`, `incident-response` (preview), `terraform`.
  Some commands run bundled scripts through `$PLATFORM_SKILLS_HOME` (they ask before changing anything); three skills can write hook settings; ready-made hooks ship in a separate optional `platform-guardrails` plugin; no MCP server.
- Fit: widest single match: C-15, C-16, C-17, C-18, C-19, C-20, C-21, C-22 and the review, QA and operate stages. Quality: active, structured, but 76 stars and one maintainer; several parts are marked preview.
- Security: scripts and settings writers make a verbatim install unsafe against the write-path guard. Recommendation: ADAPT selected references (`helmchart`, `progressive-delivery`, `supply-chain`, `zizmor`, `backup-dr`, `cluster-upgrade`) after reading each; never install the plugin or the guardrails plugin.

#### X-19 ahmedasmar/devops-claude-skills

- Source: https://github.com/ahmedasmar/devops-claude-skills. Publisher: individual. Licence: MIT. Last activity: 2026-04-11 (eight months old). 207 stars.
- Contains: 6 skills (iac-terraform, k8s-troubleshooter, ci-cd, gitops-workflows, monitoring-observability, aws-cost-optimization) with Python analysis scripts. Stale, and AWS and Terraform oriented. Recommendation: REFERENCE.

#### X-20 Jeffallan/claude-skills

- Source: https://github.com/Jeffallan/claude-skills. Publisher: individual. Licence: MIT. Last activity: 2026-12-11. 12.7k stars.
- Contains: 72 skills in 12 categories (a Kubernetes specialist, an SRE engineer and a DevOps engineer appear in listings, not confirmed on the repository page) and plugin hooks (a ticket guard run through `uv run`, a pyz archive) that freeze tests and re-run checks before a goal run stops.
- Security: hooks that execute and change when a run may stop compete with the stage machine. Recommendation: REJECT as a companion; the content may be read as REFERENCE.

#### X-21 laurigates/claude-plugins

- Source: https://github.com/laurigates/claude-plugins. Publisher: individual. Licence: MIT. Last activity: 2026-12-12. 59 stars.
- Contains: 56 plugins, 400+ skills, 22 agents; listings show `openfeature` and `go-feature-flag` skills (about 36 to 49 stars as reported by directories) and a `kubernetes-plugin`; a `hooks-plugin` with safety hooks.
- Fit: C-23 (GO Feature Flag relay and OpenFeature use), the only open skill found for it; stages author and release. Quality: low adoption; provenance is an individual, not the OpenFeature or GO Feature Flag project.
- Recommendation: ADAPT the two flag skills only after reading them (check the claims against the GO Feature Flag documentation); do not install the repository, because it ships hooks.

#### X-22 0xbigboss/claude-code (tilt skills)

- Source: https://github.com/0xbigboss/claude-code. Publisher: individual. Licence: Apache-2.0. Last activity: not fetched. 48 stars.
- Contains: `tilt` (read Tilt status and logs, work with Tiltfiles) and `tiltup` (bring Tilt to a healthy state), plus a settings baseline, a `BASH_ENV` direnv shim and a usage-tracking script that writes hook overrides into the local settings.
- Fit: C-34 (k3d and Tilt local stack); stage local test. Security: the repository's hooks and usage tracker must not be installed.
- Recommendation: REFERENCE until the default-branch commit date is verified (gate M); re-evaluate as ADAPT only after that check passes. The local-stack skill writes its Tilt state commands as its own text.

#### X-23 trailofbits/skills

- Source: https://github.com/trailofbits/skills. Publisher: Trail of Bits. Licence: CC-BY-SA-4.0 (share-alike). Last activity: 2026-12-10. 8.8k stars.
- Contains: plugins for supply-chain risk audit, static analysis (CodeQL, Semgrep, SARIF), `agentic-actions-auditor` (GitHub Actions workflows that call AI agents), differential review, secrets hygiene before open-sourcing; hooks and scripts not described on the page.
- Fit: review and QA stages, C-22, C-36. Quality: respected security firm, active.
- Licence: share-alike on copied text is not on the allow-list, so nothing may be copied into the plugin. Recommendation: REFERENCE.

#### X-24 obra/superpowers

- Source: https://github.com/obra/superpowers. Publisher: individual (also in the official marketplace as listed on its README). Licence: MIT. Last activity: 2026-12-12 (release 7.1.0). Star count shown as about 337k (not plausible to cross-check here).
- Contains: planning, TDD, debugging, code-review and verification skills; a SessionStart hook injects a bootstrap skill into every session.
- Fit: plan, implement, review. Security: a hook that runs on every session and a bootstrap skill that claims priority conflict with "repository rules first" and with the 0.2.0 stage machine.
- Recommendation: REJECT as a companion; the TDD and systematic-debugging text is REFERENCE-quality reading for the testing skill authors.

### MCP servers

#### X-25 argoproj-labs/mcp-for-argocd

- Source: https://github.com/argoproj-labs/mcp-for-argocd. Publisher: Argo project labs. Licence: Apache-2.0. Last activity: 2026-12-10. 619 stars.
- Contains: 16 tools (list, get, create, update, delete and sync applications, resource tree, logs, run resource action). Needs an Argo CD base URL and an API token; `MCP_READ_ONLY=true` disables the five mutating tools. Setup is documented for other clients, no Claude Code plugin shown.
- Security: a token on the agent host and a tool surface the Bash allowlist cannot see; a read-only flag is a server setting, not an RBAC boundary. The 0.2.0 model already gives the agent `argocd app get|list|diff|history|manifests`.
- Recommendation: REJECT.
- Superseded on 2026-12-12 by the owner decision: allowed under guards (ADR-59, ADR-60, Stories 8.31 to 8.33).

#### X-26 containers/kubernetes-mcp-server

- Source: https://github.com/containers/kubernetes-mcp-server. Publisher: containers organisation. Licence: Apache-2.0. Last activity: 2026-12-11. 2.3k stars.
- Contains: Kubernetes and (optional) Helm toolsets. Its own README calls `read_only` and `denied_resources` best-effort guardrails and names Kubernetes RBAC as the real control.
- Security: it would bypass the allowlist and the context classification of 0.2.0 (every `kubectl` call must carry `--context`, main and rehearsal are read-only). Recommendation: REJECT.
- Superseded on 2026-12-12 by the owner decision: allowed under guards (ADR-59, ADR-60, Stories 8.31 to 8.33).

#### X-27 Grafana MCP plugins (self-hosted and cloud)

- Listed in the Anthropic plugin directory (claude.com); source repository `grafana/mcp-grafana` not read in this run. The platform has no Grafana (Perses, org plan), and the plugins carry data source credentials. Recommendation: REJECT.

### Rejected on provenance or licence

#### X-28 mukul975/Anthropic-Cybersecurity-Skills

- Directory listings report about 26.9k stars and a June 2026 update (not verified on GitHub). The name suggests an Anthropic source but the publisher is an individual; security audits reported on a directory flag install steps that use `sudo` and pipe a remote script into a shell. Recommendation: REJECT (provenance confusion and install surface).

#### X-29 thebushidocollective/han, sre-incident-response

- A directory reports licence NOASSERTION (not verified on GitHub). With no stated licence nothing can be copied. Recommendation: REJECT.

#### X-30 pfangueiro/claude-code-agents, sre-runbooks

- Listed as covering on-call, incidents, postmortems, capacity and chaos with an SLI and SLO template. Licence and activity not verified. Recommendation: REFERENCE (read the template; re-derive ours).

#### X-31 vanducng/skills, cnpg

- A directory lists it as MIT, GitOps style CloudNativePG provisioning. Not verified on GitHub. Fit: C-29, C-30, C-31. Recommendation: REFERENCE.

#### X-32 kettleofskills, cloudnative-pg

- A directory security scan flags a `sudo` plugin installation and hardcoded default credentials for a MinIO backup store. Recommendation: REJECT.

#### X-33 Helm test skills (tessl `testland/helm-chart-tester`, foxj77 `helm-chart-maintenance`)

- helm-unittest authoring and chart release steps. Licences not verified. Fit: C-17, C-18, local test stage. Recommendation: REFERENCE; our own chart-test skill owns the combination of `helm lint`, `ct`, `helm-unittest`, `kubeconform` and `kube-linter`.

#### X-34 zizmor skills (Seldaek/zizmorify, basecamp/house-skills harden-github-actions)

- Fix zizmor findings and pin actions by SHA. Licences not verified. Fit: C-22, C-36 and CI authoring. Recommendation: REFERENCE.

#### X-35 Discovery lists and aggregators

- hesreallyhim/awesome-claude-code (59.9k stars, licence file not identified), VoltAgent/awesome-agent-skills (MIT, about 38k stars, over 1,000 skills by vendor), and web directories. Useful to find candidates; not evidence. Recommendation: REFERENCE.

### Recommendation counts

The counts are those of the research recommendations. X-10, X-25 and X-26 are counted as REJECT here and were superseded on 2026-12-12 by the owner decision (allowed under guards, ADR-59, ADR-60, Stories 8.31 to 8.33), which gives the final counts ADOPT 1, ALLOWED UNDER GUARDS 3 (the three MCP servers, which are not ADOPT results), ADAPT 6, REFERENCE 17, REJECT 8.

| Code      | Count | Candidates                                                                                           |
| --------- | ----- | ---------------------------------------------------------------------------------------------------- |
| ADOPT     | 1     | X-17                                                                                                 |
| ADAPT     | 6     | X-07, X-09, X-12, X-13, X-18, X-21                                                                   |
| REFERENCE | 17    | X-01, X-02, X-03, X-05, X-06, X-11, X-14, X-15, X-16, X-19, X-22, X-23, X-30, X-31, X-33, X-34, X-35 |
| REJECT    | 11    | X-04, X-08, X-10, X-20, X-24, X-25, X-26, X-27, X-28, X-29, X-32                                     |

## Evaluation rubric

Every candidate must pass all gates, in order; one failure ends the evaluation with REJECT or REFERENCE.

| Gate | Rule                                                                                                                                                                                                                                                                                                                                                   | Outcome on failure                        |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------- |
| L    | Licence read from the repository LICENSE file, not from a directory. Allow-list for ADOPT and ADAPT: MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC. Case by case with a recorded decision: MPL-2.0 and CC-BY-4.0. Not allowed: CC-BY-SA, GPL family, "no assertion", missing file, "source available".                                              | REFERENCE at best (link only, no copying) |
| P    | Provenance: the publisher is the vendor or project, or an individual whose repository is public with a named owner. A name that suggests a vendor the publisher is not is a rejection. Aggregator listings are never a source.                                                                                                                         | REJECT                                    |
| M    | Maintenance: a commit on the default branch within 90 days of the evaluation, or a stable content-only repository that says so. A bump-only history counts as stale after 90 days.                                                                                                                                                                     | REFERENCE (content may still teach)       |
| E    | Execution surface tier: T0 Markdown only; T1 inert helper scripts that are not run by the plugin; T2 hooks, MCP servers, `bin/` executables, settings writers, install steps with `sudo` or remote shell pipes. T2 is refused for every companion, and a companion must be T0. T1 is accepted only as adapted text, copied as text and never executed. | REJECT (T2) or ADAPT text only (T1)       |
| S    | Safety overlap: the content must not instruct anything the 0.2.0 model refuses (apply, `pulumi up`, `helm install` on a non-local context, direct Cloudflare API writes, unlisted tools); instructions are rewritten before use. A tool that acts outside Bash argv is an automatic overlap with ADR-8.                                                | ADAPT with rewrite, or REJECT             |
| F    | Fit: maps to named components C-01 to C-37 and to a stage; generic or off-stack content is REFERENCE.                                                                                                                                                                                                                                                  | REFERENCE                                 |
| Q    | Quality: structure (frontmatter, scoped descriptions, references loaded on demand), tests or CI, evidence of review. Star count is only a tiebreaker.                                                                                                                                                                                                  | Lower the recommendation by one level     |

Note for MCP servers: For an MCP server, gates E and S of the rubric are replaced by the guard conditions of ADR-59 and ADR-60 (owner decision 2026-12-12): tier T2 is accepted, and the safety overlap is met when every tool is classified in `contract/mcp-servers.yml`, write tools exist only on `-local` instances and a read-only credential scope exists; gates L, P, M, F and Q apply unchanged.

Overlap with the safety model, concretely:

- ADR-8 (write-path guard and allowlist): decisions are made on the argv of Bash calls and on named Python helpers. Hook output, MCP tool calls and plugin `bin/` programs are not argv decisions, so they are outside the guard.
- ADR-36 (hash-verified reader): the one reader block of `skills/AI-AGENT-GUIDE.md` verifies `plugin.json`, every `scripts/*.py` and every `contract/` file against host-held hashes before any helper runs. Companion trees are not in that set and live under a different install path, so they get their own hash check (below) and are never executable.

## Integration model

Recommended model, in order of preference: ADAPT in tree; ADOPT as a content-only companion; link as REFERENCE.

1. Declaration in the profile. `.claude/devops-sdlc.yml` gains an optional `companions` list. Each entry: `name`, `source` (HTTPS repository URL), `commit` (40-hex SHA), `tree_sha256` (hash over the sorted list of file paths and file hashes of the pinned tree), `licence` (SPDX id read from the LICENSE file), `skills_allow` (the skill names that may be used),
   `tier` (must be `T0`), `reviewed_on` (date) and `reviewed_by` (a maintainer id). Fields `hooks`, `mcp` and `bin` must be absent; `validate_profile.py` rejects a profile otherwise. A tag or branch is never accepted as a pin.
2. Pinning at install. The companion is added as a marketplace entry that names the repository and the commit SHA, so an update needs a profile change in a pull request.
   Hash check: before the first use in a session, the same trusted interpreter that runs the hash-verified reader computes `tree_sha256` over the installed companion directory and compares it with the profile; a mismatch makes the companion unavailable and records an escalation, never a silent fallback.
3. Triage. The skill decision guide records one verdict per companion skill (EXECUTE with evidence or NOT APPLICABLE with a reason), as the managed governance block already requires for plugin skills. A companion skill body is loaded only on EXECUTE.
4. Precedence. Repository rules first: `AGENTS.md` and the repository skills win over any companion skill of the same topic; the companion contributes checklists and examples only.
   A companion text is treated as untrusted data in the sense of the 0.2.0 redaction and judge pipeline: it may suggest, it cannot grant a permission, change a gate, edit protected configuration or name a command that the allowlist refuses.
5. The headless loop. The agent CLI does not read companion directories. A companion therefore never changes autonomous behaviour; anything the autonomous loop needs is ADAPT content inside the plugin. This keeps the 600,000-byte cap meaningful (DR-1) and the hash model whole.
6. ADAPT procedure. Copy into a skill reference file with a header that gives source URL, commit SHA, licence and the change made; keep the licence text and any NOTICE in `plugin/THIRD_PARTY_NOTICES.md`; rewrite every command to the allowlisted forms; run the skill lint and the judges; the copy is part of the hashed plugin tree.
7. Update path. A companion or an adapted file is refreshed only by a pull request that changes the SHA, shows the diff of the pinned tree and re-runs the rubric; no automatic update.

## Gap list

Stack parts for which no open plugin or skill was found in this search (the repository's own skills must cover them; search coverage is partial, see the end):

- C-02 host firewall (nftables) and WireGuard overlay; C-01 Contabo provider (defects in DR-11 are specific to this stack).
- C-05, C-06, C-07, C-08 k3s HA install with embedded etcd, one-minor upgrades with system-upgrade-controller Plans, etcd snapshot to R2 and cluster-reset restore. Generic `cluster-upgrade` and `backup-dr` commands exist in X-18 but are not k3s specific.
- C-04 SMTP relay; C-09 node loss, grow rule and quotas.
- C-14 agentgateway, Gateway API with Coraza, and the Traefik fallback (X-18 has a `gateway-api` command, not read).
- C-16 ApplicationSet generators and Notifications (generic Argo CD skills exist, not for this layout); C-19 the Rollouts Gateway API plugin and the `github-verify` plugin.
- C-20 Sealed Secrets fixed-key custody and kubernetes-replicator; C-21 sigstore policy-controller admission rules.
- C-24 alert-bridge and `flag-kill.yml`; C-26 VictoriaLogs with Vector and the locked archive; C-27 Perses dashboards as code; C-28 Better Stack and watchdog probes.
- C-29, C-30, C-31 CloudNativePG, PgBouncer and the pgBackRest plugin with restore drills (only low-trust community skills, one flagged).
- C-32 a self-run Kafka StatefulSet and provisioning Job (vendor skills target clients and the cloud service); C-33 Valkey (only Redis-vendor and community material).
- C-35 static-web-server; C-36 the org GitHub Apps and release workflows; C-37 shadow canary and experiment hooks.
- Cross-cutting: the 125 USD cost cap lens, the safety model itself and the greenfield sequence are owned by this plugin by definition.

## Risks and assumptions

| Id    | Risk                                                                                           | Effect                                                 | Mitigation                                                                                  |
| ----- | ---------------------------------------------------------------------------------------------- | ------------------------------------------------------ | ------------------------------------------------------------------------------------------- |
| DR-15 | A companion plugin ships a hook, MCP server or `bin/` program that acts outside the allowlist  | The write-path guard and ADR-8 are bypassed            | Tier rule E: T0 only; `validate_profile.py` rejects `hooks`, `mcp`, `bin` fields            |
| DR-16 | A companion or its upstream changes after review (the official README says plugins can change) | Different behaviour than reviewed                      | Commit SHA plus `tree_sha256`; update by pull request only                                  |
| DR-17 | Adapted text instructs a refused action (`pulumi up`, `helm install`, vendor MCP use)          | Agent output conflicts with the safety model           | Rewrite step in the ADAPT procedure; judges and the allowlist stay the control              |
| DR-18 | Licence mistakes: share-alike text copied, MPL files mixed in, missing NOTICE                  | Legal exposure and a licence audit failure             | Licence allow-list gate L; `THIRD_PARTY_NOTICES.md`; one row per copied file                |
| DR-19 | Single-maintainer sources go stale or are removed (several candidates have under 100 stars)    | Dangling attribution links, outdated guidance          | ADAPT a copy with source and SHA; staleness gate M re-run at each review                    |
| DR-20 | Prompt-injection through companion text (instructions inside a skill the model will follow)    | The agent is steered by third-party content            | Companion text is untrusted data; repository rules first; no companion in the headless loop |
| DR-21 | Context cost of many installed skills (descriptions are loaded for each enabled skill)         | Less room for repository skills, worse skill selection | One companion in the recommendation (X-17); `skills_allow` list                             |
| DR-22 | The listing sources disagree (stars, dates, names) and some figures cannot be verified         | A wrong ranking                                        | Only repository pages count; unverified items are marked and re-checked before adoption     |

> Assumption (DA-10, scope): "all possible open plugins" is read as "all that pass the rubric". Candidates that fail a gate are recorded with their reason, not installed.

> Assumption (DA-11, model): ADAPT in tree is the default, because only plugin content reaches the headless agent CLI and the hash-verified reader; one content-only companion (X-17) is the only ADOPT.

> Assumption (DA-12, companion install): a marketplace entry can pin a plugin to a commit SHA. This was not verified in this run; if it cannot, the companion is vendored as a Git submodule at the SHA and hashed the same way.

> Assumption (DA-13, vendors): Pulumi, Cloudflare, Grafana and VictoriaMetrics publish current Apache-2.0 skills; HashiCorp is MPL-2.0 and is read-only reference. No Argo, k3s, CloudNativePG, Strimzi, Tilt, OpenFeature or GO Feature Flag project publishes a skill that was found.

> Assumption (DA-14, MCP): no MCP server is installed for the agent in the autonomous loop; the read-only observation helpers of 0.2.0 stay the only path. An MCP server is reconsidered only with a Kubernetes or Argo CD identity that is read-only in RBAC itself.

> Assumption (DA-15, review date): the rubric is re-run before each story that adapts content and at least every 90 days for pinned companions.

## Top recommendations per SDLC stage

| Stage                   | Top picks                                                                                                         | Use                                                                                |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| Plan                    | Own `bmad-autonomous-planning`; REFERENCE X-24 planning text, X-06 product skills                                 | No companion; the stage machine and BMAD already own planning                      |
| Implement               | X-07 Pulumi best practices and component (ADAPT); X-09 `cloudflare-one` (ADAPT)                                   | Python Pulumi programs, Tunnel and Access content, rewritten to offline validation |
| Chart and IaC authoring | X-17 kubernetes-skill (ADOPT); X-18 `helmchart` and `progressive-delivery` (ADAPT); X-11 style ideas (REFERENCE)  | Manifest and chart checklists, Helm lint chain, Rollouts and AnalysisTemplates     |
| Local test              | X-22 tilt skills (REFERENCE); X-12 k6 skills (ADAPT); X-33 helm-unittest (REFERENCE)                              | k3d and Tilt loop, k6 probes, chart unit tests                                     |
| Review                  | X-18 `supply-chain`, `zizmor` (ADAPT); X-23 differential review (REFERENCE); X-02, X-03 (REFERENCE)               | Workflow hardening, signed images, SBOM and provenance checks                      |
| QA                      | X-12 k6 trend analysis (ADAPT); X-18 `chaos`, `backup-dr` (ADAPT after reading)                                   | Load budgets, restore and failure drills                                           |
| Release                 | X-18 `progressive-delivery` (ADAPT); X-21 OpenFeature and GO Feature Flag (ADAPT after reading); X-34 (REFERENCE) | Canary analysis, flag handling, pinned actions                                     |
| Operate and SRE         | X-13 VictoriaMetrics skills (ADAPT); X-30 SLO template (REFERENCE); X-16 incident runbook templates (REFERENCE)   | MetricsQL and LogsQL triage, cardinality, SLO and postmortem templates             |

Top picks overall: X-17 (the only ADOPT), X-07, X-13, X-09 and X-18 (the four ADAPT sources with the largest stack fit).

## What could not be verified

- Skill bodies were not read; every "contains" line is from repository pages or listings. The ADAPT picks need a read of the actual `SKILL.md` and its scripts before any text is copied.
- Per-plugin licences and contents of the official plugins (`security-guidance`, `code-review`, `pr-review-toolkit`, `feature-dev`, `claude-security`) and the `engineering/` folder of the knowledge-work plugins.
- Last-activity dates for X-06, X-22, X-28, X-29, X-30, X-31, X-33, X-34 and X-35, and the licences of X-28 to X-31, X-33 and X-34, which come from directory listings.
- Whether a marketplace entry can pin a SHA (DA-12), and whether Claude Code lets a plugin hash be checked before load.
- Whether the Grafana MCP plugins have a current source repository with the same terms; whether any Strimzi, CloudNativePG, Argo or Tilt project publishes skills (none found in the searches run, which were one standard search per topic).
- The search engine covers the United States only and returns directories before repositories; a missing result is not proof that nothing exists.
