# CI helpers

## bandit_scan.py

Runs bandit for the `Security` steps of the workflows:

```bash
python3 tools/ci/bandit_scan.py TARGET [TARGET ...]
```

Run it from the repository root; it needs `uvx`. Its constants hold the pins
for the scanner (`BANDIT`), its interpreter (`PYTHON`) and the dependency cutoff
(`EXCLUDE_NEWER`). The exit status of bandit does not prove a scan: on an
interpreter it does not support, it lists each file under "Files skipped",
reports no issues and exits 0. An exception inside one check does not even reach
the report: bandit logs it to stderr and exits 0. One limit: bandit does not
report a check module that fails to import; the pinned release has no such
failure.

It prints bandit's normal output and exits 1 when:

- bandit exits non-zero (findings, or a failed run);
- the JSON report lists an error (each file and reason is printed);
- the JSON run logs an `ERROR` or `CRITICAL` line, such as a check that raised
  (each line is printed);
- a target holds a `.bandit` file at any depth: bandit would read options from
  it, and `pyproject.toml` must stay the only configuration (which must not set
  `log_format`, or the lines above are not recognised);
- the report is missing or unreadable;
- a `.py` file under a target is not in the report, a target holds no `.py`
  file, or the report lists no scanned file.

The JSON run's stderr is printed when its report cannot be read, or when only
that run exits non-zero.

Exit 2 means a usage error or that `uvx` could not be started. Bandit's
`exclude_dirs` is not applied to the expected files.

## What is scanned

Every Python file that git tracks (`*.py`, or no extension and a python
shebang) is under a target that a workflow passes to `bandit_scan.py`, is a
copy that `tools/review-gate/sync.py` makes from a scanned file, or matches a
pattern in `EXCLUDED` (`tests/test_workflows.py`). `EXCLUDED` holds test code,
fixtures and stubs only, each with a reason.

| Workflow | Targets |
| --- | --- |
| `python-quality.yml` | `tools/plugin-quality/lint`, `tools/plugin-quality/judge`, `tools/plugin-evals/*.py`, `tools/ci/*.py`, `shared/review-gate/skills/review-gate/scripts`, `tools/review-gate/*.py`, `plugins/rust-backend-sdlc/tests/lib` |
| `security-audit-validation.yml` | `tools/security-audit-validation` |
| `devops-quality.yml` | `plugins/devops-sdlc/scripts`, `plugins/devops-sdlc/tests/ledger_reference` (the plugin's skills have the caller copy and import it) |

## Moving a pin or the cutoff

uv ignores packages uploaded after the cutoff, so tool dependencies resolve to
the same versions on each run. To move the date, change all of these to the same
value (a test compares them):

- `EXCLUDE_NEWER` in `bandit_scan.py`;
- `UV_EXCLUDE_NEWER` in `python-quality.yml`;
- `UV_EXCLUDE_NEWER` in `security-audit-validation.yml`;
- `UV_EXCLUDE_NEWER` in `devops-quality.yml`;
- `UV_EXCLUDE_NEWER` of the `review-gate` job in `ci.yml`.

A job that calls `uvx`, `uv run` or `uv tool` needs the variable. To pin a
release uploaded after the date, move the date past its upload time in the same
change. Workflows name an exact version for each `npx` and `pip install`
package.

## Tests

```bash
python3 -m unittest discover -s tools/ci/tests
```

CI requires 100% line and branch coverage (`python-quality.yml`, `Coverage`).
