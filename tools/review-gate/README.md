# review-gate tooling

Keeps the shared reviewer gate in `shared/review-gate/` identical in every
plugin.

## sync.py

```bash
python3 tools/review-gate/sync.py --write   # copy shared/ into every plugin
python3 tools/review-gate/sync.py --check   # exit 1 on drift, missing or stale files
```

- A plugin is any `plugins/<name>/` that has `.claude-plugin/plugin.json`.
- `skills/review-gate/**` is copied to the plugin's `skills/review-gate/**`; the
  six gate agents (`gate-<role>-reviewer.md`, exactly those names) go to
  `agents/`. The executable bit of `review_gate_check.py` is preserved. A plugin's
  other agents, including a plugin-owned `gate-<something>.md`, are untouched.
- Exit 2 (nothing written): the shared source lacks `skills/review-gate/SKILL.md`
  or any of the six agents, contains a symlink, or contains a file at the
  plugin-owned lens-map path.
- A destination that is a symlink, or lies below one, is never written through:
  `--check` reports `symlinked path` and `--write` prints `refused ...` and exits 1.
  The same applies to a stale symlink in the synced skill area: it is never
  removed, `--check` reports `symlinked path` and `--write` refuses (exit 1).
- A destination that exists but is not a regular file (for example a directory),
  or whose parent is not a directory, is refused the same way (`not a regular
  file`, `parent is not a directory`); `--write` never crashes on it.
- Writes go to a temp file in the destination directory and are moved with
  `os.replace`, under `plugins/` only.
- `--check` lists each problem as `REVIEW_GATE_SYNC: <plugin>/<path>: missing`,
  `drifted`, `not executable`, `stale`, `symlinked path`, `not a regular file`
  or `parent is not a directory`.
- `skills/review-gate/references/plugin-lenses.md` is plugin-owned and never
  touched. `--check` fails when it is missing; pass `--allow-missing-lenses`
  while plugins are still adding theirs.
- `shared/safety-rules/hooks/hooks.json` and `safety-core.md` are copied to
  `hooks/` of each plugin that has its own `hooks/safety-plugin.md`; that file is
  plugin-owned. `--check` and `--write` also report another file in that `hooks/`,
  a `hooks` key in the manifest, and a `safety-core.md` without the plugin's own
  part.
- `--root DIR` points the tool at another repository root (used by the tests).

## Tests

```bash
python3 -m unittest discover -s tools/review-gate/tests -v
```

Stdlib `unittest`; covers every rule of `review_gate_check.py` and every branch
of `sync.py`. CI and the review gate require 100% line and branch coverage:

```bash
uvx coverage@7.6.7 run --rcfile=/dev/null --branch \
  --source=shared/review-gate/skills/review-gate/scripts,tools/review-gate \
  -m unittest discover -s tools/review-gate/tests
uvx coverage@7.6.7 report --rcfile=/dev/null --fail-under=100 --omit='*/tests/*'
```

CI also lints, format-checks, bounds the complexity of and type-checks the
checker and every `*.py` file below `tools/review-gate/`, and scans them with
bandit in `python-quality.yml` (tests are outside the type check and the scan):

```bash
RG="shared/review-gate/skills/review-gate/scripts tools/review-gate"
uvx ruff@0.15.6 check $RG
uvx ruff@0.15.6 format --check $RG
uvx xenon@0.9.3 --max-absolute B --max-modules B --max-average A $RG
SRC="shared/review-gate/skills/review-gate/scripts $(find tools/review-gate -name '*.py' -not -path '*/tests/*')"
uvx ty@0.0.21 check --error-on-warning $SRC
python3 tools/ci/bandit_scan.py $SRC
```
