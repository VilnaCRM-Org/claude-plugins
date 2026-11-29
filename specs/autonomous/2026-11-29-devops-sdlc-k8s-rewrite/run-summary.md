# Run Summary: Kubernetes-native `devops-sdlc` Plugin Planning

## Task Framing

Rewrite the `devops-sdlc` Claude Code plugin (`plugins/devops-sdlc`, 0.1.0) for a Kubernetes-native VilnaCRM platform. This is phase 1 of the roadmap 0 prep, 1 devops-sdlc for k8s, 2 local platform on k3d and Tilt, 3 test environment on EKS with GitOps, 4 the `sdlc-team-lead` plugin, 5 production with canary and A/B rollout, 6 learning loop. The rewritten plugin is the worker that later builds phases 2, 3 and 5 and that the team lead dispatches in phase 4. Planning ran autonomously: the main agent acted as the product owner's surrogate at every BMAD gate and recorded each decision inline as an `> Assumption:` line. The product owner's requirements of 2026-11-29 were binding and were not re-opened.

- Bundle path: `specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/` in the `claude-plugins` repository (`/home/user/claude-plugins/specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/`)
- Artifacts: `research.md`, `product-brief.md`, `prd.md`, `architecture.md`, `epics.md`, `implementation-readiness.md`, `run-summary.md`
- Mode: specs only, no code was written or changed outside this directory

## Inputs

| Input | Use |
| --- | --- |
| Product owner's requirements of 2026-11-29 | binding scope: AWS limited to EKS, S3, CloudFront, Route53 and managed databases; no ECR; GHCR with cosign; Argo CD, Rollouts, GrowthBook with OpenFeature, observability stack; k3d and Tilt on the same charts; zero downtime rules; git and the GrowthBook API as the only write paths; model routing; scale selection; SUCCESS or ESCALATED result; platform contract; reuse over rewrite; re-scope of notification-service #26 and bootstrap-infrastructure #307 |
| `research.md`, `product-brief.md`, `prd.md` of this bundle | produced earlier in the same run; read by the architecture and epics steps |
| `plugins/devops-sdlc` 0.1.0 source and tests | script, test and CI facts (stdlib python3 scripts, `unittest`, 100% coverage gate, redaction modules in `tests/`) |
| `.github/workflows/devops-quality.yml`, `python-quality.yml`, `ci.yml`, `prompt-quality.yml`, `pyproject.toml`, `tools/plugin-quality/lint/` | the repository gates named in the architecture Constraints |
| `specs/autonomous/2026-11-11-rust-backend-sdlc-plugin/` | format and depth reference for the architecture, epics and readiness documents |
| Stored project notes on the team lead plugin and on model routing | consistent with the bundle; the routing note's wording that names Opus for QA is overruled by the binding requirement (Sonnet for QA, Opus for review, the FR/NFR gate and orchestration) |

## Chosen Delivery Scale for This Rewrite

**Enterprise**, computed with the rule of the architecture (Delivery-Scale Selection):

| Signal | Value for this rewrite |
| --- | --- |
| S1 services touched | 1 (the plugin) |
| S2 DB migration | false |
| S3 contract change | breaking for 0.1.0 consumers (JSON profile replaced by YAML, outward statuses `PASSED/FAILED/SKIPPED/BLOCKED` replaced by `SUCCESS/ESCALATED`, agents and skills removed, `do-sdlc-qa` replaced) |
| S4 AWS layer or IAM | false (no Terraform, Pulumi or IAM path changes; the AWS scope is policy text and a check) |
| S5 protected path | false (no protected-config entries; the workflow edits only add steps and lower no threshold) |
| S6 blast radius | true (the plugin and the platform contract are shared components that every later phase, the team lead and every governed repository depend on) |
| S7 planned diff lines | far above 200 (25 script modules, 30 test modules, 10 agents, 21 skills, 8 commands) |

Reason: S6 holds and S3 is breaking, so the rule yields `enterprise` before the size test is reached. Consequences recorded in this bundle: the full chain was produced (research, brief, PRD, architecture, epics, readiness), the `rollout-safety-reviewer` pass is part of the review of Stories 5.6 and 5.12, and the readiness verdict gates the transition to implementation.

## Planning Outcome

