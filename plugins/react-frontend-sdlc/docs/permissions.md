# Permissions

How plugin-spawned `claude` sessions get the access they need without
interactive prompts — and where the hard line sits.

## Default: `--permission-mode acceptEdits`

Every `claude -p` invocation the plugin makes (the AI review loop in
`scripts/ai-review-loop.sh`, the FR/NFR gate in `scripts/fr-nfr-gate.sh`)
runs with `--permission-mode acceptEdits`: file edits are accepted
automatically, while Bash commands still need to be covered by the
allowlist below. This is the plugin-wide default and the only mode its
scripts use.

## Review gate

The review gate runs its reviewers as isolated subagents or fresh `claude -p`
sessions and writes its record under `$(git rev-parse --git-dir)/review-gate/`,
so it never publishes a commit status and needs no extra token. The checker
(`skills/review-gate/scripts/review_gate_check.py`) is run with `python3` and
reads only that record. It is a plain `python3` call outside the six-entry
allowlist below. The workflows expand `$P` to the absolute plugin root in
the command text (never a shell variable), so the call matches the path-scoped
rule. `/fe-sdlc-setup` allows exactly that script, so a headless
run is not blocked at the finish step, with two entries in the git-ignored
`.claude/settings.local.json`:

```json
{
  "permissions": {
    "allow": [
      "Bash(python3 <root>/skills/review-gate/scripts/review_gate_check.py:*)",
      "Bash(python3 \"<root>/skills/review-gate/scripts/review_gate_check.py\":*)"
    ]
  }
}
```

`<root>` is the absolute plugin root, resolved from `${CLAUDE_PLUGIN_ROOT}`
when `/fe-sdlc-setup` runs. The two entries are the unquoted and the quoted
spelling of the same call (a rule matches the command text, and the finish
step quotes the path); neither allows another script or another `python3`
command, and a blanket `Bash(python3:*)` is never written. They live in the
local file because the path is machine-specific (setup adds the file to
`.git/info/exclude` if it is not ignored yet). A plugin update moves the root,
so re-run `/fe-sdlc-setup` afterwards. Fixes are committed and pushed by the
finish step, never by a reviewer.

## Publishing the FR/NFR gate status

`scripts/fr-nfr-gate.sh` posts the mandatory `BMAD FR/NFR Review Gate`
commit status (and its PR comment) to the repository that owns the PR. In a
fork checkout that is the **upstream** repository, so the publishing `gh`
credential must hold `statuses:write` and permission to comment there — the review comment is
part of the gate, so a comment that cannot be posted fails it just like a
status that cannot; a fork-only token cannot publish the gate, and the
script then fails closed and names this requirement. `--advisory` runs publish nothing and need no
write access.

The review session never holds that credential. It reads
contributor-controlled text (PR description, issues, diff), so the script
runs it through `claude_run_isolated` (`scripts/lib/common.sh`) as a
read-only sandbox: `--restricted --tools Read,Grep,Glob --strict-mcp-config`
leaves it no shell, no code execution and no file edits, ignores the
project's settings allowlist, and confines reads to the repository. The
script computes the change-set diff itself and passes it in. As defence in
depth the `GH_TOKEN` / `GITHUB_TOKEN` / enterprise token variables are unset,
an empty `GH_CONFIG_DIR` hides any stored `gh` login, git ignores global and
system config, credential helpers and the SSH agent, and `Bash(gh:*)`,
`Bash(git push:*)` and `Bash(git credential:*)` are denied. The script publishes the status and
comment itself, with its own credential, only after the session has
returned. For fork PRs, prefer a trusted upstream workflow (for example a
`pull_request_target` job that never checks out or executes the PR's code
with that token) as the least-privilege publisher, over a personal
maintainer token on a workstation.

## The settings.json allowlist

`/fe-sdlc-setup` writes (merge, never clobber) this allowlist into the
target repository's `.claude/settings.json` so the container-only
gates run unprompted:

```json
{
  "permissions": {
    "allow": [
      "Bash(make ci)",
      "Bash(make lint)",
      "Bash(bmalph init:*)",
      "Bash(bmalph implement:*)",
      "Bash(bmalph run --driver claude-code)",
      "Bash(docker compose exec dev:*)",
      "Bash(git status:*)",
      "Bash(git diff:*)",
      "Bash(git log:*)",
      "Bash(git show:*)",
      "Bash(git rev-parse:*)",
      "Bash(git merge-base:*)",
      "Bash(git ls-files:*)",
      "Bash(git check-ignore:*)",
      "Bash(git remote get-url:*)",
      "Bash(git add:*)",
      "Bash(git branch --show-current)",
      "Bash(gh auth status)",
      "Bash(gh repo view:*)",
      "Bash(gh pr view:*)",
      "Bash(gh pr list:*)",
      "Bash(gh pr checks:*)",
      "Bash(gh pr diff:*)",
      "Bash(gh issue view:*)",
      "Bash(gh issue list:*)",
      "Bash(gh label list:*)",
      "Bash(gh run list:*)",
      "Bash(gh run view:*)",
      "Bash(gh run rerun --failed:*)"
    ]
  }
}
```

