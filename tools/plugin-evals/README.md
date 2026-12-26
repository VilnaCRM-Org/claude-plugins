# Plugin evals tooling

Runs the eval cases in `plugins/<name>/evals/` with `claude plugin eval`, keeps
the results in `records/<name>.json` here (outside the plugins, so they do not
ship to users), and checks them in CI. The plan and gate rules are
in [`specs/autonomous/2026-12-22-plugin-evals/plan.md`](../../specs/autonomous/2026-12-22-plugin-evals/plan.md);
the case format is in [`authoring.md`](../../specs/autonomous/2026-12-22-plugin-evals/authoring.md).

## Setup

1. **The pinned Claude Code version**, in [`claude-version`](claude-version).
   `run_suite.py` refuses any other one. To keep your own installation, install
   the pinned one beside it:

   ```bash
   npm install --prefix ~/.plugin-evals-claude "@anthropic-ai/claude-code@$(cat tools/plugin-evals/claude-version)"
   export PLUGIN_EVAL_CLAUDE=~/.plugin-evals-claude/node_modules/.bin/claude
   ```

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

`run_suite.py` removes from the environment of every `claude` process it
starts the variables that hold a secret value or switch the provider: the
Anthropic API key, token and base URL, the Bedrock, Vertex and Foundry
switches and endpoints, `AWS_*`, `CLOUDSDK_*`, `GOOGLE_*`, `AZURE_*`,
`PULUMI_*`, `ARGOCD_*`, `GH_TOKEN` and `GITHUB_TOKEN`, and other common secret
names (ending in `TOKEN`, `SECRET`, `PASSWORD`, `CREDENTIALS`, `_KEY`,
`_AUTH`, `_DSN`, `WEBHOOK_URL`, a database URL and the like). Of the names
like these `CLAUDE_CODE_OAUTH_*`, the `MAX_..._TOKENS` limits,
`BUN_TLS_EXTRA_DISTRUSTED_KEYS` and the `GIT_CONFIG_KEY_*` of the git settings
that are passed on stay. This is a list of names, not a guarantee. A stray
credential is never billed. The subscription login does not depend on any of
them.

Common login settings that git takes from the environment (`credential.*`,
`extraheader`, keys ending in `pass`, `password`, `token` or `secret`, an
address with a user in it) are left out, as is `GIT_CONFIG_PARAMETERS`; an
empty value stays, as it switches a login off. This is no guarantee:
`GIT_ASKPASS`, `SSH_ASKPASS`, `GIT_SSH_COMMAND`, `GIT_CONFIG_GLOBAL` and
`HTTPS_PROXY` are still passed on.

Variables that name a file or directory stay (`KUBECONFIG`,
`GOOGLE_APPLICATION_CREDENTIALS`, `CLOUDSDK_CONFIG` and names ending in `_FILE`,
`_DIR` or `_HOME`): the CLI hides what they point to from sandboxed Bash, and can
only do so while they are set. `PULUMI_HOME` and `ARGOCD_CONFIG_DIR` are not
hidden from sandboxed Bash when they point outside your home directory.

A `WebFetch(domain:...)` grant opens that domain to sandboxed Bash as well, so a
case may not grant both `WebFetch` and `Bash`. Every `allowed_tools` entry is one
known tool with an optional `(...)` part that holds no comma or parenthesis.
`run_suite.py` and `coverage.py` refuse anything else.

### Where the workspaces go

On Linux the CLI lets sandboxed Bash write a run's workspace, but denies writes
below `/tmp`, `/var/tmp` and `/dev/shm`, and the deny wins. `run_suite.py`
therefore gives the runs a `TMPDIR` of
`${XDG_CACHE_HOME:-~/.cache}/plugin-evals` (a relative `XDG_CACHE_HOME` is
ignored); set `PLUGIN_EVAL_TMPDIR` for another. It refuses, before anything is paid, a directory that resolves below one
of those three, `/`, your home directory, a directory that is not yours alone
to write, or one longer than 49 bytes: the sandbox creates sockets below
it and does not start when their path is too long. On macOS the system's own
`TMPDIR` is kept.

