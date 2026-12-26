# Permissions

How plugin-spawned `claude` sessions get the access they need without
interactive prompts — and where the hard line sits (ADR-6).

## Default: `--permission-mode acceptEdits`

Every `claude -p` invocation the plugin makes (the AI review loop, the
FR/NFR gate) runs with `--permission-mode acceptEdits`: file edits are
accepted automatically, while Bash commands still need to be covered by
the allowlist below. This is the plugin-wide default and the only mode
its scripts use.

## The settings.json allowlist

`/sdlc-setup` writes (merge, never clobber) this allowlist into the
target repository's `.claude/settings.json` so reading and routine
steps of the container-only workflow run unprompted:

```json
{
  "permissions": {
    "allow": [
      "Bash(make ci)",
      "Bash(make tests)",
      "Bash(docker compose exec php:*)",
      "Bash(git status:*)",
      "Bash(git diff:*)",
      "Bash(git log:*)",
      "Bash(git show:*)",
      "Bash(git rev-parse:*)",
      "Bash(git merge-base:*)",
      "Bash(git ls-files:*)",
      "Bash(git check-ignore:*)",
      "Bash(git remote get-url:*)",
      "Bash(git branch --show-current)",
      "Bash(git add:*)",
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
run any command on this machine, `docker compose exec php` any command in the
container, and `git diff`, `git log` and `git show` can write files with
`--output`. Protect the default branch in any case.

The two `make` lines are an example: `/sdlc-setup` writes one exact entry,
`Bash(make <target>)`, for each non-null target of the
[profile](profile-schema.md) `make` map. It never writes `Bash(make:*)`,
because `make --eval` and `make -f` run any command. A target that needs
arguments is left out, so it asks. So are the targets of
`make.post_review_findings`, `make.fr_nfr_gate` and `make.ai_review_loop`,
which write to GitHub. For `git` and `gh` the list names single
subcommands: reading, staging and re-running failed jobs.

Some listed commands reach further than their names suggest:

- `git diff`, `git log` and `git show` write any file with `--output`,
  hooks and `.git/config` included;
- `git diff --no-index` prints any readable file;
- `git remote get-url` prints a token that is part of the URL;
- `git add -f` stages ignored files such as `.env`;
- `docker compose exec php` can print the container's environment.

### What still asks

A prefix rule cannot exclude a flag or a target, so a command whose normal
use is to merge, push, skip hooks or change a repository is not listed.
Claude Code asks before each of these:

- `git commit` and `git push` (the finishing and review stages);
- `git switch`, `git checkout`, `git fetch`, `git remote add` and
  `git remote set-url` (branches and fork pull requests);
- `gh issue create`, `gh issue edit`, `gh label create`, `gh pr create`,
  `gh pr edit` and `gh pr comment`;
- `gh api`, including the calls that reply to and resolve review threads;
- the plugin's own scripts, apart from the checker below.

An exact `make` entry covers the plain call. A call that wraps it in a
variable, such as `CI_OUTPUT="$(make ci 2>&1)"` in the `code-review` skill,
sets a variable before it or adds arguments may still ask: Claude Code's
documentation does not say that the entry covers it.

A headless session cannot answer a prompt, so there the command is denied
(see [Permission denials mid-loop](#permission-denials-mid-loop)).

### A project that already has a broad entry

Earlier versions wrote `Bash(make:*)`, `Bash(git:*)` and `Bash(gh:*)`. `/sdlc-setup` does not remove or
rewrite them; it names them and proposes the list above. Replace them by
hand, or ask it to, to get the prompts.

The review gate runs its bundled checker with `python3`
(`skills/review-gate/scripts/review_gate_check.py`, read-only on a JSON
record in the git directory). `/sdlc-setup` allows exactly that script, so
a headless run is not blocked at the finish step, with two entries in the
git-ignored `.claude/settings.local.json`:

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
when `/sdlc-setup` runs. The two entries are the unquoted and the quoted
spelling of the same call (a rule matches the command text, and the finish
step quotes the path); neither allows another script or another `python3`
command, and a blanket `Bash(python3:*)` is never written. They live in the
local file because the path is machine-specific (setup adds the file to
`.git/info/exclude` if it is not ignored yet). A plugin update moves the root,
so re-run `/sdlc-setup` afterwards. The gate's reviewers themselves only read
the repository.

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
steps, a project may add the entries below itself. `/sdlc-setup` never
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
first.

Branches, fetches and the other commands under
[What still asks](#what-still-asks) are not covered by these entries, so a
headless run can still stop there.

## `bypassPermissions`: Ralph-only opt-in

`bypassPermissions` is NEVER a default anywhere in this plugin and
`/sdlc-setup` never writes it. It exists solely as a documented opt-in
for the Ralph driver (`bmalph run`), where the autonomous loop runs
unattended by design. If you enable it there, that is your explicit
decision for that driver — nothing in the plugin will enable it for
you.

## Permission denials mid-loop

A non-interactive `claude` session that hits a permission denial cannot
prompt anyone. Per the [degrade matrix](degrade-matrix.md), the error
output is surfaced verbatim in the escalation report and points back to
this document. Fix: add the denied command pattern to
`permissions.allow` (or run the affected stage interactively once) and
resume.