This list prevents accidents; it is not a security boundary. The Makefile can
run any command on this machine, `docker compose exec dev` any command in the
container, and `git diff`, `git log` and `git show` can write files with
`--output`. Protect the default branch in any case.

The two `make` lines are an example: `/fe-sdlc-setup` writes one exact entry,
`Bash(make <target>)`, for each non-null target of the
[profile](profile-schema.md) `make` map. It never writes `Bash(make:*)`,
because `make --eval` and `make -f` run any command. `ai_review_loop`,
`fr_nfr_gate` and `post_review_findings` are left out because they write to
GitHub, and so is a target that needs arguments. The `docker compose exec`
entry names the repo's own dev service. The `bmalph` entries cover the
bootstrap and the stage-3 Ralph loop. The package manager has no entry:
`bun`, `pnpm` and `npm` can each run any code, so they ask. For `git` and
`gh` the list names single subcommands: reading, staging and re-running
failed jobs.

Some listed commands reach further than their names suggest:

- `git diff`, `git log` and `git show` write any file with `--output`,
  hooks and `.git/config` included;
- `git diff --no-index` prints any readable file;
- `git remote get-url` prints a token that is part of the URL;
- `git add -f` stages ignored files such as `.env`;
- `docker compose exec dev` can print the container's environment.

### What still asks

A prefix rule cannot exclude a flag or a target, so a command whose normal
use is to merge, push, skip hooks or change a repository is not listed.
Claude Code asks before each of these:

- `git commit` and `git push`;
- `git switch`, `git checkout`, `git merge` and `git fetch`;
- `gh issue create`, `gh issue edit`, `gh label create`, `gh pr create`,
  `gh pr edit` and `gh pr comment`;
- `gh api`, including the calls that reply to and resolve review threads;
- the package manager;
- the plugin's own scripts, apart from the checker above.

An exact `make` entry covers the plain call. A call that wraps it in a
variable, such as `CI_OUTPUT="$(make ci 2>&1)"` in the `code-review` skill,
sets a variable before it or adds arguments may still ask: Claude Code's
documentation does not say that the entry covers it.

A headless session cannot answer a prompt, so there the command is denied.

### Merge, never clobber

`/fe-sdlc-setup` never overwrites `.claude/settings.json`. It reads any
existing file, adds the missing entries to `permissions.allow` and leaves
everything else as it is. Earlier versions wrote `Bash(make:*)`,
`Bash(git:*)`, `Bash(gh:*)` and a package-manager prefix. Setup does not
remove or rewrite them; it names them and proposes the list above. Replace
them by hand, or ask it to, to get the prompts.

## Protect the default branch

Do this whatever the allowlist holds. Require pull requests with approving
reviews, apply the rule to administrators, and block force pushes and
deletion. That protection, not the allowlist, holds the merge boundary. It
only holds if the token the session uses cannot change or bypass it, so give
`gh` a token without repository administration rights. The plugin's
[safety rules](../hooks/safety-core.md) still apply, but they guide the agent
and are not an enforcement boundary.

## Unattended runs

To run the loop without prompts at the commit, push and pull-request
steps, a project may add the entries below itself. `/fe-sdlc-setup` never
adds them. Each also permits more than the step needs, because a prefix
rule cannot exclude a flag or a target:

| Entry | The loop needs it to | It also permits |
| --- | --- | --- |
| `Bash(git commit:*)` | commit fixes | `--no-verify` (skips git hooks), `--amend` |
| `Bash(git push:*)` | push the branch | `--force`, deleting remote branches, pushing to the default branch, `--no-verify`, any remote URL, tags, `--receive-pack=<command>` |
| `Bash(gh pr create:*)` | open the pull request | any base branch, labels (approval labels included) and reviewers, any repository (`--repo`), any local file as the body (`--body-file`) |
| `Bash(gh pr edit:*)` | refresh its description | changing the base branch, labels and reviewers, on any pull request of any repository (`--repo`), any local file as the body (`--body-file`) |
| `Bash(gh api graphql:*)` | read, answer and resolve review threads | every GraphQL mutation the token allows, in every repository it reaches: merging, approving, changing branch protection and other repository settings |

With these entries Claude Code no longer asks before the actions in the
last column, so set up [branch protection](#protect-the-default-branch)
first. Branches, fetches, the package manager and the other commands under
[What still asks](#what-still-asks) are not covered by these entries, so a
headless run can still stop there.

## `bypassPermissions`: Ralph-only opt-in

`bypassPermissions` is NEVER a default anywhere in this plugin and
`/fe-sdlc-setup` never writes it. It exists solely as a documented opt-in
for the Ralph driver (`bmalph`), where the autonomous loop runs unattended
by design. If you enable it there, that is your explicit decision for that
driver — nothing in the plugin, and nothing `/fe-sdlc-setup` does, will
enable it for you.

## Permission denials mid-loop

A non-interactive `claude` session that hits a permission denial cannot
prompt anyone. Per the [degrade matrix](degrade-matrix.md), the error
output is surfaced verbatim in the escalation report and points back to
this document. Fix: add the denied command pattern to `permissions.allow`
(or run the affected stage interactively once) and resume.
