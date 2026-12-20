# Shared review gate

The single source of truth for the reviewer gate that every plugin runs before
its finish or close-out step. The design is in
`docs/superpowers/specs/2026-12-20-review-gate-design.md`.

## What is here

| Path | Synced to |
| --- | --- |
| `skill/SKILL.md`, `skill/references/record-format.md` | `plugins/<plugin>/skills/review-gate/` |
| `skill/scripts/review_gate_check.py` | `plugins/<plugin>/skills/review-gate/scripts/` (executable) |
| `agents/gate-*-reviewer.md` (six agents) | `plugins/<plugin>/agents/` |

Plugins install independently, so each plugin carries its own copy. The copies
are never edited by hand.

## Editing

1. Edit the file here under `shared/review-gate/`.
2. Run `python3 tools/review-gate/sync.py --write`.
3. Commit the shared change and every synced copy together. CI runs
   `python3 tools/review-gate/sync.py --check` and fails on any drift.

## The one plugin-owned file

`plugins/<plugin>/skills/review-gate/references/plugin-lenses.md` is written and
maintained by each plugin. It maps the six reviewer roles to that plugin's own
skills, agents, make targets and finish step. The sync tool never writes,
compares or removes it, and `--check` fails when it is missing.