- PRD: 39 functional requirements (FR-1 to FR-39) and 20 non-functional requirements (NFR-1 to NFR-20), each with an observable Verification line.
- Architecture: Tech Stack, a Constraints section of about 3,600 characters after round-fix 1 (3,284 before; limit 4,500; first the commit convention `<type>(#<N>): story N.M <title>` with hooks active and no push from Ralph, then the story verification rule naming the plugin repository's quality gates), plugin layout, agent roster with a model per agent, stage flow and state record, result record, delivery-scale rules, the Kubernetes target architecture with mermaid diagrams, the platform contract, the QA gate catalog, the safety model, the profile schema, script contracts, the reuse and migration plan, the degrade matrix, 37 ADRs with alternatives and 21 amendments to the PRD (counts after round-fix 1; 35 and 17 after review round 2, 33 and 13 after round 1).
- Epics: 7 epics, 71 stories, 30 waves (after round-fix 3); every epic ends on a release point (Epics 1 to 4 are purely additive and end on 0.1.x release points; Epic 5 is the cutover epic, Stories 5.1 to 5.4 skill rewrites plus Stories 5.5 to 5.18 agents and commands, released once at its end; Epics 6 and 7 complete the cutover); 346 acceptance criteria (343 before round-fix 3).
- Readiness: 39 of 39 FRs and 20 of 20 NFRs covered; `Verdict: ready`.

## Mechanical Checks Run

- Every FR and NFR id of the PRD appears in the criteria of at least one story, and every id cited by a story exists in the PRD.
- Every story has the three description lines, a criteria block of Given/When/Then lines with requirement ids and exactly one dependency line; every dependency is an earlier story id (acyclic); the wave plan is derived from the graph.
- The architecture Constraints section is about 3,600 characters; the Tech Stack section contains none of the words that make bmalph rewrite the stack commands of `.ralph/@AGENT.md`.
- None of the four bundle documents written in this step contains the blocking-verdict phrase in any spelling.

## Assumptions

All assumptions recorded in the bundle files are repeated here (45 in the first pass, in file order; assumptions added by review round 1 are listed under "Review rounds"). Items 1 to 9 of `research.md` marked A1 to A9 are the binding resolutions; later documents cite them.

### research.md (19)

1. Assumption: the product owner's requirements of 2026-11-29 are binding and are not re-opened. Where two research reports disagreed (Pulumi, QA model, tracker content), the resolution is recorded in "Conflicts between sources" below.
2. Assumption: ingress is Gateway API with Envoy Gateway (not ingress-nginx, which is retired with no further security fixes). Rate limiting stays in the in-house API gateway service, as already decided for notification-service.
3. Assumption: secrets use Sealed Secrets. It has no external dependency, the sealed output is safe to commit to the environments repo, and the AWS secret services are out of scope. Agents never see raw secrets; RDS and DocumentDB passwords generated by Terraform reach the cluster through a documented human or CI step the plugin never performs.
4. Assumption: GrowthBook runs as OSS with an in-house guardrail loop (a ramp Job or an Argo AnalysisRun against Prometheus advances one ladder step only while error rate, latency and business guardrails stay green over a soak window, and sets the rule to 0% through the API otherwise). GrowthBook Enterprise is revisited after the first ramp. One instance per environment because OSS has only the Default environment. Cache control max age is tuned down so a rollback propagates in seconds, and flag evaluation fails closed to off.
5. Assumption: OpenFeature is the application-facing API. Official GrowthBook providers cover Node and web (frontend); Rust and PHP use a thin in-house OpenFeature provider over the GrowthBook SDK or REST payload (community providers `?`). The Node provider needs an explicit `id` attribute besides `targetingKey`, else percentage rollouts silently return the default. Flags are evaluated at the gateway where possible.
6. Assumption: GrowthBook MongoDB is an in-cluster replica set on EBS for local and test, and managed DocumentDB for prod (DocumentDB is a managed database and is on the AWS allowlist).
7. Assumption: Redis runs in-cluster (ElastiCache is not allowed). SQS is replaced by in-cluster Kafka via Strimzi. SES is replaced for local and test by an in-cluster SMTP sink; the production mail provider is a product-owner decision the plugin treats as an SMTP DSN dependency and never chooses.
8. Assumption: VPC, subnets, NAT, IAM roles (IRSA or Pod Identity), KMS for EKS/EBS encryption, the NLB created by a `Service type=LoadBalancer`, EBS volumes and EKS managed node groups are implicit parts of "the EKS cluster itself" and are not separate service choices. No other AWS service is proposed. The existing governance services in `bootstrap-infrastructure` (budgets, cost anomaly, Config, CloudTrail, SNS, Well-Architected evidence) are legacy and are neither extended nor removed by this plugin; their fate is a separate decision.
9. Assumption: promotion is by PR bump (CI opens an environments-repo PR that sets image digest and tag in test values; after analysis and soak a promote PR copies the digest to prod; the org GitHub App merges both). Kargo is deferred.
10. Assumption: Quick Flow when S1 <= 1, no S2 to S6 signal and S7 <= 200 lines. Enterprise when any of S4, S5, S6 holds, or S1 >= 3, or S3 is a breaking contract change. BMad Method otherwise. The rule is deterministic, its thresholds live in the profile and may only be tightened, and a human label `scale:<name>` on the issue may raise but never lower the computed scale.
11. Assumption (A1, Pulumi): Pulumi support stays in maintain-only mode. The plugin keeps `pulumi` as a discoverable engine and keeps a shrunk `python-pulumi` skill for the four existing Pulumi repos (`infrastructure-template`, `bootstrap-infrastructure`, `user-service-infrastructure`, `api-gateway-infrastructure`): validate, review and read-only preview only, no new Pulumi features, no credentialed preview-grant path beyond what read-only preview needs. Terraform/Terraspace is the default and the only engine for new AWS layers (EKS, S3, CloudFront, Route53, managed DBs). Rationale: switching existing repos would mean rewriting thousands of governed lines outside this phase, while dropping Pulumi support would orphan #307. Revisit when #307 is re-read.
12. Assumption (A2, local counter authority): the ledger remains the counter authority the requirement asks to reuse, and every ledger update is mirrored into the sibling-style state comment `<!-- do-sdlc-state -->` on the issue, so the team lead reads one format across workers.
13. Assumption (A3, naming and profile): command prefix stays `do-sdlc` (plugin name `devops-sdlc`, version 0.2.0), because renaming would break installed users for a cosmetic gain. The profile moves to YAML `.claude/devops-sdlc.yml` with `schema_version: 2`, and `do-sdlc-setup` migrates the old JSON profile losslessly.
14. Assumption (A4, sibling mismatches): the plugin adopts the state comment, the run report, the `status: NOT MET` escalation form and the `result: SUCCESS | ESCALATED` vocabulary; PASSED/FAILED/SKIPPED/BLOCKED survive only as internal ledger stage states and map to PASS/ESCALATED in outward artifacts.
15. Assumption (A5, worker handshake): the team lead dispatches a worker by issue URL; the worker returns the machine-readable result record (schema in the PRD). No other channel is defined in this phase.
16. Assumption (A6, platform repos): charts, the `environments` repository, the platform Tiltfile repository and GrowthBook deployment manifests are built in phases 2 and 3, not here. This phase ships the plugin, the contract definitions, the skills and the gates that later phases use. Contract commands are specified so they can be implemented without changing the plugin.
17. Assumption (A7, Kubernetes versions): EKS Kubernetes 1.37 (standard support to 2027-12-01), falling back to 1.36 if add-ons or the Rollouts plugin lag; local k3s image pinned to the same minor.
18. Assumption (A8, nodes): managed node groups count as part of the EKS cluster itself.
19. Assumption (A9, kubeconform and policy source of truth): Kyverno CEL policies live in one directory consumed by both CI and the cluster; conftest covers only non-Kubernetes files.

### product-brief.md (3)

1. Assumption: this brief inherits A1 to A9 of `research.md` (Pulumi maintain-only; ledger mirrored into the state comment; `do-sdlc` prefix and YAML profile; sibling vocabulary; issue-URL dispatch; platform repos out of scope; Kubernetes 1.37 with fallback; managed node groups; one policy directory).
2. Assumption: success metric targets only tighten existing bars: 100% script coverage and zero lint findings are the existing bars of the plugin and marketplace; the 90% automation rate is the existing 90% target re-baselined.
3. Assumption: "measurable signals" for scale selection are the seven signals S1 to S7 of `research.md`, computed by a script, not by model judgement.

### prd.md (7)

1. Assumption: this PRD was produced non-interactively. Every menu and elicitation pause was answered by the product owner's surrogate with the recommended option. The product owner's requirements of 2026-11-29 are binding; each is mapped in "Traceability".
2. Assumption: the plugin command prefix stays `do-sdlc` and the manifest name stays `devops-sdlc` (A3). Agent and skill names listed below are binding for implementation.
3. Assumption: the URL domain, the exact derived recording-rule names and the health paths follow the Rust services' existing `/ping` and `/api/health` pattern; PHP services map their `/api/health` to readiness and add a liveness check in phase 2. The contract file is versioned so these values can change by a `contract_version` bump that the team lead reads.
4. Assumption: the flag-key characters are accepted by GrowthBook (letters, digits, hyphen, dot); this is verified at implementation time through the API against a scratch instance.
5. Assumption: A1 to A9 of `research.md` apply (Pulumi maintain-only; ledger mirrored into state comment; `do-sdlc` prefix and YAML profile; sibling vocabulary; issue-URL dispatch; platform repos out of scope; Kubernetes 1.37 with fallback; managed node groups; one policy directory).
6. Assumption: NFR values only tighten the existing bars (100% script coverage, 0 lint findings, at most 5 iterations per stage, 90% automation) or add new checks; no existing threshold is lowered.
7. Assumption: "measurable" in NFRs means each Verification line names a command, a test, a gate, a file or a GitHub artifact whose result is pass or fail without judgement.

### architecture.md (5)

1. Assumption: the BMAD create-architecture workflow ran non-interactively. Step 2 is "Project Context Analysis"; step 3 (starter) maps to "the 0.1.0 plugin is the starter and the rust plugin is the format model"; step 4 is "Core Architectural Decisions"; step 5 is "Implementation Patterns"; step 6 is the structure and contract sections; step 7 is "Architecture Validation". Every menu was answered with the recommended option by the surrogate.
2. Assumption: facts marked **[verified]** were re-checked in this session against the checked-out repository: the three repository workflows, `pyproject.toml`, the 0.1.0 scripts and tests, and `tools/plugin-quality/lint/`. Version numbers of third-party platform tools are those of `research.md` (seen 2026-11-29) and are re-resolved by `pin_versions.py` at implementation time.
3. Assumption: PRD verification lines that say "pytest" are met by `unittest` modules of the same content (AM-2): the repository gate runs `unittest discover`, and adding another test runner would add a dependency for no benefit.
4. Assumption: the sibling plugin's `Task` tool is the sub-agent tool of this plugin; the orchestrator dispatches with `subagent_type: devops-sdlc:<agent>`.
5. Assumption: setup also writes `permissions.deny` entries for the refused verbs of item 3 into the git-ignored `.claude/settings.local.json`, so a direct `Bash` call of those verbs is refused by the host as well; `devops.py tool` stays the single sanctioned route (belt and braces, never the only control).

### epics.md (10)

1. Assumption A1: the BMAD workflow `bmad-create-epics-and-stories` ran non-interactively. Step 1 extracted 39 FRs and 20 NFRs; step 2 designed the epics; step 3 wrote the stories; step 4 validated coverage, dependencies and file ownership (results in "FR Coverage Map" and "Validation"). Every menu was answered with the recommended option.
2. Assumption A2 (releasable at each release point): revised in review rounds 1 and 2; every epic ends on a release point, Epics 1 to 4 are additive (0.1.x), Epic 5 (Stories 5.1 to 5.4 skill rewrites, 5.5 to 5.17 agents and commands) is the cutover epic scheduled after every story of Epics 1 to 4, and `tests/test_release_points.py` checks that no 0.1.0 command or agent references changed skill content (full text in `epics.md`).
3. Assumption A3 (acceptance-criteria form): each criterion is one line `- **Given** ..., **When** ..., **Then** ... (ids)` as the product owner specified. The sibling bundle wrote the keywords unbolded; bmalph's story parser reads the `### Story` headings, the three description lines, the acceptance-criteria line and the dependency line, and treats criteria as free text, so the bold keywords do not change parsing. Every id in parentheses is an FR or NFR of the PRD; the `**Traces:**` line of each story is the union of its criteria's ids.
4. Assumption A4 (sizing): a story targets one agent session and one to eight files. Script stories own a script, its test module and its fixtures, so "tests for every new script" is part of every script story (each carries the criterion that line and branch coverage of its module is 100%); skill stories own one or two `SKILL.md` files.
5. Assumption A5 (plugin-quality and prompt-contract checks): the repository already runs `tools/plugin-quality/lint/lint_all.py`, `claude plugin validate --strict` and the Python gates of `devops-quality.yml`. Every story runs them (V1 to V8); Stories 6.2 (prompt-contract tests), 6.7 (lint and plugin validation conformance) and 6.8 (Python quality conformance) own the tests and the conformance work for the whole surface.
6. Assumption A6 (single-writer files): files edited by more than one story are edited in a dependency chain, never in parallel: `scripts/miniyaml.py` (1.1, 1.2, 1.3), `scripts/contract_check.py` and its tests and `tests/fixtures/charts/` (2.1, 2.2, 2.3, 2.4, 3.2), `scripts/devops.py` (1.13, 2.6, 6.3), `scripts/qa_gates.py` and `tests/test_qa_gates.py` (3.1, 3.2, 3.3, 3.4, 3.6), `tests/test_prompt_contracts.py` (6.2, 6.7), `tests/scenarios.json` (6.1, 6.6), `skills/SKILL-DECISION-GUIDE.md` (5.4, 7.1), `README.md` and `docs/profile-schema.md` (1.5, 7.2, 7.3), the re-scope documents (5.9, 7.4). Stories of one wave touch disjoint files.
7. Assumption A7 (commit convention): Ralph commits use `<type>(#<N>): story N.M <title>` as the Constraints section of the architecture requires; the earlier plugins of this repository used `type(scope): subject (#PR)`, and the PR title keeps the repository form at merge. This is the user's stated convention for plugin work and is not changed here.
8. Assumption A8 (tracker comments): Story 7.4 writes to two GitHub issues; it runs after the documents exist and is the only story that writes outside the repository. If #307 cannot be read it posts nothing for #307 and records the note (FR-14).
9. Assumption A9 (delivery scale of this rewrite): Enterprise, computed by the rule of the architecture (see `run-summary.md`); this bundle therefore contains the architecture and readiness documents and the `rollout-safety-reviewer` pass is part of the review of Stories 5.6 and 5.12.
10. Assumption A10 (release base ref, review round 2): the repository has no tags; Story 1.4 creates the local tag `devops-sdlc-v0.1.0` on commit `41858fd`, and the release-point test and the FR-35 diff use it, fall back to the commit and fail closed when neither resolves.

### implementation-readiness.md (2)

1. Assumption: the BMAD workflow `bmad-check-implementation-readiness` ran non-interactively. Step 1 is "Document Inventory"; steps 2 and 3 are "Traceability Matrix"; step 4 (UX) is the UX row of "Architecture Alignment" (the plugin has no UI, so the row is not applicable); step 5 is "Epic Quality Review"; step 6 is "Gaps, Findings and Risks" and "Verdict".
2. Assumption: bmalph collects this file as the readiness report and refuses the transition when the report states a blocking verdict, so the outcome is stated only as the exact line in "Verdict".

## Open Questions / Warnings / Blockers

- The body of bootstrap-infrastructure #307 was unreadable during research; its re-scope comment must be posted only after the body is read, and the run that executes Story 7.4 ends `ESCALATED` while it is unreadable (FR-14, D4).
- Product-owner decision open (blocks nothing): the CloudFront certificate source (Assumption A12, ADR-35); ACM is blocked by default, the options are the IAM certificate store, the default CloudFront domain (the interim default) or ACM with recorded approval. Product-owner visible: the sibling plugins (php, rust, react) must adopt `make stack-test` as a required gate in phase 0 or phase 4 for the full-stack requirement to bind their repositories (A13); the NFR-19 QA runner budget for the whole product is an unmeasured Assumption to verify in phase 2; bootstrap mode (FR-39) is a maintainer-approved, expiring waiver of gate R3 only.
- Third-party platform versions marked unverified in `research.md` are resolved by `pin_versions.py` at implementation time (Story 1.12).
- The cutover epic (Epic 5, Stories 5.1 to 5.17) mixes old and new prompts, which the retained suites tolerate through Story 1.14 and skills between its first and last story; only its end is a release point, and it is scheduled after every story of Epics 1 to 4.
- The real-tool and k3d checks run in the new fixtures workflow, not in `unittest` (Story 3.7).

## Recommended Next Step

1. Opus review of the bundle: the review lenses are requirement fidelity against the product owner's list, architecture feasibility (YAML subset, make-only rule versus guarded `devops.py tool`, QA runtime contract), and story sizing and ordering; apply the findings in the owning artifact.
2. Then `bmalph implement`: stage the bundle under `_bmad-output/planning-artifacts/` and run the stories wave by wave (Wave Plan in `epics.md`), verifying each story with V1 to V8 of the verification kit, checkpoint-committing after every wave.

## Notes for the Main Session (new facts, not saved)

- Learned from repository files, not from memory: the plugin repository's devops gates are `unittest discover` with coverage fail-under 100 over `plugins/devops-sdlc/scripts`, ruff 0.15.6, ty 0.0.21, bandit 1.8.6 and xenon 0.9.3, plus `lint_all.py`; the 0.1.0 redaction modules live in `tests/`, not `scripts/`; scripts import no YAML library.
- Decisions of this run worth keeping: new scripts are stdlib python3 `.py` modules (the shell scripts of the sibling plugins have no coverage gate here); YAML is handled by an in-house subset reader; the plugin keeps the `do-sdlc` prefix; Pulumi stays maintain-only; the delivery scale of this rewrite is Enterprise.
- Memory index lines used: the team lead plugin decisions (dispatch by issue URL, one result format, FR/NFR gate on every PR), the model-routing note (its Opus-for-QA wording conflicts with the binding requirement, which was followed), the auto-answer feedback (open questions answered with the recommended option) and the k8s and no-AWS project note.

## Review rounds

### Round 1 (Opus review findings, 19: 8 major, 11 minor; all applied)

Major findings

1. Local versus remote image and Secret rules. `architecture.md`: Platform Contract (`images`, new `secrets` row, `--env local|test|prod` on `lint-manifests`, chart parity on chart reference and chart digest only), QA Gate Catalog G8, Safety Model, ADR-30, AM-11; `prd.md`: FR-19, FR-30, NFR-11, Assumption A11; `epics.md`: criteria in Stories 2.3 and 3.2 (a local render with a k3d-registry image passes while the same image fails in test and prod); Story 1.5 validates `images.local_registry_pattern`.
2. Bootstrap deadlock for R3. New FR-39, ADR-31, degrade rows D13, risk R12, profile key `bootstrap` (protected, maintainer-approved, expiring, R3 only, named repositories, forbidden once the contract says `stack.status: available` or `make.stack_test` is mapped), the result record exception with the `bootstrap-mode:` degrade note, NFR-18 extended; criteria in Stories 1.5, 1.9, 3.6 and 6.1 (scenario: a phase-2-style task `SUCCESS` with R3 waived, `ESCALATED` after the stack is available).
3. Epic 4 releasability. Stories 4.6 to 4.9 moved into the cutover release unit with Epic 5 (ids kept, so no cross-reference broke): `epics.md` A2, Epic List, Epic 4 intro, a criterion in each of 4.6 to 4.9, the Wave Plan rebuilt (27 waves; the cutover unit starts at W13, after the last additive wave W12), `architecture.md` ADR-25 and Reuse and Migration Plan, readiness Releasability row; new test module `tests/test_release_points.py` (created in Story 4.2, run with `RELEASE_POINT=1` at the end of the additive set, of the cutover unit and at release in Story 7.5).
4. Environments repository ungoverned. `prd.md` FR-18, FR-21 (required checks `BMAD FR/NFR Review Gate` and `devops-sdlc/static-gates` on the environments PR head, draft until the service PR merges and the digest is signed, optional post-merge verification with counter P); `architecture.md`: section "Environments repository governance and ordering", ADR-32, AM-12, QA catalog `--scope environments`, D14, D15; `epics.md`: Stories 3.1, 5.1, 5.10, 6.1.
5. Model routing in script-launched sessions. `fr_nfr_gate.py --model` from profile `models.review`, refusal of a value not matching `^claude-opus-`, behavior judge `models.judge`; FR-18, NFR-9, Script Contracts, Story 1.5 (validator) and Story 5.1 (fake `agent_cli` receives the Opus id, a Sonnet id is refused).
6. Ladder guardrails as code. `growthbook_api.py set-rollout --evidence FILE`: exit 2 without valid evidence, exit 1 for a breach (with `ACTION: kill-switch`), insufficient soak, insufficient traffic, no data, stale evidence; FR-27, ADR-33, Safety Model, profile keys `rollout.*`; Story 2.8 criteria.
7. Result record not shared. Split into a worker-neutral core and `extensions.<worker>`; canonical schema `schemas/sdlc-result-record.schema.json` at the marketplace root with a byte-identical vendored copy `contract/result-record.core.schema.json`; the phase-0 artifact wins if it exists; FR-5, ADR-29, AM-10, Story 1.9 criteria; the Constraints write scope names the new root file.
8. AWS scope. `aws_acm_` removed from the prefix list; ACM admitted only for `aws_acm_certificate` and `aws_acm_certificate_validation` referenced by a CloudFront distribution in the same plan, recorded as Assumption A12 (product-owner visible, removable) in `prd.md` and `research.md` and carried by the re-scope comments; `aws_lb` admitted only as a Network Load Balancer; FR-31, Script Contracts, Story 2.9 fixtures. Also scoped the check to created or changed resources (finding 18 below).

Minor findings

9. `tests/test_%s.py` placeholder replaced by the concrete test module in the 26 criteria of `epics.md`; the placeholder pattern (`%s`, `{owner}`, `{repo}`) was added to the mechanical checks of `implementation-readiness.md`.
10. Dependencies and contract slips: Story 1.5 now depends on 1.2; Story 1.6 maps only to existing `make.*` keys and sends the rest to `degrade_notes`; Story 1.4 corrected (a new `redact()` entry point, the importers `tests/behavior_judge.py` and `tests/citation_safety.py` in its Files line). Waves recomputed.
11. QA runtime contract: R3 owns its cluster `qa-<run>-stack` and does not reuse the R1 and R2 cluster `qa-<run>-a`, which is deleted before R3; R4 sweeps both by the label `vilna.io/qa-run=<run>`; the NFR-19 fit of the whole product on 4 vCPU and 16 GB is an Assumption to verify in phase 2 (architecture QA Gate Catalog, PRD FR-20 and NFR-19, risk R13, Story 3.4).
12. Degrade D4: the run that executes Story 7.4 ends `ESCALATED` (owner: the maintainer who can grant access) while #307 is unreadable; K12 is met by a follow-up run; FR-14, D4, Story 7.4.
13. Agent description rule: one rule everywhere, "one sentence that begins `Use when` and names the role", consistent with `check_descriptions.py` of `tools/plugin-quality`; PRD FR-22, architecture roster rule, criteria in Stories 5.1, 5.3 and 6.2.
14. PRD FR-2 now cites FR-36 instead of the nonexistent FR-40.
15. `research.md` test size corrected to about 10,000 lines (9,484 counted in `tests/*.py`, 10,853 across `tests/`; the first draft said 9,972, superseded by the corrected figure and by round-fix 1, item 7); the architecture says the same.
16. ADR-12 is marked Assumption A10 (to verify against the pinned GrowthBook version) with the single-instance multi-environment alternative named.
17. Verification commands: the V6 form `uv run --with pyyaml==6.0.3 --no-project python ...` is used for every `lint_all.py` call and for the workflow YAML check in Story 3.7; Story 7.4 names `vilnacrm-org/notification-service` and `vilnacrm-org/bootstrap-infrastructure` (organisation taken from the stored repository note, confirmed against the issue links at run time).
18. Story 1.4 gained a criterion and risk R14: run V3 to V5 on the moved redaction modules; behaviour-preserving refactors covered by the existing redaction tests are an allowed change class under FR-35 (PRD FR-35 text added).
19. Optional post-merge verification added to finish-pr (`argocd app get`, Rollout phase, `observe.py` on the contract recording rules, budgets, counter P 3), or a recorded degrade note that the team lead owns it in phase 4: FR-21, Story 5.10, D14.

New assumptions recorded in this round: A10 (GrowthBook single environment per instance, to verify), A11 (local differs from test and prod only in image registry and development Secrets), A12 (ACM for CloudFront, product-owner visible), the NFR-19 whole-stack runner fit (verify in phase 2), the Opus model id in the profile default is unverified and resolved by `pin_versions.py`, the phase-0 result format wins over this bundle's core schema if it exists, and the GitHub organisation of the two tracker repositories is taken from the stored repository note.

Counts after round 1: 39 FRs, 20 NFRs, 33 ADRs, 13 amendments (AM-1 to AM-13), 63 stories, 27 waves, 268 acceptance criteria, 25 script modules, 29 test modules, 2 contract files.

### Round 2 (Opus review findings, 15: 6 major, 9 minor; all applied)

Major findings

1. Environments repository ownership and the gate. One owner per PR kind (ADR-34, AM-14): CI opens every digest-bump PR (test) and promote PR (prod), the agent opens only values and Application PRs and never a digest; every environments PR body carries `Service-PR: <owner/repo>#<n>`; `contract_check.py lint-env-diff` enforces the split and the staging order; `fr_nfr_gate.py --env-pr` runs the mandatory gate on CI-opened and agent-opened PRs against the referenced service bundle and fails closed without trailer or bundle. Counter W is defined (6 polls at `wait.interval_seconds`, default 600, a 60-minute budget, only for pending CI and required statuses and for the App merge when post-merge verification is on); the run never waits for the service PR merge, and a hand-off with the App merge pending ends `SUCCESS` with a `handoff:` degrade note (D15, D16). Updated: `prd.md` FR-18, FR-21; `architecture.md` target diagram, Promotion row, release sequence, Environments repository governance section, ADR-14, ADR-32, ADR-34, D15 to D16, script contracts; `epics.md` Stories 2.3, 3.1, 4.4, 5.5, 5.14, 6.1.
2. Write-path guard fails closed (ADR-8, AM-15). `allowlist.py` allows an explicit read set for test, prod and unknown contexts (`kubectl autoscale`, `kubectl proxy`, the Rollouts plugin writes, `helm test`, `argocd app edit|unset|delete-resource` and `argocd appset|cluster|repo` writes are refused because they are unlisted); `gh` and `git` subcommand rules (no `gh pr merge`, no merge endpoint, no ruleset or branch-protection write, no push to a default branch, no force or hook bypass); `devops.py exec` runs make with an isolated k3d-only kubeconfig and a scrubbed environment; `devops.py preflight` runs `kubectl auth can-i --list` per test and prod context and verifies the environments repository merge ruleset (profile key `environments_app`), ending `ESCALATED` on failure (D17). Updated: `prd.md` FR-11, FR-26; `architecture.md` Safety Model (nine rules), ADR-8, Script Contracts, profile schema; `epics.md` Stories 1.5, 2.5, 2.6, 5.8, 5.14, 6.1.
3. Ladder guardrails enforced by code (ADR-33, AM-17). `growthbook_api.py set-rollout` runs the contract recording-rule queries and the traffic query itself through the `observe.py` library (GET only, per-environment profile endpoints), reads soak from the server-side GrowthBook rule time, requires the next ladder step, accepts no `--evidence` file or value option (exit 2, nothing sent) and stores an immutable evidence record; profile keys `rollout.max_error_ratio` and `rollout.max_p95_seconds` replace `evidence_max_age_seconds`; Story 2.8 now depends on Story 2.7 (moved from W4 to W5). Updated: `prd.md` FR-27; `architecture.md` Safety Model, profile schema, Script Contracts, ADR-33; `epics.md` Stories 1.5, 2.7, 2.8.
4. Model routing for launched sessions (ADR-23, AM-16). Profile keys `models.plan` and `models.implement` (default a Sonnet id, validated against `^claude-sonnet-`), passed to bmalph and Ralph and to planning sessions; NFR-9, FR-15 and FR-16 extended; the fake `bmalph` records the model it receives and an Opus id is refused (Stories 1.5, 5.10, 5.11, 6.1). How the model reaches Ralph (a driver flag or the `ANTHROPIC_MODEL` variable) is fixed against the pinned bmalph version in Story 5.11.
5. ACM removed from the default scope (ADR-35, A12, R15). `aws_acm_*` is blocked by default in `policy/aws-allowlist.json`, `aws_scope.py` and FR-31; the CloudFront certificate source is recorded as an open product-owner decision with three options (IAM certificate store, default CloudFront domain, ACM with approval), the default domain being the interim default; ACM is admitted only through the protected profile entry `aws_scope.extra_allow` with `approved_by` and `approval_ref`; the re-scope comment text no longer names ACM; Story 2.9 fixtures: an unapproved ACM resource is blocking, an IAM server certificate and the default certificate pass.
6. Epic 4 releasable. Former Stories 4.6 to 4.9 are now Stories 5.1 to 5.4 of Epic 5 and the former Epic 5 stories are renumbered 5.5 to 5.15; Epic 4 holds only the ten new skills and is purely additive; A2, Epic List (regenerated from the story traces), Wave Plan (recomputed: 27 waves, Epic 5 floor at W13), FR Coverage Map, readiness traceability, ADR-25 and R11, the Reuse and Migration table and `test_release_points.py` checkpoints (end of Epic 4, end of Epic 5, release) updated.

Minor findings

7. NFR-15 restricted to the test and prod render sets (local exception per ADR-30) and added to AM-11; NFR-13 and the PRD inventory aligned with AM-1 (Python modules, no shell scripts; FR-18 names `fr_nfr_gate.py`).
8. Release base ref: Story 1.4 creates the local tag `devops-sdlc-v0.1.0` on commit `41858fd`; `RELEASE_BASE` and the FR-35 diff use it, fall back to the commit and fail closed when neither resolves (A10 of `epics.md`).
9. Stale counts in this file updated (Planning Outcome and Mechanical Checks).
10. Redaction: Story 1.4 adds `redact()` as an alias of `redact_text` (allowed under FR-35); "contents unchanged" removed from Script Contracts, the Reuse plan, AM-6 and Story 1.4.
11. Infrastructure staging rule (FR-28): add-ons test before prod, one consumer first for `vilna-service`, Terraform plan review plus human test apply before prod; in `progressive-delivery` and `gitops-environments` (Stories 4.3, 4.4), a lens row (Story 5.6, FR-17) and `lint-env-diff` rule `staging order` (Story 2.3).
12. `50-ab` is an experiment rule (two variations, 50 and 50, tracking key, hash attribute from `growthbook.hash_attribute`); `100` replaces it with a force rule (Story 2.8, FR-27).
13. Third recording rule `service:container_restarts:increase15m` in the PRD and architecture contract, with each AnalysisTemplate pinned to one recording rule; contract and promtool fixture criteria in Stories 2.1 and 3.3.
14. Scope of the full-stack gate: PRD Product Scope section, Assumption A13, FR-14 statement, research note, Story 4.5 skill criterion and Story 7.4 content test (sibling plugins adopt `make stack-test` as a required gate in phase 0 or phase 4).
15. Story 6.3 Files line lists the deleted 0.1.0 files `tests/test_runtime.py`, `tests/test_runtime_edges.py` and `tests/test_runtime_preview.py`.

New assumptions and decisions recorded in this round: A10 of `epics.md` (release base ref), A12 reworded (open product-owner decision, interim default the default CloudFront domain), A13 (full-stack gate scope), ADR-34 and ADR-35, AM-14 to AM-17, D16 and D17, R16. The Ralph model mechanism and the exact GrowthBook experiment-rule schema are verified against the pinned versions at implementation time.

Counts after round 2: 39 FRs, 20 NFRs, 35 ADRs, 17 amendments (AM-1 to AM-17), 63 stories, 27 waves, 295 acceptance criteria, 25 script modules, 29 test modules, 2 contract files; the Constraints section is 3,284 characters.

### Round-fix 1 (orchestrator findings: 1 blocker, 1 major, 6 minor)

Decision recorded by the orchestrator and applied as ADR-36: keep the 0.1.0 trust contract. Every helper runs as `"$TRUSTED_PYTHON" -I` with a host-approved interpreter and no `PATH` fallback; the hash-verified reader is extended from four files to every plugin Python module and contract file.

What changed:

1. Blocker, retained suites. New Story 1.14 (ADR-37, AM-19) with `tests/component_state.py`, `tests/component_manifest.json` and `tests/test_component_state.py`: `test_prompt_contracts.py`, `prompt_judge.py` and `test_prompt_judge.py` measure the 0.1.0 set read at the base ref, assert the 0.1.0 contract strings only on unchanged components, and require the exact guide inventory once a guide is rewritten (Story 5.4). `RELEASE_EPIC` added to `test_release_points.py` (Story 4.2); `component_state.py check --epic <n>` covers the ends of Epics 1 to 3. A2 rewritten, A6 chains extended (`test_prompt_contracts.py` 1.14, 4.2, 6.2, 6.7; `prompt_judge.py` and `test_prompt_judge.py` 1.4, 1.14, 6.5; `test_scenarios.py` 6.1, 6.6; `test_source_reader.py` 5.4; both guides 5.4, 7.1; `commands/do-sdlc-finish-pr.md` 5.14 to 5.16), criteria added to Stories 4.1, 5.5 to 5.8, 6.2, 6.5 and 7.1, Stories 4.1 and 4.2 depend on 1.14, and the releasability audit table of `implementation-readiness.md` re-run (new accepted observation O8).
2. Major, trust contract. ADR-36 and AM-18, a `Trust` constraint, every bare `python3` invocation of `epics.md` (31 unittest and script verification commands, one `-c` command) replaced by `"$TRUSTED_PYTHON" -I`, the command start line and the make-only exception list of `architecture.md` changed, trust criteria in every command story (5.8 to 5.14, 5.17), Story 5.4 keeps the single reader block as an explicit criterion and rebases `test_source_reader.py` (it is no longer listed in Story 6.5), FR-35 retained list updated in the PRD and in the test table.
3. Minor, QA fix story writer. `qa_gates.py report --append <epics.md>` (Story 3.6, AM-20), used by Story 5.13; the PRD FR-2 and the stage flow state it.
4. Minor, Story 4.2 file ownership. `tests/test_prompt_contracts.py` added to its Files line and to the A6 chain.
5. Minor, recording rule name. Renamed `service:http_server_request_duration_seconds:p95_5m` in the PRD, the architecture and Stories 2.1, 2.8 and 3.3.
6. Minor, business guardrails. Profile `rollout.business_guardrails` evaluated by `growthbook_api.py set-rollout` (FR-27, ADR-33, AM-21, criteria in Stories 1.5 and 2.8).
7. Minor, test line count. `architecture.md` and `research.md` now say 9,484 lines in `tests/*.py` (10,853 across `tests/`), verified against the repository.
8. Minor, Story 5.14 size. Split into Stories 5.14, 5.15 and 5.16 (counters A, B, C, R; environments PR, status checks and hand-off; preflight and counters W, P); the orchestrator is Story 5.17; dependencies, FR coverage map, Wave Plan (now 29 waves) and the Validation section renumbered.

Counts after round-fix 1: 39 FRs, 20 NFRs, 37 ADRs, 21 amendments (AM-1 to AM-21), 66 stories, 29 waves, 324 acceptance criteria, 25 script modules, 30 test modules, 2 contract files; the Constraints section is about 3,600 characters.

### Round-fix 2 (orchestrator findings: 2 blockers, 3 major, 4 minor)

Decision recorded by the orchestrator: keep the 0.1.0 trust contract (already ADR-36 with its alternatives, so no duplicate ADR was added). Every helper runs as `"$TRUSTED_PYTHON" -I`; a grep over `epics.md` and `architecture.md` finds no bare `python3` invocation (only the descriptive phrase "python3 standard library" and prohibition criteria remain); Story 5.4 keeps the single reader block of `AI-AGENT-GUIDE.md` and rebases `test_source_reader.py`; the FR-35 retained list names the trust contract. The story numbers of earlier entries above are those of their own round.

Facts checked against the real repository (`plugins/devops-sdlc`) and on a scratch copy of its tree: `MAX_CONTEXT = 330_000` in `scripts/agent_cli.py:26`, the 0.1.0 corpus is 326,104 bytes over 31 components, the largest scenario prompt composes to 329,997 bytes, three retained test literals pin 330,000 (`test_agent_cli.py:380`, `test_agent_cli_e2e.py:304` and `308`), the redaction move alone fails `test_scenarios.py`, `test_prompt_judge.py` and the subprocess test of `test_redaction.py`, 303 retained tests pass at the base and after the planned edits.

What changed:

1. Blocker, prompt-corpus cap. New ADR-38, AM-22, A14 and Story 1.15: `MAX_CONTEXT` raised to 600,000 (corpus peak 584,104 plus an 8,000-byte request allowance), the three literals read the constant, `component_state.py check` measures the corpus against a ceiling per release point (326,104; 460,000; 592,000; 540,000), Stories 4.1 and 7.5 depend on or re-check it; FR-35 allowed change classes, the architecture rows of `agent_cli.py`, the reuse table and the readiness Releasability row updated.
2. Blocker, redaction move. Story 1.4 now owns `prompt_judge.py`, `test_prompt_judge.py` and `test_scenarios.py`, with a criterion for the two loader assertions and the subprocess test; A6 chains `test_scenarios.py` (1.4, 6.1, 6.6); FR-35 change class added.
3. Major, prompt-contract assertions. New Story 1.17 (`base_or_current`, conditional `ESCALATED` ban, fixtures, grep criterion), ADR-37 extended, A6 chain 1.14, 1.17, 4.2, 6.2, 6.7; dependencies of Stories 4.2 and 5.1 extended.
4. Major, `discover` and the schema document. ADR-39, AM-23, A15: profile generation is `devops_k8s.py generate-profile`; `devops.py` is byte-identical until Story 6.3; the v2 schema is `docs/profile-schema-v2.md` until Story 5.9 moves it over `docs/profile-schema.md`; A2 now lists every retained file that Epics 1 to 4 change; Story 1.13 gains the no-edit criterion.
5. Major, ADR-36 and the 0.1.x release points. The rule "no verified file imports an unverified module until Story 5.4" is stated in ADR-36 and ADR-39 and in Stories 1.13 and 2.6; the guarded routes `tool`, `exec` and `preflight` moved to the new module `devops_k8s.py` in the architecture, the PRD (FR-11, inventory), `epics.md` and the readiness report; script modules are now 26.
6. Minor, single-writer lines. A6 aligned with the Files lines (`docs/sdlc-loop.md`, the README chains, `scripts/automation_coverage.py` on Story 6.4).
7. Minor, story size. Story 1.5 split (1.5 and 1.16), Story 2.8 split (2.8 and 2.11), Story 5.5 split (5.5 and 5.6); Epic 5 renumbered (old 5.6 to 5.17 are now 5.7 to 5.18); the largest story has 8 criteria; dependencies, Files lines, FR coverage map (regenerated from the Traces lines), Epic List, Wave Plan (recomputed, still 29 waves, disjoint files checked by script) and Validation updated.
8. Minor, `run-summary.md` line 162 corrected to 9,484 and 10,853.
9. Minor, readiness. The releasability audit was re-run wave by wave, IR-30 to IR-38 and R10 added, the verdict restated as `Verdict: ready` with its justification; the report never contains the blocking verdict word.

Counts after round-fix 2: 39 FRs, 20 NFRs, 39 ADRs, 23 amendments (AM-1 to AM-23), 71 stories, 29 waves, 343 acceptance criteria, 26 script modules, 30 test modules, 2 contract files; the Constraints section is 3,703 characters.

### Round-fix 3 (orchestrator findings of the fourth review pass: 2 blockers, 4 minor; requested as "Round-fix 1" of this revision pass)

Accepted decisions recorded by the orchestrator: (1) snapshot bounds, Option A (ADR-40); (2) CI base ref with `fetch-depth: 0` (ADR-41); (3) the trust contract is kept, which is the existing ADR-36 with its alternatives, so no duplicate ADR was added; a grep over `epics.md` and `architecture.md` still finds no bare `python3` invocation (only the descriptive phrase "python3 standard library" and prohibition criteria remain), Story 5.4 keeps the single reader block as an explicit criterion and rebases `test_source_reader.py`, and the FR-35 retained list names the trust contract.

Facts checked against the real repository (`plugins/devops-sdlc`): 72 files and 950,094 bytes, `MAX_FILES = 500` (`tests/prompt_judge.py:41`), `MAX_SNAPSHOT_BYTES = 2_000_000` (line 43), `plugin_snapshot()` walks every file and rejects symlinks (lines 95-113), the six retiring components are 55,713 bytes raw (55,983 with the loader's chunk headers, as the reviewer measured), and `.github/workflows/devops-quality.yml` checks out without `fetch-depth`.

What changed:

1. Blocker, plugin-snapshot bounds. ADR-40, AM-24 and A16: Story 1.14 (W2, before any fixture-heavy story) raises exactly `MAX_SNAPSHOT_BYTES` to 4,500,000 and `MAX_FILES` to 600 (planned final tree 3,426,620 bytes in 448 files plus 30 percent), Story 1.15 adds a per-release-point `SNAPSHOT` bytes, files and no-symlink check to `component_state.py check`, Story 7.5 re-checks it; ceiling, prompt-contract, git and symlink fixtures are generated at test time and removed from the Files lines of Stories 1.14, 1.15 and 1.17; FR-35 (PRD), the architecture reuse rows, A2 and the readiness Releasability row updated. The change was folded into Story 1.14 instead of a new later-numbered story so that every dependency still points to a smaller id.
2. Blocker, CI base ref. ADR-41, AM-25 and A10: Story 1.14 adds `repo/.github/workflows/devops-quality.yml` to its Files line and sets `fetch-depth: 0` on the `runtime` job checkout with a workflow-text test and a shallow-clone fixture test; Story 7.3 keeps it; A6 chains the workflow file (1.14, 7.3).
3. Minor, Stories 5.9 and 5.10 now depend on Story 5.4; the Wave Plan was recomputed by script (5.9 in W15, 5.10 in W16, later stories shift by one, 30 waves, disjoint files per wave); `architecture.md` now says every command including setup runs the reader and only setup skips `validate_profile.py`.
4. Minor, ADR-39 and A15 name the `agent_cli.py` constant and the new host-held `AGENT_CLI_SHA256` for every 0.1.x release point; FR-35 lists the `test_prompt_contracts.py` transitions; ADR-38, A14 and Story 1.15 figures corrected (583,630 and 55,983; the rounded ceilings do not change).
5. Minor, A6 rewritten from the Files lines (`test_miniyaml.py`, `docs/testing/test-plan.md`, charts and `qa_gates.py` ownership, `docs/automation-inventory.md`), Story 7.1 depends on 6.4, the missing backtick of Story 2.6 restored.
6. Minor, readiness. IR-39 to IR-44 and R11 added, the releasability audit re-run wave by wave with snapshot and base-ref evidence, the verdict restated as `Verdict: ready` with its justification.

Counts after round-fix 3: 39 FRs, 20 NFRs, 41 ADRs, 25 amendments (AM-1 to AM-25), 71 stories, 30 waves, 346 acceptance criteria (largest story 9), 26 script modules, 30 test modules, 2 contract files; the Constraints section of the architecture is 3,718 characters.

### Round-fix 2 (second review cycle: 1 major, 2 minor; accepted decisions (1) to (3) were already recorded as ADR-40, ADR-41 and ADR-36 and are unchanged)

1. Major, release-point contradiction. New ADR-42 and AM-26 (architecture), A2, the Wave Plan note, Story 1.14 (required components) and Story 1.15 (ceilings, fixtures, verification line) of `epics.md`: Epics 1 to 4 are one cumulative 0.1.x line (option (b) of the finding). `component_state.py check --epic n` for n up to 4 requires the components of epics up to n, tolerates additive components already on disk (Epic 4 skills run in W5 to W7, before Epics 2 and 3 end in W6 and W11) and exits 1 only for components of epic 5 or later; the corpus ceiling is 326,104 until the first Epic 4 skill exists and 460,000 from then on. Fixtures: an Epic 4 skill on disk passes `--epic 1` to `--epic 3`, an Epic 5 agent fails `--epic 1`. The releasability audit of `implementation-readiness.md` has a new column with the exact `check --epic <n>` result at the last wave of each epic (W5, W6, W11, W12, W24, W26, W30), marked as reasoned from the stories and not run, because `component_state.py` does not exist yet; Releasability row, ceiling row, residual weaknesses and verdict justification updated (`Verdict: ready` kept).
2. Minor, shallow-clone test. Story 1.14 now clones with `git clone --depth 1 file://<tmp>` (or `--no-local`) and asserts `git rev-parse --is-shallow-repository` prints `true` before it runs `component_state.py`; AM-25 says so.
3. Minor, `plugin.json` and `MANIFEST_SHA256`. A2, A15, ADR-39, ADR-42, FR-35 (PRD), the architecture reuse row and the readiness Releasability row now say that 0.1.x release points are verification checkpoints with no tag and no version bump (`plugin.json` stays `0.1.0`, so the hash the 0.1.0 reader verifies stays valid and the `ci.yml` tag gate never fires), that a tag with a bump is a maintainer step outside Ralph's stories (A10) and that Story 7.3 owns the version change; `AGENT_CLI_SHA256` is recorded only by a host that installs a checkpoint tree.
4. Readiness findings IR-45 to IR-47 added; ADR-1 to ADR-42 and 26 amendments in the document inventory; architecture revision 7.

Facts checked against `plugins/devops-sdlc` (unchanged by this round): 8 commands, 7 agents, 14 skills, 2 guides, 14 test modules. No story was split or added, so story ids, `Depends on` lines, Files lines, the A6 chains and the Wave Plan are unchanged (71 stories, 30 waves, 346 acceptance criteria: the new fixture clauses were added to existing criteria). Counts after this round: 42 ADRs, 26 amendments (AM-1 to AM-26).
