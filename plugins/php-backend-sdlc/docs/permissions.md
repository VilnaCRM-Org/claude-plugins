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
      "Bash(make:*)",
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
      "Bash(gh issue create:*)",
      "Bash(gh label list:*)",
      "Bash(gh run list:*)",
      "Bash(gh run view:*)",
      "Bash(gh run rerun --failed:*)"
    ]
  }
}
```

Everything build and test runs through `make` targets from the
[profile](profile-schema.md) `make` map or `docker compose exec php`
(container-only rule). Those two entries run whatever the target or the
container command does. For `git` and `gh` the list names single
subcommands: reading, staging, opening an issue and re-running failed
jobs.

### What still asks

A prefix rule cannot exclude a flag or a target, so a command whose prefix
could also merge, force-push, push to the default branch, skip hooks or
change a repository is not listed. Claude Code asks before each of these:

- `git commit` and `git push` (the finishing and review stages);
- `git switch`, `git checkout`, `git fetch`, `git remote add` and
  `git remote set-url` (branches and fork pull requests);
- `gh pr create`, `gh pr edit`, `gh pr comment`, `gh issue edit` and
  `gh label create`;
- `gh api`, including the calls that reply to and resolve review threads;
- the plugin's own scripts, apart from the checker below.

A headless session cannot answer a prompt, so there the command is denied
(see [Permission denials mid-loop](#permission-denials-mid-loop)).

### A project that already has `Bash(git:*)` or `Bash(gh:*)`

Earlier versions wrote these two entries. `/sdlc-setup` does not remove or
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
