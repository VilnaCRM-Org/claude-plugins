# Shared review gate

The single source of truth for the reviewer gate that every plugin runs before
its finish or close-out step. The design and its ADR are in
`docs/superpowers/specs/2026-12-20-review-gate-design.md`.

## What is here

The tree mirrors an installed plugin, so relative links (for example the agents'
`../skills/review-gate/references/...`) resolve here exactly as they do in a
plugin.

| Path | Synced to |
| --- | --- |
| `skills/review-gate/SKILL.md`, `skills/review-gate/references/record-format.md` | `plugins/<plugin>/skills/review-gate/` |
| `skills/review-gate/scripts/review_gate_check.py` | `plugins/<plugin>/skills/review-gate/scripts/` (executable) |
| `agents/gate-<role>-reviewer.md` (exactly the six gate agents) | `plugins/<plugin>/agents/` |

Plugins install independently, so each plugin carries its own copy. The copies
are never edited by hand. Other files in a plugin's `agents/`, including any
plugin-owned `gate-*.md`, are not managed.

## Editing

1. Edit the file here under `shared/review-gate/`.
2. Run `python3 tools/review-gate/sync.py --write`.
3. Run `python3 tools/review-gate/sync.py --check` and the unit tests
   (`python3 -m unittest discover -s tools/review-gate/tests`). Both are free.
4. Run the evals: `python3 tools/plugin-evals/run_suite.py --changed` while
   editing, and once before the pull request is marked ready
   `python3 tools/plugin-evals/run_suite.py --plugin <name> --core` for each
   affected plugin (all four for a shared edit). Nothing is selected while no
   eval cases exist.
5. Make ONE commit of the shared change, every synced copy and the updated
   records. CI runs the same check and the tests and fails on any drift.

## The one plugin-owned file

`plugins/<plugin>/skills/review-gate/references/plugin-lenses.md` is written and
maintained by each plugin. It maps the six reviewer roles to that plugin's own
skills, agents, make targets and finish step, and carries a "Checker command"
heading with the exact command that runs the checker in that plugin. The sync
tool never writes, compares or removes it, refuses a shared file at that path,
and `--check` fails when it is missing.
