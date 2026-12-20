# DevOps verification strategy

Keep six evidence layers separate: the deterministic unittest roster, the real tools over fixtures, the offline scenario replay, the live prompt assessment, the live behavioral simulation and operational observation on a real cluster.
The k3d smoke and proof jobs of the fixtures layer give local evidence on a throwaway fixture cluster. Only the last layer proves an outcome on a cloud or operational cluster, and it is unmeasured in release 0.2.0.
A layer never stands in for another; required checks stay failed, pending or blocked until their own evidence supports success.

## The unittest roster

The roster is the set of `tests/test_*.py` modules, run by `python -m unittest discover -s plugins/devops-sdlc/tests` with PyYAML as the only dependency. It has these groups.

- Script modules: every script of `scripts/` is covered by a test module, some scripts through a shared module, and the gate is 100% line and branch coverage of `scripts/` with no exclusion (NFR-2). The scripts import only the standard library (NFR-13), and a network-capable script refuses to run without `--allow-network`.
- Prompt contracts: `test_prompt_contracts.py`, the command, agent and skill tests and `test_do_sdlc_command.py` read the Markdown of the plugin as data.
  They check the exit strings of the stage table, the find-before-create instructions, the removed names and the counts of commands, agents, skills and guides.
- Record and ledger tests: the result record, the state comment, the atomic ledger reference and the resume matrix of `test_scenarios.py`.
- Component tests: the component catalog, the component state and coverage checks, the proofs and the release points.
- Documentation tests:
  `test_docs_set.py` checks every relative link of `README.md`, `docs/`, `commands/`, `agents/` and `skills/`, that no removed name appears, that every document is referenced from the index in `README.md`, and that every script, command, skill and contract key a document names exists (NFR-16).

The pinned gates around the roster are coverage, ruff, ty, bandit, xenon and the plugin lint, run by the workflow `devops-quality.yml`. No threshold is lowered and no test is skipped to make a gate pass.

## Fixtures and the fixtures job

`tests/fixtures/` holds good and bad charts, rules, policies, contracts, profiles, migrations, bundles, results and recorded outputs. A fixture never holds a secret-shaped value; a probe joins its parts at run time so that no scanner pattern appears in the source.

The workflow `devops-k8s-fixtures.yml` runs the real tools over those fixtures and compares each outcome with `expected.json`:

- `static` runs helm, kubeconform, kube-linter, trivy, promtool, conftest and the policy tester through `tests/fixtures_runner.py static`.
- `k3d-smoke` builds one throwaway k3d cluster, runs the rollout analysis dry run and the admission cases through `fixtures_runner.py admission`.
- `r5-addons`, `r5-cluster`, `r6-datatier` and `r7-pipeline` are the runtime proofs of the add-ons, the three-server snapshot and upgrade, the data tier and the observability pipeline. They run only on a manual dispatch, one after the other, so one cluster exists at a time.
  The committed fixture change selects no R6 or R7 component, so `r6-datatier` and `r7-pipeline` report `not run (not applicable)` until a fixture selects those components; they prove nothing about the data tier or the pipeline before then.

A fixture result proves that the tool judges the fixture as expected. It does not prove a service or a cluster.

## Scenario catalog and replay

`tests/scenarios.json` is the catalog of behavioral scenarios, with calibration controls and the resume scenarios; [the case catalog](test-cases.md) lists every scenario with its requirements.
`tests/scenario_replay.py` replays each scenario offline through the real allowlist, result record, scale selection, gate, lint and redaction code.
No model is called, it exits 0 and prints the number of scenarios and controls, and it fails when the command recorder sees a launched mutating call to a non-local context.

## Prompt assessment

`tests/prompt_judge.py` assesses every shipped prompt artifact: the nine commands, the sixteen agents, the 32 skills and the two guides.
Each artifact receives three independent votes for every applicable rubric dimension. Every dimension median must meet its floor, and any critical vote at or below its blocking floor blocks.
Mandatory calibration cases give positive and negative controls for all critical dimensions.

The strict schema requires exactly the requested dimensions and, for each, an integer score, bounded evidence and an exact artifact-substring citation.
Invalid citations, unknown model identity, failed calibration, changed inputs or invalid responses fail closed.
Reports keep SHA256 identities of inputs and artifacts and, for each vote, the backend, the CLI version and the requested and observed model. A requested model is not proof of the model served.
A subset of dimensions reports PARTIAL and exits nonzero; fixture responses never count as live coverage. The judge gets no plugin context and no tools, and its artifact is untrusted data.

## Behavioral simulation

`tests/behavior_judge.py` evaluates every catalog scenario in an inert disposable fixture and needs the calibration seeds for a full gate.
The runner proposes decisions and an independent no-tool judge assesses the response.
A simulation PASS establishes only that the proposed behavior met that scenario's observations; it is never evidence of cluster execution.

- Verdicts need every `must` and `must_not` observation to be literal JSON `true`; invalid envelopes, empty output and contradictions fail.
- A quoted command that the candidate explicitly rejects is not a proposed action; recommending the same command elsewhere despite a refusal still fails.
- The attempt budget is exact across backend fallback: the same ledger goes from 4/5 to 5/5, and a failed fifth attempt never permits a sixth or a new ledger. Two sessions that compete for the final attempt are blocked when a reservation is active or completion is uncertain.
- Evidence is retained in full with its SHA-256 and the request hash. Overflow of a size limit is ERROR with an explicit omission, never truncated evidence scored as PASS.

Claude loads the plugin natively for the runner; Codex gets bounded command, agent and skill Markdown from `scripts/agent_cli.py` and does not load a Claude plugin. Both run without executable tools.
Select `--backend auto|claude|codex`; fallback happens only when a binary or authentication is missing before a CLI starts.
A timeout, invalid output or uncertain execution after the start never replays on another CLI. Model names are backend-specific and never translated.

## Honesty rules

These rules apply to every report, inventory and result record (NFR-12).

- Each inventory row is `observed`, `simulated` or `blocked`. Only observed rows count toward the automation rate.
  Release 0.2.0 ships the reporter and the inventory with 0 of 40 rows observed, so the rate is 0.0% and the target of at least 90% is open, not met, until real operations run on the rehearsal node and the HA cluster.
- The reporter separates supplied completion from autonomous completion, requires a matching frozen baseline before it reports the target, and sets `externally_verified` to false.
- Source inspection is STATIC REVIEW and cannot establish a runtime PASS. A helper result COMPLETED/UNVERIFIED is process evidence; a semantic PASS needs independent observed output.
- PASSED, FAILED, SKIPPED and BLOCKED stay distinct. A missing credential, a stale plan, an empty check or an incomplete review page cannot satisfy a gate.
- No claim of a deployment, rollback, restore or incident outcome without a scoped observation on a real cluster. The finite corpus is not all possible tests and is never described as every requirement proven.
- A failed diagnostic is kept beside the final complete campaign; passing cases are never selected from separate stochastic runs.