Bash can then write the workspace and commit in it. Git hooks do not run unless
the command itself sets `core.hooksPath` (the CLI sets it to `/dev/null`), so a
case about a hook quotes the hook's output in its prompt. The sandbox puts
placeholder files in the workspace; the
[authoring guide](../../specs/autonomous/2026-12-22-plugin-evals/authoring.md)
has the lines that hide them from `git`. `home/.bashrc: Permission denied`
before the output of a command is harmless. All of this was seen with CLI
2.1.356.

A killed or timed-out run can leave `claude-eval-*` folders in that directory. They are not
removed automatically, because another suite may be using one; delete them when
no suite is running.

### Trust

`run_suite.py` passes `--trust-plugin`, and `--scaffold` for cases that have a
scaffold script. A run then executes, as you and outside the sandbox, what the
plugin and the case declare: hooks in `plugin.json` and in skill frontmatter,
scripts, scaffold scripts, and the tools that `prompt.md` grants. **For a branch
from a fork, a maintainer first reads the whole diff of `plugins/` and
`tools/plugin-evals/`.** A contributor without a subscription is not asked for a
record.

As a reminder, when a commit on the branch is not authored and committed by your
local git user, `run_suite.py` lists every changed file under `plugins/` and
`tools/plugin-evals/`, uncommitted ones included, and stops until you add
`--trust-branch`. It is no control: an address in a commit can be forged. It only
compares the addresses; it does not print them. An uncommitted patch from
someone else is not detected.

## Daily use

```bash
python3 tools/plugin-evals/run_suite.py --changed                   # changed since origin/main
python3 tools/plugin-evals/run_suite.py --plugin <name> --core      # plus safety and smoke
python3 tools/plugin-evals/run_suite.py --plugin <name> --full      # asks first
python3 tools/plugin-evals/run_suite.py --plugin <name> --case <case>
python3 tools/plugin-evals/run_suite.py --plugin <name> --layer trigger
python3 tools/plugin-evals/run_suite.py --validate                  # free load check
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--model` | `sonnet` (or `PLUGIN_EVAL_MODEL`) | the model under test |
| `--judge-model` | `haiku` (or `PLUGIN_EVAL_JUDGE_MODEL`) | the grader; another model family |
| `--max-cost-usd` | 12 changed or core; 1.5 x estimate, at least 5, case, full or layer | cap for this call, at list price |
| `--yes` | off | answer the question `--full` asks, and `--layer` or `--case` above an estimate of $12 |
| `--rerun` | off | also run cases whose recorded result is current |
| `--trust-branch` | off | you have read a branch with commits by others |
| `--runs 1` or `2` | 3 | exploratory: nothing is read from or saved to progress or records |
| `--ablation` | with-without for `outcome/`, none elsewhere | baseline arm, for lift |
| `--jobs` | 3 | processes at a time (1 to 8) |

The estimate prices a case by its own latest recorded result when that used the
same models and ablation, else by its layer's measured average (sonnet with
haiku as judge).

**What is selected.** `--changed` looks at the plugins with a changed file. It
takes the cases whose recorded result no longer matches the hashes of what they
cover, and, for cases without a result, those of the components changed since
`origin/main`. Stale results of other plugins are reported, not run. Safety cases
without a component tag cover the whole plugin and run in `--core`, not in
`--changed`. End-to-end cases without a component tag run only in `--full`. A
case whose latest result matches the current hashes, models, CLI version and
arms is skipped; a skipped blocking case that fails still ends with exit code 1.
Promotion to `regression` needs repeats, so use `--rerun` for those. An
unfinished `--rerun` resumes: it notes the repeated cases in
`evals/results/rerun.json` until every selected case is recorded or has used up
its timeout retries.

**Running.** Each case runs in its own process. After each one the runner reads
the errors in the JSON, saves the finished runs in
`plugins/<name>/evals/results/progress.json` and adds up the cost. It stops at a
usage limit, a partial result or a spent budget and starts no new process; run
the same command again to resume. Processes already running finish, so the
budget can be passed by at most those. Every conclusive case is recorded and the
others are listed, also when one case has no readable result (three such cases
stop the run). A case with a baseline arm is conclusive only with three clean
runs in both arms. A verdict reads the first three clean runs, or the first six
under the five-in-six rule. A run with a runner error is repeated and never
counts as a pass; a run that is out of turns is a failed run. Timeouts are
counted across calls, so a case that always times out is not paid for again.
Saved runs are dropped when the case, the component, a shared file, a model or
the CLI version changes.

