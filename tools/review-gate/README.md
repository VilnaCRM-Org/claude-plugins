# review-gate tooling

Keeps the shared reviewer gate in `shared/review-gate/` identical in every
plugin.

## sync.py

```bash
python3 tools/review-gate/sync.py --write   # copy shared/ into every plugin
python3 tools/review-gate/sync.py --check   # exit 1 on drift, missing or stale files
```

- A plugin is any `plugins/<name>/` that has `.claude-plugin/plugin.json`.
- `skill/**` is copied to `skills/review-gate/**`; `agents/*.md` to `agents/`.
  The executable bit of `review_gate_check.py` is preserved.
- `--check` lists each problem as `REVIEW_GATE_SYNC: <plugin>/<path>: missing`,
  `drifted`, `not executable` or `stale`.
- `skills/review-gate/references/plugin-lenses.md` is plugin-owned and never
  touched. `--check` fails when it is missing; pass `--allow-missing-lenses`
  while plugins are still adding theirs.
- `--root DIR` points the tool at another repository root (used by the tests).

## Tests

```bash
python3 -m unittest discover -s tools/review-gate/tests -v
```

Stdlib `unittest`; covers every rule of `review_gate_check.py` and every branch
of `sync.py`.
