# DevOps SDLC

VilnaCRM's Claude Code plugin for Terraform, Terraspace and Python/Pulumi. It
coordinates BMAD planning, BMALPH implementation, independent infrastructure
review, E2E QA, CI fixes and review reconciliation through a draft PR. Operational
skills cover deployment preparation, drift, incidents, state migration, recovery,
cost, observability and environment lifecycle.

## Install

```text
/plugin marketplace add VilnaCRM-Org/claude-plugins
/plugin install devops-sdlc@vilnacrm-plugins
```

For development, load the checked-out plugin directly:

```bash
claude --plugin-dir /absolute/path/to/claude-plugins/plugins/devops-sdlc
```

Implementation and evaluation also support an authenticated Codex CLI.
For implementation, read the command files explicitly and use BMALPH
`--driver codex`; `scripts/agent_cli.py` handles restricted evaluation. Codex receives bounded plugin Markdown as explicit
context; it does not natively load this Claude plugin. Select the adapter with
`--backend auto|claude|codex` and order preflight with
`--prefer claude|codex`. `--model` and `--judge-model` are optional,
backend-specific runner and judge model choices. Auto fallback occurs only when
binary/authentication preflight fails; a selected CLI failure after start stops
the run.
Race-safe adapter input loading requires POSIX.

Use an authenticated Claude Code or Codex CLI, Python 3.10+, Git and GitHub CLI.
BMALPH is installed separately; this implementation was developed with BMALPH
2.11.0, Claude Code 2.1.177 and Codex CLI 0.153.4. Each target uses its repository's pinned IaC,
Python/Ruby, container and validation dependencies. Generated BMAD/Ralph files
belong in the target repository and are not bundled with this plugin.

## Start

```text
/devops-sdlc:do-sdlc-setup
/devops-sdlc:do-sdlc https://github.com/OWNER/REPO/issues/31
```

For Codex, set the inspected plugin source path and follow the same command file:

```bash
export DEVOPS_PLUGIN_ROOT=/absolute/path/to/claude-plugins/plugins/devops-sdlc
codex "Read $DEVOPS_PLUGIN_ROOT/commands/do-sdlc-setup.md and follow it for this repository."
```

Read `commands/do-sdlc.md` with the issue URL or number to run the full workflow; task text is refused, so run `do-sdlc-issue` first to create the issue.
Codex uses explicit files; the Claude slash aliases are not registered in Codex.
Preflight chooses the corresponding installed BMALPH driver and preserves existing
platform configuration and task state. See the [backend guide](skills/AI-AGENT-GUIDE.md).

Setup discovers projects without running their code, then prepares
`.claude/devops-sdlc.json` from reviewed repository entry points. Select a target
and environment explicitly. Existing valid profiles are preserved.

| Command | Result |
| --- | --- |
| `do-sdlc` | Takes an issue URL or number only; resumable run of stages 0 to 6 with a state comment and one result record |
| `do-sdlc-setup` | Discovery, profile and prerequisites |
| `do-sdlc-issue` | Existing issue or explicitly requested deduplicated issue |
| `do-sdlc-plan` | BMAD research, brief, PRD, architecture, stories and readiness |
| `do-sdlc-implement` | BMALPH/Ralph implementation and repository quality checks |
| `do-sdlc-review` | Requirements, security, state and recovery review |
| `do-sdlc-qa` | Independent operator E2E and positive/negative/edge verification |
| `do-sdlc-finish-pr` | Draft PR, current-head CI and all review-thread reconciliation |

Each stage has five attempts, persisted across retries and sessions. QA failures
return to implementation. A tripped Ralph breaker remains terminal for that run.
The plugin does not merge or publish a release.

## Repository helper

