---
description: "Prepare a PHP backend repository for the SDLC loop: preflight, project profile, governance blocks, permissions"
argument-hint: "[--refresh]"
---

# /sdlc-setup — environment and profile setup (FR-2)

Prepare the current repository for the php-backend-sdlc loop. Re-running
is safe: outside the managed artifacts (profile, governance blocks,
permissions allowlist) nothing is touched, and an existing profile is
never overwritten unless the user passed `--refresh` (NFR-3).

## Inputs

- Target repository: the current working directory (must be a git work
  tree — preflight enforces this).
- Optional argument `--refresh`: regenerate `.claude/php-sdlc.yml` from
  detection even when it already exists. Without it, an existing profile
  is kept and only a drift diff is shown.
- No profile is required on entry — this command creates it (the
  "first action is `validate-profile.sh`" rule from the stage contract
  applies to every other command, not to `/sdlc-setup` itself).

## Procedure

1. **Preflight** — run:

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/setup-preflight.sh" --report
   ```

   If it exits non-zero, ABORT immediately: print the FAIL rows and
   their named remediations verbatim and stop. Do not attempt later
   steps with a broken toolchain (FR-2 abort-on-FAIL).

2. **BMAD bootstrap (fresh repo only)** — if `_bmad/` does not exist in
   the target repository, run `bmalph init` non-interactively. Surface
   any failure output verbatim and abort — never mask or retry a failed
   bootstrap (A2). If `_bmad/` already exists, skip this step and say so.

3. **Generate the project profile** — run:

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/generate-profile.sh"
   ```

   Append `--refresh` if and only if the user passed it. Default mode
   keeps an existing profile and prints the detection diff; report that
   diff to the user instead of silently changing anything (NFR-3).

4. **Validate the profile** — run:

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"
   ```

   On exit 1, show every `VIOLATION:` line, then enter the bounded
   fix-retry loop below: if a violation is a detection gap the user can
   fix in place, regenerate and re-validate (step 4), counting the
   attempt against `MAX_ITERATIONS`. Crucially, the loop's regenerate
   step MUST pass `--refresh` so the corrected repository signals
   actually overwrite the invalid profile — the default step-3 generate
   keeps the existing file (NFR-3) and would make every retry a no-op,
   so the loop can never converge without it. This in-loop `--refresh`
   does not violate NFR-3's no-silent-overwrite rule: the user has
   already seen the `VIOLATION:` lines and is explicitly correcting the
   detection gap, so the overwrite is the acknowledged remedy, not a
   silent change. Concretely, each retry runs:

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/generate-profile.sh" --refresh
   "${CLAUDE_PLUGIN_ROOT}/scripts/validate-profile.sh"
   ```

   Only ABORT once the loop is exhausted or a violation is not fixable
   by re-detection — then tell the user to either fix the profile by
   hand or re-run `/sdlc-setup --refresh` after correcting the
   repository signals the detector reads.