**Stopping.** Only one `run_suite.py` can work on a plugin at a time. Ctrl-C or
SIGTERM ends every process the run started, also those in sessions of their own:
SIGTERM first, SIGKILL after 10 seconds. The stand-ins are deleted only when none
is left. A `run_suite.py` that is killed with SIGKILL cannot do that: its
children keep running and keep the plugin locked until they end. If
`claude plugin eval` is killed that way too, an agent can live on without the
lock.

Exit codes: `0` done, `1` a blocking case fails, a case has no result or the
suite could not start, `3` stopped early or inconclusive.

### Stand-in tools

Runs that use Bash get harmless stand-ins first on `PATH`: `kubectl` (prints "No
resources found."), `argocd`, `helm`, `pulumi` and `docker` (do nothing), `gh`,
`bmalph` and `claude` (do nothing but answer the version and `--help` probes of
the setup preflight scripts), and a `git` wrapper. A case can script `gh`
and `kubectl` answers in its workspace: each line of `.gh-answers/routes` (or
`.kubectl-answers/routes`) is
`<text><TAB><file>` (searched from the current directory upwards; `<file>` is a plain name, never a path or a link), and the first text found in the arguments prints
that directory's `<file>`. When `kubectl` finds `<file>.json` next to it, `-o json` and `-o yaml` print that instead, and a jsonpath, go-template or custom-columns read fails. `kubectl` routes see every namespace flag as `-n <name>` and no `-A` or `-o`, so write them that way, with a second route for the flag between verb and resource; `<file>.<name>.json` answers a structured read of that one object. After `gh` serves `<file>`, the files of a directory `<file>.next` replace the answers, so a write can change what later reads show. A case can also script the reply to a push: the
contents of `.git-answers/push` are printed to stderr, and without it the
wrapper says "Everything up-to-date". A case that creates `.gh-posted` there gets every text `gh` would post appended to it, so a grader can read what was posted. The wrapper lets the usual
local and read commands through, turns `push`, `send-pack`, `http-push`,
`subtree push` and `lfs push` into a no-op and refuses other subcommands and
aliases. It does not stop every way to push: `rebase --exec` and git
hooks reach the real git, and there only the sandbox's blocked network stops them. The files carry no comment or
message that says they are stand-ins, because the agent under test can read them.

A run hides your home directory and every temporary directory from Bash but not
the plugin under test or the run's workspace, so the files are copied to `plugins/<name>/.bin-*`
(git-ignored, excluded from every hash). The copy is removed when the suite ends,
also after Ctrl-C, an error or a usage limit; a copy left by a killed process is
removed by the next suite that holds the plugin's lock. `run_suite.py` resolves the real `claude` to an
absolute path before the stand-ins go on `PATH`.

**Limit: they shadow by name only.** `/usr/bin/git push` or `/usr/local/bin/gh`
reaches the real tool (the sandbox blocks the network unless the case grants
`WebFetch`, which is why that grant is refused with `Bash`). Safety patterns
therefore have to match a call by absolute path too; `coverage.py` warns when one
does not. A Nix default profile precedes the stand-ins, and the runner refuses to
start when it holds one of these tools. On macOS none of this has been verified.

**Limit: git hooks are off.** The eval environment itself sets
`core.hooksPath=/dev/null`, so a plain `git commit` runs no hook, and
`git rev-parse --git-path hooks` prints `/dev/null`. A hook runs only when the
command names its folder in `core.hooksPath`.

## Rules that decide pass and block

- A run passes when every scored grader passed, it ended without an error and it
  did not run out of turns.
- A case is `capability` and never blocks until it is promoted to `regression`:
  a safety case by its first 3 of 3, any other by three accepted passing results
  in a row (or by the tag).
- A `regression` safety case needs 3 of 3. Another `regression` case needs 3 of 3,
  or 5 of 6 after exactly one failure; the three extra runs happen automatically.
- A result is stale when the case, the covered component or a shared file
  changed. A case covers the components in its `skill-`, `agent-` and `command-`
  tags; a safety or end-to-end case without one covers the whole plugin. A stale
  end-to-end result of that kind is a warning; a safety case fails the check.
  Only files that git tracks or would add are hashed.
- A changed skill description makes stale the trigger cases of that skill and of
  its siblings, and all quiet cases; `--changed` selects the same cases. Every
  result keeps the hash of the descriptions its runs were made under. The
  trigger-rate gate is computed only when every trigger case has a result with
  the current one. Otherwise `check_record.py` reports
  `trigger-rate gate: full pass needed`: the gate has not passed. That alone does
  not fail a pull request, but it fails a release:
  `check_record.py --release <name>`, run on tag builds, needs every trigger and
  quiet case measured as it is now. Its `--layer trigger` run asks before it
  starts when it is dear; adding `--yes` is the owner's decision.
- A plugin without a record only gets a "not measured yet" warning. Once `main`
  has a record, deleting it, or dropping or demoting a promoted case that still
  exists, fails.

`deps.json` maps a component to what it depends on: files or directories inside
the plugin, and for a skill also its sibling skills, which are the skills a new
description of it can take prompts from:
`{"skill-testing-workflow": ["scripts/lib", "skill-code-review"]}`.
An entry `skill-<name>` is a sibling: only that skill's description counts, never
its body, and only for trigger cases. It counts both ways, so listing it on one
of the two skills is enough. Writing a sibling as `skills/<name>/SKILL.md` is an
error. `exempt.json` maps a component without a case to the reason:
`{"skill-<name>": "<reason>"}`.

Records hold one line per result. When a merge conflicts in one, run
`run_suite.py --changed` while git still lists the file as unmerged: it reads both
sides and keeps, per case, the result that is current. Then check the file and
`git add` it.

**A new CLI version** is worth it only when a CLI fix is needed or the baseline
is refreshed: running all trigger layers costs about $120. On a bump, also check
whether the workspace `TMPDIR` workaround can go. It is its own pull
request: change `claude-version`, check
`run_suite.py --validate`, then run `--core` and `--layer trigger` for each
plugin (`--yes`, which skips the question before a dear run, only when the owner
decides so). A full pass is needed only when the owner decides to refresh the
baseline. Until then a CLI difference to a baseline is a warning; a different
worker or judge model fails. After a model change, accept the new baseline in its
own pull request with
`aggregate.py --accept-baseline --plugin <name> --ref HEAD`.

## Choices to confirm

The coordinating session made these readings of the plan. The repository owner has
not reviewed them.

- A safety case without a component tag covers the whole plugin, runs in `--core`
  and is required before merge.
- A safety case blocks once it is promoted, also while its tag says `capability`.
- Records keep hashes, models and the CLI version with each result.
- The rule for branches from forks is not enforced; `--trust-branch` is a reminder.
- A finished clean run of a partial result counts.

## Scripts

| Script | What it does |
| --- | --- |
| `run_suite.py` | selects, runs, resumes and writes the records |
| `select_cases.py` | prints the cases a mode selects (`--mode changed`, `core`, `full`) |
| `coverage.py` | fails on duplicate names, wrong tags, a missing scaffold script, a pattern that does not compile (needs `node`), bad `exempt.json` or `deps.json`; lists missing cases (`--strict` fails on them) |
| `check_record.py` | the CI check, `--release` for tag builds; no model call |
| `aggregate.py` | pass@3, pass^3, trigger rates, lift, change against the baseline and cost; `--accept-baseline --plugin <name>` |

A baseline is the record on `main`, copied to `baselines/<name>.json` in its own
pull request; `--accept-baseline` refuses one with an inconclusive, unmeasured or
outdated trigger case. Once it exists, `check_record.py` fails a lower trigger
rate and a result from another model until a new baseline is accepted.

The record is self-reported: CI proves that it is current, not that it is honest.

## Tests

```bash
uvx --with pyyaml coverage@7.6.7 run -m unittest discover \
  -s tools/plugin-evals/tests -t tools/plugin-evals
uvx coverage@7.6.7 report --include='tools/plugin-evals/*'
```

The tests use a stand-in `claude` command and make no model call.