Before helpers, read the [backend contract](skills/AI-AGENT-GUIDE.md#claude-and-codex-backend-contract)
and configure its host-approved `TRUSTED_PYTHON` and verified `DEVOPS_PLUGIN_ROOT`;
missing proof is BLOCKED, with no PATH fallback. Set `PLUGIN="$DEVOPS_PLUGIN_ROOT"`.
The standard-library helper emits JSON:

```bash
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/devops.py" discover --repo .
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/devops.py" validate-profile --repo .
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/devops.py" plan --repo . --target example --stage validate
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/devops.py" plan --repo . --target example --stage preview \
  --environment test --output .artifacts/devops-sdlc/preview-intention.json
"$TRUSTED_PYTHON" -I "$PLUGIN/scripts/devops.py" verify-plan --repo . \
  --plan .artifacts/devops-sdlc/preview-intention.json
```

`plan` creates a **command intention**, not an engine saved plan or deployment
approval. Local execution additionally requires `--execute --trust-repo` after
reviewing the repository code. Preview additionally requires
`--read-only-credentials` and a
[protected host authorization](docs/preview-authorization.md) binding the trusted
source, actor, operation, backend and restricted temporary role. The flag cannot
reduce credential privileges. See the exact
[profile and CLI contract](docs/profile-schema.md).

Terraform and Terraspace preview execution is currently blocked by the helper
because a profile string cannot attest the effective cached backend. It still
prepares preview intentions; the engine skills use the repository's protected,
reviewed plan workflow. Pulumi preview verifies the protected source/toolchain,
authorization expiry and full AWS STS identity before using the approved backend
and stack. An ordinary editable checkout cannot pass this credentialed gate.

The helper rejects direct apply/destroy and state/credential mutation commands.
It does not sandbox Makefiles, Python programs, providers, binaries or either CLI.
Repository command execution is a trust boundary even when a target is named
`test` or `validate`. Cloud deployment uses a separately scoped, reviewed handoff
through the repository's protected workflow and actual saved-plan controls.

## Engine behavior

| Engine | Preserved contracts |
| --- | --- |
| Terraform | Provider/module locks, backend and locking identity, saved plans, detailed exit codes |
| Terraspace | App stacks, `TS_ENV`, dependency ordering, actual Make/buildspec and CodePipeline revisions |
| Python/Pulumi | Project roots, uv/container commands, tests and policies, stack/backend/KMS identity, protected promotion |

Existing VilnaCRM examples include `website-infrastructure` and
`crm-infrastructure` for Terraspace, and `infrastructure-template`,
`bootstrap-infrastructure`, `user-service-infrastructure` and
`api-gateway-infrastructure` for Pulumi. Repository capabilities differ; example
or metadata-only programs do not prove a deployed service. Source evidence and
revisions are recorded in the [BMAD research](../../specs/autonomous/2026-09-05-devops-sdlc-plugin/research.md).

## Infrastructure components

The [component catalog guide](docs/component-catalog.md) describes the catalog of infrastructure components, the selection of components from a diff, the owning-skill rule, the proofs and how to add a component. The [findings against the org plan](docs/org-plan-findings.md) list what a maintainer carries to the org plan owners; the plugin never edits the org plan.

## Evidence and automation target

The target is true 90% coverage of a frozen eligible-task inventory, supported
by traceable accepted work and operational evidence. Supported workflow families,
synthetic benchmark successes, behavioral simulations, real completed operations
and hands-on time saved are separate measurements. This release does not claim
an observed 90% production automation rate without that reviewed inventory and
field evidence.

PASSED, FAILED, SKIPPED and BLOCKED remain distinct. Missing required credentials,
placeholder previews, stale plans, empty CI checks or incomplete review pages
cannot satisfy completion. Reports retain source SHA, target/environment,
provenance, observations and unresolved prerequisites. No raw state, decrypted
secrets or sensitive plan payloads belong in reports.

See the [skill inventory](skills/SKILL-DECISION-GUIDE.md),
[agent boundaries](skills/AI-AGENT-GUIDE.md),
[test strategy](docs/testing/test-strategy.md),
[test plan](docs/testing/test-plan.md) and
[case catalog](docs/testing/test-cases.md).

## Validation

From the marketplace repository root:

```bash
python3 tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc
claude plugin validate plugins/devops-sdlc --strict
uv run --with pyyaml==6.0.3 --no-project python -m unittest discover \
  -s plugins/devops-sdlc/tests
uv run --with pyyaml==6.0.3 --no-project python \
  plugins/devops-sdlc/tests/prompt_judge.py --backend codex --model gpt-5.5 \
  > /tmp/devops-prompt-judge.json
python3 plugins/devops-sdlc/tests/behavior_judge.py --backend codex \
  --model gpt-5.5 --judge-model gpt-5.5 --require --calibrate \
  --report /tmp/devops-behavior-judge.json
```

Select backend-specific models: these Codex examples request `gpt-5.5`; Claude
may use its configured model or an explicit Claude model. Never translate a
provider model alias blindly during fallback. The live artifact judge requires
a stable observed or explicitly requested model identity and critical-dimension
calibration. The separate behavioral simulator uses restricted evaluation and
calibration; it does not execute a runtime E2E workflow. Actual
manual CLI E2E is independent evidence for plans, provider actions, rollback and
recovery, and deterministic fixtures never substitute for it. The test campaign
report records observed results and any remaining external prerequisites.
