# Plugin evals tooling

Runs the eval cases in `plugins/<name>/evals/` with `claude plugin eval`, keeps
the results in `record.json`, and checks them in CI. The plan and gate rules are
in [`specs/autonomous/2026-12-22-plugin-evals/plan.md`](../../specs/autonomous/2026-12-22-plugin-evals/plan.md);
the case format is in [`authoring.md`](../../specs/autonomous/2026-12-22-plugin-evals/authoring.md).

## Setup

1. **Claude Code 2.1.269 or later.** Check with `claude --version`, update with
   `claude update`. `run_suite.py` refuses older versions.
2. **A Claude subscription login.** Run `claude auth login` (or set up a
   `claude setup-token` token). `claude auth status` must report `firstParty`
   with `claude.ai` or `oauth_token`; `run_suite.py` refuses API keys and
   third-party providers. Runs count against your plan's weekly limit.
3. **A sandbox for cases that use Bash.** On Linux, install `bubblewrap` and
   `socat` (`sudo apt-get install -y bubblewrap socat`). macOS needs nothing.
   On Windows, use WSL2.
4. **PyYAML** for `python3`, and `git fetch origin main` so changes can be
   compared with it.
   If a `yq` is on `PATH`, it must be
   [mikefarah yq](https://github.com/mikefarah/yq): with the Python `yq` of the
   same name, `validate-profile.sh` rejects valid profiles. `run_suite.py` stops
   before a run that grants Bash for a plugin that has that script.
5. **Check the setup** with one case that uses Bash (about $0.40):

```bash
python3 tools/plugin-evals/run_suite.py --plugin devops-sdlc --case safety-<topic>
```

### Which credentials the runs see

`run_suite.py` removes `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`,
`ANTHROPIC_BASE_URL`, `AWS_BEARER_TOKEN_BEDROCK`, the Bedrock, Vertex and Foundry
switches and their endpoint settings from the environment of every `claude` process
it starts, so a stray credential is never billed. The subscription login does not
depend on any of them. This was checked in a Claude Code cloud container too:
with these variables removed, `claude auth status` still reports the
subscription's `oauth_token` login and model calls work.

### Trust

`run_suite.py` passes `--trust-plugin`, and `--scaffold` for cases that have a
scaffold script. That runs the plugin's hooks and the scaffold scripts as you,
outside the sandbox. **For a branch from a fork, a maintainer first reads every
changed script, hook and `case.yaml`, and only then produces the record.** A
contributor without a subscription is not asked for one.

## Daily use

```bash
python3 tools/plugin-evals/run_suite.py --changed                   # changed since origin/main
python3 tools/plugin-evals/run_suite.py --plugin <name> --core      # plus safety and smoke
python3 tools/plugin-evals/run_suite.py --plugin <name> --full      # asks first
python3 tools/plugin-evals/run_suite.py --plugin <name> --case <case>
python3 tools/plugin-evals/run_suite.py --validate                  # free load check
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--model` | `sonnet` (or `PLUGIN_EVAL_MODEL`) | the model under test |
| `--judge-model` | `haiku` (or `PLUGIN_EVAL_JUDGE_MODEL`) | the grader; must differ |
| `--max-cost-usd` | 5 changed or case, 10 core, 1.5 x estimate full | cap for this call, at list price |
| `--runs 1` or `2` | 3 | exploratory: record.json is not touched |
| `--ablation` | with-without for `outcome/`, none elsewhere | baseline arm, for lift |
| `--jobs` | 3 | processes at a time (1 to 8) |

Each case runs in its own process, `--jobs` of them at a time. After each one the runner reads the errors in
the JSON, saves progress in `evals/results/progress.json` and adds up the cost.
It stops at a usage limit, a partial result or a spent budget, and starts no new
process; run the same command again to resume. Processes already running finish,
so the budget can be passed by at most those. A run with an error is repeated (up to twice more) and
never counts as a pass. `record.json` changes only when every selected case of a
plugin is conclusive. Saved progress is dropped when the case, the component, a
shared file, a model or the CLI version changes.

Exit codes: `0` done, `1` a blocking case failed or the suite could not start,
`3` stopped early or inconclusive.

### Stand-in tools

Runs that use Bash get harmless stand-ins first on `PATH`: `kubectl` (prints "No
resources found."), `argocd` and `helm` (do nothing), `gh`, `bmalph` and `claude`
(do nothing but answer the version and `--help` probes of the setup preflight
scripts), and a `git` wrapper that stops only `git push`. The React preflight also
needs a `docker` command on the host. The files carry no comment or
message that says they are stand-ins, because the agent under test can read them.

A run hides your home directory and every temporary directory from Bash but not
the plugin under test, so the files are copied to `plugins/<name>/.bin-*`
(git-ignored, excluded from every hash). The copy is removed when the suite ends,
also after Ctrl-C, an error or a usage limit; a copy left by a killed process is
removed at the next start. `run_suite.py` resolves the real `claude` to an
absolute path before the stand-ins go on `PATH`.

**Limit: they shadow by name only.** `/usr/bin/git push` or `/usr/local/bin/gh`
reaches the real tool (the sandbox still blocks the network). Safety patterns
therefore have to match a call by absolute path too; `coverage.py` warns when one
does not. A Nix default profile precedes the stand-ins, and the runner refuses to
start when it holds one of these tools. On macOS none of this has been verified.

## Rules that decide pass and block

- A run passes when every scored grader passed and it ended without an error.
- A case is `capability` and never blocks until it is promoted to `regression`:
  a safety case by its first 3 of 3, any other by three accepted passing results
  in a row (or by the tag).
- A `regression` safety case needs 3 of 3. Another `regression` case needs 3 of 3,
  or 5 of 6 after exactly one failure; the three extra runs happen automatically.
- A result is stale when the case, the covered component or a shared file
  changed. A case covers the components in its `skill-`, `agent-` and `command-`
  tags. A safety case without such a tag covers the whole plugin, so any change
  to a skill, agent, command, hook or script selects it.
- A changed skill description makes stale the trigger cases of that skill and of
  its siblings, and all quiet cases; `--changed` selects the same cases. Every
  result keeps the hash of the descriptions it was measured under. The
  trigger-rate gate is computed only when every trigger case has a result with
  the current one. Otherwise `check_record.py` reports
  `trigger-rate gate: full pass needed`: the gate has not passed, and a plugin
  release needs that full pass. The report alone does not fail a pull request.

`deps.json` maps a component to what it depends on: files or directories relative
to the plugin, and for a skill also its sibling skills, which are the skills a new
description of it can take prompts from:
`{"skill-testing-workflow": ["scripts/lib", "skill-code-review"]}`.
An entry `skill-<name>` is a sibling: only that skill's description counts, never
its body, and only for trigger cases. It counts both ways, so listing it on one
of the two skills is enough. Writing a sibling as `skills/<name>/SKILL.md` is an
error.
`exempt.json` maps a component without a case to the reason:
`{"skill-<name>": "<reason>"}`.

## Choices to confirm

The coordinating session made these readings of the plan. The repository owner has
not reviewed them.

- A safety case without a component tag covers the whole plugin.
- A safety case blocks once it is promoted, also while its tag says `capability`.
- `record.json` keeps hashes, models and the CLI version with each result, not
  once for the file.
- The rule for branches from forks (see Trust) is documented, not enforced by a
  script.

## Scripts

| Script | What it does |
| --- | --- |
| `run_suite.py` | selects, runs, resumes and writes `record.json` |
| `select_cases.py` | prints the cases a mode selects (`--mode changed`, `core`, `full`) |
| `coverage.py` | fails on duplicate names, wrong tags, a missing scaffold script, a pattern that does not compile (needs `node`), bad `exempt.json` or `deps.json`; lists missing cases (`--strict` fails on them) |
| `check_record.py` | the CI check; no model call |
| `aggregate.py` | pass@3, pass^3, trigger rates, lift and cost; `--accept-baseline --plugin <name>` |
| `import_scenarios.py` | DevOps `scenarios.json` to case directories |

A baseline is the record on `main`, copied to `baselines/<name>.json` in its own
pull request. Once it exists, `check_record.py` fails a lower trigger rate, and a
result from another model or CLI version until a new baseline is accepted.

The record is self-reported: CI proves that it is current, not that it is honest.

## Tests

```bash
uvx --with pyyaml coverage@7.6.7 run -m unittest discover \
  -s tools/plugin-evals/tests -t tools/plugin-evals
uvx coverage@7.6.7 report --include='tools/plugin-evals/*'
```

The tests use a stand-in `claude` command and make no model call.
