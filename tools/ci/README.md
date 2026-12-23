# CI helpers

## bandit_scan.py

Runs bandit for the `Security` steps of the workflows:

```bash
python3 tools/ci/bandit_scan.py TARGET [TARGET ...]
```

Run it from the repository root; it needs `uvx`. It holds the pins for the
scanner (`bandit[toml]@1.8.6`) and its interpreter (Python 3.12): on Python
3.14 this bandit release raises on every file, lists each under "Files skipped",
reports no issues and exits 0.

It prints bandit's normal output and exits 1 when:

- bandit exits non-zero (findings, or a failed run);
- the JSON report lists an error (each file and reason is printed);
- the report is missing or unreadable;
- a `.py` file under a target is not in the report, a target holds no `.py`
  file, or the report lists no scanned file.

Exit 2 means a usage error or that `uvx` could not be started. Bandit's
`exclude_dirs` is not applied to the expected files, so name targets that hold
no excluded file.

## Tests

```bash
python3 -m unittest discover -s tools/ci/tests
```

CI requires 100% line and branch coverage (`python-quality.yml`, `Coverage`).
