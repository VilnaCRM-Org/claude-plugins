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
workflow runs unprompted:

```json
{
  "permissions": {
    "allow": [
      "Bash(bmalph:*)",
      "Bash(make:*)",
      "Bash(bun:*)",
      "Bash(docker compose exec dev:*)",
      "Bash(git:*)",
      "Bash(gh:*)"
    ]
  }
}
```

Six entries, matching how the plugin works:

- `Bash(bmalph:*)` — the BMAD runner: `/fe-sdlc-setup` step 2 runs
  `bmalph init`, and `/fe-sdlc-implement` drives the stage-3 Ralph loop
  through `bmalph implement` and `bmalph run --driver claude-code`.
- `Bash(make:*)` — every build/lint/test lane runs through a `make`
  target from the [profile](profile-schema.md) `make` map (the logical
  targets mapped by `make.lint_eslint`, `make.build`, `make.test_e2e`,
  and the rest of the map). The plugin never invents a raw host command
  for a lane the profile maps.
- `Bash(bun:*)` — the package manager from `framework.package_manager`,
  for the dependency operations the SDLC stages occasionally run directly
  (installing a new dependency, refreshing the lockfile).
- `Bash(docker compose exec dev:*)` — the container-only escape hatch: a
  single Jest test, a scoped Playwright spec, or an ad-hoc command run
  inside the repo's dev compose service without a dedicated `make` target.
- `Bash(git:*)` and `Bash(gh:*)` — the SDLC stages drive branch, commit,
  push, and PR/issue operations through `git` and the GitHub CLI.

### Merge, never clobber

`/fe-sdlc-setup` never overwrites `.claude/settings.json`. It reads any
existing file, unions these entries into `permissions.allow`
(deduplicating), and writes it back. A repo that already allowlists other
commands keeps every one of them — the plugin only adds its own entries,
it never replaces the array or the surrounding settings.

### The allowlist is adapted per repo

The block above is the SPA / component-library reference (bun). The
package-manager entry tracks `framework.package_manager`: on a repo whose
`framework.package_manager` is `pnpm` (a Next.js app) or `npm`,
`/fe-sdlc-setup` writes `Bash(pnpm:*)` / `Bash(npm:*)` instead of
`Bash(bun:*)`. The `docker compose exec` entry likewise names the repo's
own dev compose service. The shape stays the same; only the two
stack-specific tokens are filled from the profile.

### Why container-only

The container-backed lanes — the bundler (RSBuild / Next / Vite), Jest,
Playwright (E2E + visual), Stryker, Lighthouse, k6, memlab — run inside
Docker, reached through `make` targets or a direct `docker compose exec`
into the dev service. The package manager, `git`, and `gh` run host-side
(the dependency operations and the VCS/PR flow described above). The
allowlist grants exactly those two container surfaces plus the three
host commands; it never grants a broad `Bash(*)`. So a non-interactive
session can drive the full container toolchain and the VCS/PR flow, but
cannot run arbitrary host binaries.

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
