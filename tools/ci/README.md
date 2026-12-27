# CI helpers

The stored Kubernetes schemas of the DevOps fixtures are in
[k8s-schemas](k8s-schemas/README.md).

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

## Workflow rules

`tests/test_workflows.py` parses every workflow with PyYAML and reads the
commands of each step's `run` text; comments and step names are not commands.

- A job that resolves packages with uv (`uvx`, `uv run`, `uv tool`, `uv pip`,
  `uv sync`) has `UV_EXCLUDE_NEWER` equal to `EXCLUDE_NEWER` in its workflow or
  job `env`. No workflow holds another value, or names the cutoff in a command.
- Every package that `npx`, `npm install`, `npm exec`, `pipx`, `pip install` or
  `uvx` names has an exact version, as has each `--with` of `uvx` and `uv run`. `pip install -r` needs
  `--require-hashes`. `ALLOWED` lists the one package named through a variable.
- A `bandit_scan.py` call must be able to fail its job: it is the whole command
  (no `||`, `&&`, `;`, `&` or pipe after it, not inside `if` or a loop), and its
  step and job have no `if` or `continue-on-error`. Variables in its targets
  come from the workflow, job or step `env`.

## What is scanned

Every Python file that git tracks (`*.py`, `*.pyw`, or any file whose first
line is a python shebang; links that leave the repository are skipped) is under a target that a workflow passes to `bandit_scan.py`, is a
copy that `tools/review-gate/sync.py` makes from a scanned file, or matches a
pattern in `EXCLUDED` (`tests/test_workflows.py`). `EXCLUDED` holds test code,
fixtures and stubs only, each with a reason. A pattern is under `/tests/` or
`/evals/`, matches a file and matches nothing that a scan covers. In a `tests`
directory the only wildcard name is `test_*.py`; each support file is listed by
name. A harness that a workflow runs is a target, not an exclusion. An eval suite
may ship planted Python as case data: add the directory that holds it to
`EXCLUDED`, for example `plugins/<name>/evals/<case>/*.py` (`*` does not cross
`/`), with the reason. No such pattern exists now.

The guard expects only `*.py` under a target, so a file that is Python by its
shebang or `.pyw` suffix alone never counts as scanned: rename it or exclude it.

A test compares this table with the targets of the workflows.

| Workflow | Targets |
| --- | --- |
| `python-quality.yml` | `tools/plugin-quality/lint`, `tools/plugin-quality/judge`, `tools/plugin-evals/*.py`, `tools/ci/*.py`, `shared/review-gate/skills/review-gate/scripts`, `tools/review-gate/*.py`, `plugins/rust-backend-sdlc/tests/lib` |
| `security-audit-validation.yml` | `tools/security-audit-validation` |
| `devops-quality.yml` | `plugins/devops-sdlc/scripts`, `plugins/devops-sdlc/tests/ledger_reference` (the plugin's skills have the caller copy and import it), `plugins/devops-sdlc/tests/fixtures_runner.py` (the fixtures workflow runs it) |

## Moving a pin or the cutoff

uv ignores packages uploaded after the cutoff, so tool dependencies resolve to
the same versions on each run. To move the date, change all of these to the same
value (a test compares them):

- `EXCLUDE_NEWER` in `bandit_scan.py`;
- `UV_EXCLUDE_NEWER` in `python-quality.yml`;
- `UV_EXCLUDE_NEWER` in `security-audit-validation.yml`;
- `UV_EXCLUDE_NEWER` in `devops-quality.yml`;
- `UV_EXCLUDE_NEWER` of the `review-gate` job in `ci.yml`.

To pin a release uploaded after the date, move the date past its upload time in
the same change.

## Tests

```bash
uv run --with pyyaml==6.0.3 --no-project python -m unittest discover \
  -s tools/ci/tests
```

CI requires 100% line and branch coverage (`python-quality.yml`, the coverage
steps of the `Python checks` job).
