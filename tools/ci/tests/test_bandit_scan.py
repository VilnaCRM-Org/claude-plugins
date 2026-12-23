"""Tests for tools/ci/bandit_scan.py."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "bandit_scan.py"
SPEC = importlib.util.spec_from_file_location("ci_bandit_scan", SCRIPT)
bandit_scan = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bandit_scan)


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "src"
        (self.src / "sub").mkdir(parents=True)
        self.files = [self.src / "a.py", self.src / "sub" / "b.py"]
        for path in self.files:
            path.write_text("x = 1\n")
        (self.src / "note.md").write_text("not Python\n")

    def report(self, names=None, errors=()):
        names = [str(p) for p in self.files] if names is None else names
        return {"errors": list(errors), "metrics": dict.fromkeys([*names, "_totals"])}

    def runner(self, body, codes=(0, 0), log=""):
        """A fake ``subprocess.run`` that writes ``body`` where ``-o`` points."""
        calls = []

        def run(command, **kwargs):
            calls.append(command)
            if "-o" in command and body is not None:
                text = body if isinstance(body, str) else json.dumps(body)
                Path(command[command.index("-o") + 1]).write_text(text)
            stderr = log if kwargs.get("capture_output") else None
            code = codes[len(calls) - 1]
            return subprocess.CompletedProcess(command, code, stderr=stderr)

        run.calls = calls
        return run

    def scan(self, body, codes=(0, 0), targets=None, log=""):
        targets = [str(self.src)] if targets is None else targets
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            problems = bandit_scan.scan(targets, runner=self.runner(body, codes, log))
        self.shown = err.getvalue()
        return problems


class TestScan(Case):
    def test_complete_scan_has_no_problem(self):
        self.assertEqual(self.scan(self.report()), [])

    def test_both_runs_use_the_pinned_interpreter_and_version(self):
        run = self.runner(self.report())
        bandit_scan.scan([str(self.src)], runner=run)
        pinned = ["uvx", "--python", "3.12", "bandit[toml]@1.8.6"]
        self.assertEqual([c[:4] for c in run.calls], [pinned, pinned])
        self.assertNotIn("-f", run.calls[0])
        self.assertNotIn("-q", run.calls[1])
        self.assertIn("json", run.calls[1])

    def test_skipped_files_are_named_although_bandit_exits_zero(self):
        errors = [
            {"filename": str(p), "reason": "exception while scanning file"}
            for p in self.files
        ]
        problems = self.scan(self.report(errors=errors))
        self.assertEqual(
            problems,
            [f"not scanned: {p}: exception while scanning file" for p in self.files],
        )

    def test_file_absent_from_the_metrics(self):
        problems = self.scan(self.report(names=[str(self.files[0])]))
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r"^absent from the report: .*b\.py$")

    def test_no_file_scanned_at_all(self):
        problems = self.scan(self.report(names=[]))
        self.assertIn("the report lists no scanned file", problems)
        self.assertEqual(len(problems), 3)

    def test_missing_report(self):
        problems = self.scan(None)
        self.assertEqual(len(problems), 1)
        self.assertIn("missing or unreadable", problems[0])

    def test_unreadable_reports(self):
        for body in ("{", "[]", {"errors": []}, {"errors": [{}], "metrics": {}}):
            with self.subTest(body=body):
                problems = self.scan(body)
                self.assertEqual(len(problems), 1)
                self.assertIn("missing or unreadable", problems[0])

    def test_non_zero_exit_of_either_run(self):
        for codes in ((1, 0), (0, 1)):
            with self.subTest(codes=codes):
                self.assertEqual(
                    self.scan(self.report(), codes),
                    ["bandit exited 1 (findings or a failed run)"],
                )

    def test_check_that_crashed_although_bandit_exits_zero(self):
        errors = [
            "[tester]\tERROR\tBandit internal error running: tarfile_unsafe_members "
            "on file a.py at line 4: boom",
            "[manager]\tCRITICAL\tanother failure",
        ]
        log = "\n".join(["[main]\tINFO\tprofile", errors[0], "Traceback", errors[1]])
        self.assertEqual(
            self.scan(self.report(), log=log),
            [f"bandit logged: {line}" for line in errors],
        )
        self.assertEqual(self.shown, "")

    def test_other_log_lines_are_not_problems(self):
        log = "[main]\tINFO\tno ERROR here\n[tester]\tWARNING\tnosec encountered\n"
        self.assertEqual(self.scan(self.report(), log=log), [])

    def test_stderr_is_shown_when_the_reason_would_be_lost(self):
        for body, codes in ((None, (0, 0)), (None, (2, 2)), (self.report(), (0, 2))):
            with self.subTest(body=body is not None, codes=codes):
                self.scan(body, codes, log="why it failed\n")
                self.assertEqual(self.shown, "why it failed\n")

    def test_stderr_is_not_repeated_after_a_run_with_findings(self):
        self.scan(self.report(), (1, 1), log="already shown\n")
        self.assertEqual(self.shown, "")

    def test_ini_file_at_any_depth_under_a_target(self):
        deep = self.src / "sub" / ".hidden"
        deep.mkdir()
        inis = [self.src / ".bandit", deep / ".bandit"]
        for path in inis:
            path.write_text("[bandit]\nskips: B101\n")
        self.assertEqual(
            self.scan(self.report()),
            [
                f"remove {p}: bandit reads it, pyproject.toml is the only config"
                for p in inis
            ],
        )

    def test_the_log_format_that_is_parsed_is_not_overridden(self):
        config = SCRIPT.parents[2] / "pyproject.toml"
        self.assertNotIn("log_format", config.read_text(encoding="utf-8"))

    def test_target_without_python(self):
        empty = self.root / "empty"
        empty.mkdir()
        for target in (empty, self.root / "gone.py", self.src / "note.md"):
            with self.subTest(target=target.name):
                problems = self.scan(
                    self.report(), targets=[str(self.src), str(target)]
                )
                self.assertEqual(problems, [f"no Python file under target: {target}"])

    def test_file_target_and_dot_slash_names(self):
        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.root)
        problems = self.scan(self.report(names=["./src/a.py"]), targets=["src/a.py"])
        self.assertEqual(problems, [])


class TestMain(Case):
    def main(self, argv, **patch):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(bandit_scan, "scan", **patch):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = bandit_scan.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_success_counts_the_files(self):
        code, out, _ = self.main([str(self.src)], return_value=[])
        self.assertEqual(code, 0)
        self.assertIn("all 2 Python files scanned", out)

    def test_problems_fail(self):
        code, _, err = self.main([str(self.src)], return_value=["not scanned: a"])
        self.assertEqual(code, 1)
        self.assertIn("bandit_scan: not scanned: a", err)

    def test_uvx_unavailable(self):
        code, _, err = self.main(["src"], side_effect=FileNotFoundError("uvx"))
        self.assertEqual(code, 2)
        self.assertIn("could not run uvx", err)

    def test_usage(self):
        for argv in ([], ["--exit-zero", "src"]):
            with self.subTest(argv=argv):
                code, _, err = self.main(argv, return_value=[])
                self.assertEqual(code, 2)
                self.assertIn("usage:", err)

    def test_arguments_default_to_the_command_line(self):
        with mock.patch.object(bandit_scan.sys, "argv", ["bandit_scan.py"]):
            code, _, _ = self.main(None, return_value=[])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