5. **Inject governance blocks** — run:

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/inject-governance.sh"
   ```

   This maintains the managed `<!-- php-backend-sdlc:begin/end -->`
   block in `CLAUDE.md` and `AGENTS.md`; user content outside the
   markers is never modified.

6. **Permissions allowlist (ADR-6)** — ensure `.claude/settings.json`
   in the target repository carries the allowlist that lets
   plugin-spawned `claude -p … --permission-mode acceptEdits` sessions
   run the container-only workflow's reading and routine steps without
   interactive prompts:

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

   The two `make` lines are an example. Write one exact entry,
   `Bash(make <target>)`, for each non-null value of the profile's `make`
   map, and never `Bash(make:*)`: `make --eval` or `make -f` would run any
   command. Leave out a value that is not a plain target name (letters,
   digits, `.`, `_`, `-`, not starting with `-`) and a target that needs
   arguments, so that it asks. Leave out the values of
   `make.post_review_findings`, `make.fr_nfr_gate` and
   `make.ai_review_loop` too: those targets write to GitHub, so they ask.

   Say this here and again in the step-7 summary:

   > This list prevents accidents; it is not a security boundary. The Makefile can
   > run any command on this machine, `docker compose exec php` any command in the
   > container, and `git diff`, `git log` and `git show` can write files with
   > `--output`. Protect the default branch in any case.

   Merge, do not clobber: if the file exists, add only the missing
   entries to `permissions.allow` and leave every other setting intact.
   If `permissions.allow` already holds `Bash(make:*)`, `Bash(git:*)` or
   `Bash(gh:*)` (or the `Bash(make *)` spelling and so on), do not rewrite
   it and add no entry for that program beside it: name the broad entry,
   say that it lets any such command run without asking (`make --eval`,
   merges, force pushes, `gh api` writes), and propose the list above as
   its replacement. The user decides.

   Do not add `gh issue create`, `git commit`, `git push`,
   `gh pr create`, `gh pr edit`, `gh pr comment`, `gh pr merge` or
   `gh api`: a prefix rule cannot exclude a flag or a target, so these are
   left for Claude Code to ask about.
   Document in your summary that `bypassPermissions` is a Ralph-driver
   opt-in only — `/sdlc-setup` never writes it and nothing in this
   plugin defaults to it.

   The review gate's finish step also runs the bundled checker. Allow
   exactly that script, and nothing broader than it, in the git-ignored
   `.claude/settings.local.json` (never in the committed
   `.claude/settings.json`, because the entry holds a machine-specific
   absolute path). Resolve `${CLAUDE_PLUGIN_ROOT}` to its absolute path
   `<root>` now (`cd "${CLAUDE_PLUGIN_ROOT}" && pwd`; refuse a root that
   contains `*`, `"` or a control character) and merge these two entries
   into `permissions.allow` of that file, the same merge rules (add only
   what is missing, keep everything else): the unquoted and the quoted
   spelling, because a rule matches the command text and the finish step
   quotes the path:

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

   Never write a blanket `Bash(python3:*)`. If `.claude/settings.local.json`
   is not git-ignored (`git check-ignore -q .claude/settings.local.json`),
   first append `.claude/settings.local.json` to `.git/info/exclude`. The
   path moves when the plugin is updated: re-run `/sdlc-setup` afterwards
   to refresh the entries. Without them a headless run ends `BLOCKED` at
   the finish step.

   In the step-7 summary, say that commits, pushes, pull-request writes
   and `gh api` calls will prompt (a headless run is denied there), and
   point to "Unattended runs" in the plugin's `docs/permissions.md`. Add
   none of the entries that section lists.

7. **Diff summary** — finish by listing exactly what changed this run:
   `git status --short`, the profile diff from step 3, and the
   governance change from step 5 — reported as the script's own change
   log (the `managed block written` / `unchanged` lines it printed in
   apply mode; `inject-governance.sh` emits no diff there, only behind
   the `--diff` preview flag) plus the actual content delta from
   `git diff -- CLAUDE.md AGENTS.md`. On an unchanged re-run (every
   managed file reported `unchanged`), state that the run was a no-op.

## Loop & exit condition

Single-pass command with one bounded fix-retry loop around steps 3–4:
when validation fails because of a detection gap the user has since
fixed, regenerate **with `--refresh`** (so the corrected signals
overwrite the invalid profile — without it the retry is a no-op) and
re-validate. Exit condition (measurable):
`setup-preflight.sh` exits 0 AND `validate-profile.sh` exits 0 AND the
governance block exists in `CLAUDE.md`/`AGENTS.md` AND
`.claude/settings.json` contains the step-6 allowlist entries (or keeps
the broad `make`/`git`/`gh` entries it already had, reported in the summary) and
`.claude/settings.local.json` the two review-gate checker entries.

## Iteration guard

`MAX_ITERATIONS=5` for the generate→validate retry loop. Keep an
explicit counter and restate it on every attempt
(`setup iteration <n>/5`). Preflight and bootstrap failures are not
retried at all — they abort on first failure.

## Failure escalation

On guard breach or any abort above, emit the canonical report and stop:

```text
=== SDLC ESCALATION ===
stage: setup             iteration: <n>/5
exit_condition: preflight PASS + profile valid + governance + allowlist
status: NOT MET
blocking_finding: <one line — e.g. first preflight FAIL row or first VIOLATION line>
iteration_log: <one line per attempt>
recommended_action: <the named remediation from the failing script>
=== END ===
```
