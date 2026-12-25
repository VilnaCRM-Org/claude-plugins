# Plugin lens map — devops-sdlc

Maps the six review-gate roles to this plugin's own skills, agents, make
targets and evidence sources. Make targets are logical names from the
profile `make.*` map in `.claude/devops-sdlc.yml`; resolve each to the real
target before running it, run it through the helpers and the guarded
cluster route, and record a `null` mapping as capability-absent in
`evidence` instead of skipping the role. A thresholds failure is a finding:
never lower a `quality.*` value. A reviewer never runs a write verb against a
cluster, a hosting account or a registry.

## Checker command

The `<checker command>` of the [review-gate skill](../SKILL.md) for this plugin is
exactly the fenced line below. The skill appends `check|render --record ... --head
...`. The interpreter is the host-approved `TRUSTED_PYTHON` and the script is the
file of the plugin root that the hash-verified reader of the
[agent guide](../../AI-AGENT-GUIDE.md#claude-and-codex-backend-contract) lists,
so run it only after that reader returned `VERIFIED`; never use a bare `python3`.

```text
"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/skills/review-gate/scripts/review_gate_check.py"
```

Before computing or reserving a round, run the `check` command above on the record for
the current head: on exit 0 reuse it (render it, spend no round, make no new
`attempts.json` reservation). On exit 2, or any exit code other than 0 and 1, while a record file exists for the head, stop
as the review-gate skill's exit 2 rule says, with no reservation or round. With no
record for the head, only exit 2 starts a round: any other non-zero exit stops the
run the same way. The
five-round cap applies only when no passing record exists for the head, and only to
starting a round.
A record of the head that exits 1 starts no round: go on at step 4 of the review-gate
skill's Loop with that record, before any round is computed or reserved and before the
cap is applied; if it still exits 1, step 5 applies when its round is below 5, and at
round 5 the run ends `ESCALATED` with no fix and no push. Nothing is reserved before step 5 needs the next round.

The record this plugin writes carries `plugin` `devops-sdlc`, a `target` (`PR #<n>`
once a pull request exists, else `branch <name>`; the `attempts.json` key of stage
`review-gate` is always `branch <name>`, the head branch, which does not change when the
pull request opens, so there is no restart and no merged counts), the `round` that equals the reservation of
the stage key `review-gate` in `attempts.json` (1 to 5, never reset by a new head,
never a sixth), a `mode` per reviewer and a counts-only `security` summary. The
record is written at `$(git rev-parse --git-dir)/review-gate/<head-sha>.json` by
`/do-sdlc-finish-pr` and `/do-sdlc-review-gate`, which hold `Write` for that path
only. The [sdlc-orchestrator](../../../agents/sdlc-orchestrator.md) and
`/do-sdlc` hold no `Write`: they delegate the gate loop and the record to those two
stage files and write none. Escalation, `BLOCKED` and iteration
text carries only `REVIEW_GATE_FAIL` lines, or on exit 2 (or any exit code other
than 0 and 1) the single `REVIEW_GATE_ERROR` line, and finding ids and roles.
Without a `REVIEW_GATE_ERROR` line (the checker crashed, was killed or did not start), name the exit code; the next action is to make the check command run. A `PASS` from a run that exits non-zero never counts.

## Requirement source

- The planning bundle `specs/<N>-<slug>/` written by `/do-sdlc-plan` (PRD,
  architecture, epics, stories, readiness report). Its FRs, NFRs and
  acceptance criteria are the requirement source passed to every reviewer.
- The linked issue's acceptance criteria when the bundle is absent. With
  neither, the `fr-nfr` reviewer returns `FAIL` naming the missing input.

## Implementer agent

A `FAIL` finding or open condition goes to
[platform-implementer](../../../agents/platform-implementer.md) only when it
remains after step 4 of the review-gate skill's Loop and a code change can close
it. The implementer edits
the working tree only; the dispatching command commits and pushes the fix,
which changes the head and requires a rerun of the gate.

## Finish steps the gate blocks

- [/do-sdlc-finish-pr](../../../commands/do-sdlc-finish-pr.md): the gate
  runs after the last fix is pushed and before the pull request is marked
  ready; its table goes into the pull request body.
- [/do-sdlc](../../../commands/do-sdlc.md) and the
  [sdlc-orchestrator](../../../agents/sdlc-orchestrator.md) agent: the run
  may not report `SUCCESS` or post a `SUCCESS` result record without a
  passing gate record on the current head.
- [/do-sdlc-review](../../../commands/do-sdlc-review.md) and
  [/do-sdlc-qa](../../../commands/do-sdlc-qa.md) are loop stages, not finish
  steps; the gate does not replace them and runs after them.

## Roles

### fr-nfr

- Skills: [bmad-autonomous-planning](../../bmad-autonomous-planning/SKILL.md)
  for the bundle layout,
  [infrastructure-best-practices](../../infrastructure-best-practices/SKILL.md)
  for the rule verdicts,
  [evidence-and-coverage](../../evidence-and-coverage/SKILL.md) for result
  provenance.
- Agents: [fr-nfr-reviewer](../../../agents/fr-nfr-reviewer.md) (existing
  per-stage lens; its result is input evidence, not a substitute verdict).
- Scripts: `scripts/fr_nfr_gate.py` and the commit status
  `BMAD FR/NFR Review Gate` on the head. The reviewer must also honour
  them: a status other than `success`, a new finding or a non-zero exit is a
  `FAIL`.
- Evidence: requirement-to-evidence table, the planning bundle path, the
  QA run output.

### code

- Skills: [helm-chart-conventions](../../helm-chart-conventions/SKILL.md),
  [platform-contract](../../platform-contract/SKILL.md),
  [python-pulumi](../../python-pulumi/SKILL.md),
  [k8s-static-gates](../../k8s-static-gates/SKILL.md),
  [feature-flags](../../feature-flags/SKILL.md).
- Agents: [k8s-quality-reviewer](../../../agents/k8s-quality-reviewer.md)
  (existing lens; its owner-principle rows are evidence).
- Targets: `make.helm_lint`, `make.helm_template`, `make.kubeconform`,
  `make.kube_linter`, `make.policy_test`, `make.contract_lint`,
  `make.pulumi_validate` against the profile `quality.*` thresholds.
- Evidence: static gate results G1 to G8 with the source SHA, test output.

### security

- Skills: [security-iam](../../security-iam/SKILL.md),
  [supply-chain](../../supply-chain/SKILL.md),
  [edge-gateway](../../edge-gateway/SKILL.md),
  [cloudflare-edge](../../cloudflare-edge/SKILL.md).
- Agents: [security-reviewer](../../../agents/security-reviewer.md)
  (existing lens; its findings are re-verified, not trusted).
- Targets: `make.trivy_config`, `make.trivy_image`, `make.trivy_fs`,
  `make.conftest`, `make.policy_test`.
- Evidence: counts only in the public summary; finding details stay in the
  local record. Never post vulnerability details to a pull request.

### performance

- Skills: [cost-optimization](../../cost-optimization/SKILL.md),
  [observability](../../observability/SKILL.md),
  [postgres-platform](../../postgres-platform/SKILL.md),
  [messaging-and-cache](../../messaging-and-cache/SKILL.md).
- Agents: none of its own; the reviewer reads requests, limits, replica
  counts, probes and query or cache paths of the diff.
- Targets: `make.promtool`, `make.rollout_dryrun`, `make.shadow_e2e`.
- Evidence: resource and replica deltas against the cap, rollout analysis
  thresholds, regressions against the base.

### architecture

- Skills: [gitops-platform](../../gitops-platform/SKILL.md),
  [gitops-promotion](../../gitops-promotion/SKILL.md),
  [progressive-delivery](../../progressive-delivery/SKILL.md),
  [zero-downtime-database](../../zero-downtime-database/SKILL.md),
  [drift-management](../../drift-management/SKILL.md).
- Agents: [rollout-safety-reviewer](../../../agents/rollout-safety-reviewer.md)
  (existing lens: default-off flags, expand/migrate/contract order, the
  N/N-1 table).
- Targets: `make.contract_lint`, `make.helm_template`.
- Evidence: the architecture and decision records of the planning bundle,
  the platform contract, the write path and layer boundaries.

### qa-ops

- Skills: [k8s-qa](../../k8s-qa/SKILL.md),
  [local-stack](../../local-stack/SKILL.md),
  [environment-lifecycle](../../environment-lifecycle/SKILL.md),
  [backup-recovery](../../backup-recovery/SKILL.md),
  [incident-response](../../incident-response/SKILL.md),
  [observability-stack](../../observability-stack/SKILL.md).
- Agents: [k8s-qa-tester](../../../agents/k8s-qa-tester.md) (existing
  black-box runtime lens), [ci-fixer](../../../agents/ci-fixer.md) for CI
  evidence.
- Targets: `make.k3d_up`, `make.deploy_local`, `make.rollout_dryrun`,
  `make.shadow_e2e`, `make.stack_test`, `make.k3d_down`,
  `make.ci_list`.
- Evidence: runtime gate rows R1 to R4 and RS from observed target output,
  required check conclusions on the head SHA, docs and runbook updates.
