"""Tests of the static gate runner (Story 3.1): order, closed reasons, scopes."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import runpy
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import gh_comments  # noqa: E402
import hosting_scope  # noqa: E402
import miniyaml  # noqa: E402
import qa_gates  # noqa: E402
import result_record  # noqa: E402

FIXTURES = PLUGIN / "tests" / "fixtures"
VALID = FIXTURES / "profiles" / "valid.yml"
SCRIPT = PLUGIN / "scripts" / "qa_gates.py"
SHA = "0123456789abcdef0123456789abcdef01234567"
MAKE_ORDER = [
    "helm_lint",
    "helm_template",
    "kubeconform",
    "kube_linter",
    "policy_test",
    "trivy_config",
    "trivy_image",
    "trivy_fs",
    "promtool",
    "conftest",
]
HOSTING = ["infra/hosting/main.py"]
CHART = ["charts/app/values.yaml"]


def completed() -> qa_gates.ExecResult:
    record = {"status": "COMPLETED", "exit_code": 0, "stdout": "", "stderr": ""}
    return qa_gates.ExecResult(0, json.dumps(record), "")


LAST_LINES = {
    "stack_test": {"command": "stack-test", "status": "ok", "services": []},
    "shadow_e2e": {"command": "shadow-e2e", "status": "ok", "services": []},
    "rollout_dryrun": {
        "command": "rollout-dryrun",
        "status": "ok",
        "cases": {"good": "Successful", "bad": "Failed", "nodata": "Inconclusive"},
    },
}


def with_output(stdout: str, code: int = 0) -> qa_gates.ExecResult:
    """A completed make target that printed ``stdout``."""
    record = {"status": "COMPLETED", "exit_code": code, "stdout": stdout, "stderr": ""}
    return qa_gates.ExecResult(code, json.dumps(record), "")


def last_line(key: str) -> qa_gates.ExecResult:
    return with_output("progress...\n" + json.dumps(LAST_LINES[key]) + "\n")


def failed(stderr: str = "boom", exit_code: int = 2) -> qa_gates.ExecResult:
    record = {
        "status": "FAILED",
        "exit_code": exit_code,
        "stdout": "",
        "stderr": stderr,
    }
    return qa_gates.ExecResult(1, json.dumps(record), "")


def with_status(status: str, code: int = 1) -> qa_gates.ExecResult:
    return qa_gates.ExecResult(code, json.dumps({"status": status}), "")


class FakeMake:
    """Fake of ``devops_k8s.py exec``: records the keys, answers per key."""

    def __init__(
        self, answers: dict[str, qa_gates.ExecResult | Exception] | None = None
    ) -> None:
        self.answers = answers or {}
        self.calls: list[str] = []
        self.timeouts: list[int] = []

    def factory(self, root: Path, profile: Path, timeout: int):
        self.timeout = timeout
        self.timeouts.append(timeout)

        def run(key: str) -> qa_gates.ExecResult:
            self.calls.append(key)
            return self.answers.get(key, completed())

        return run


class FakePlugin:
    """Fake of the in-process plugin lints; codes are keyed by name and command."""

    def __init__(self, codes: dict[tuple[str, str], int] | None = None) -> None:
        self.codes = codes or {}
        self.calls: list[tuple[str, list[str]]] = []

    def __call__(self, name: str, argv: list[str]) -> qa_gates.ExecResult:
        self.calls.append((name, argv))
        code = self.codes.get((name, argv[0]), 0)
        return qa_gates.ExecResult(code, "VIOLATION: x" if code else "OK", "")

    def commands(self) -> list[str]:
        return [f"{name} {argv[0]}" for name, argv in self.calls]


class FakeFetch:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple] = []

    def __call__(self, repo: str, sha: str, key: str, out: Path) -> list[str]:
        self.calls.append((repo, sha, key, out))
        if self.error:
            raise self.error
        out.mkdir(parents=True)
        (out / "preview.json").write_text("{}", encoding="utf-8")
        return ["preview.json"]


class FakeGh:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, args: list[str], stdin: str | None = None) -> str:
        self.calls.append((args, stdin))
        return "{}"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.make = FakeMake()
        self.plugin = FakePlugin()
        self.fetch = FakeFetch()
        self.gh = FakeGh()
        self.profile(VALID.read_text(encoding="utf-8"))
        (self.root / "Makefile").write_text("all:\n\ttrue\n", encoding="utf-8")
        self.render()

    def profile(self, text: str) -> None:
        target = self.root / ".claude" / "devops-sdlc.yml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def edit_profile(self, old: str, new: str) -> None:
        path = self.root / ".claude" / "devops-sdlc.yml"
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.profile(text.replace(old, new))

    def render(self, *names: str) -> None:
        for name in names or qa_gates.ENVIRONMENTS:
            directory = self.root / qa_gates.RENDER_DIR / name
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "all.yaml").write_text("{}\n", encoding="utf-8")

    def flags(self, directory: Path | None = None) -> None:
        base = directory or self.root
        target = base / "deploy" / "flags"
        target.mkdir(parents=True, exist_ok=True)
        for name in ("test", "prod"):
            shutil.copy(FIXTURES / "flags" / f"{name}.yaml", target / f"{name}.yaml")

    def adapters(self) -> qa_gates.Adapters:
        return qa_gates.Adapters(self.make.factory, self.plugin, self.fetch, self.gh)

    def paths_file(self, paths: list[str]) -> str:
        target = self.root / "changed.txt"
        target.write_text("\n".join(paths) + "\n", encoding="utf-8")
        return str(target)

    def run_static(
        self, *extra: str, paths: list[str] | None = None, adapters=None
    ) -> tuple[int, dict, str]:
        argv = ["static", "--repo", str(self.root)]
        argv += ["--paths", self.paths_file(CHART if paths is None else paths)]
        argv += list(extra)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = qa_gates.main(argv, adapters or self.adapters())
        text = out.getvalue()
        report = json.loads(text) if text.strip() else {}
        return code, report, err.getvalue()

    def outcomes(self, report: dict) -> dict[str, tuple[str, str]]:
        return {r["name"]: (r["outcome"], r["reason"]) for r in report["rows"]}


class OrderTests(Case):
    def test_gates_run_in_order_and_all_pass(self) -> None:
        code, report, _ = self.run_static()
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(self.make.calls, MAKE_ORDER)
        names = [row["name"] for row in report["rows"]]
        self.assertEqual(
            names,
            list(qa_gates.STATIC_ROWS),
        )
        self.assertEqual(
            list(qa_gates.STATIC_ROWS),
            [*qa_gates.STATIC_GATES[:7], "G7-pulumi", "G7-host", "G8", "cost"],
        )
        outcomes = self.outcomes(report)
        for gate in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8"):
            self.assertEqual(outcomes[gate], ("passed", ""))
        self.assertEqual(outcomes["G7-pulumi"], ("not run", "no hosting layer"))
        self.assertEqual(outcomes["G7-host"], ("not run", "no hosting layer"))
        self.assertEqual(outcomes["cost"], ("not run", "not applicable"))
        self.assertEqual(report["findings"], [])
        ledger = self.root / qa_gates.LEDGER_DIR / "static-service.json"
        self.assertEqual(json.loads(ledger.read_text("utf-8")), report)
        self.assertEqual(self.make.timeout, qa_gates.DEFAULT_TIMEOUT)

    def test_each_step_is_capped_by_what_is_left_of_the_budget(self) -> None:
        ticks = iter([0.0, 0.0, 100.5, 899.2, 900.0] + [5000.0] * 20)
        with unittest.mock.patch.object(
            qa_gates.time, "monotonic", side_effect=lambda: next(ticks)
        ):
            code, report, _ = self.run_static("--budget", "900")
        self.assertEqual(self.make.timeouts, [900, 800, 1])
        self.assertEqual(self.make.calls, MAKE_ORDER[:3])
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G1"], ("passed", ""))
        self.assertEqual(outcomes["G2"], ("passed", ""))
        self.assertEqual(outcomes["G3"], ("not run", "timeout"))
        self.assertEqual(outcomes["G6"], ("not run", "timeout"))
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(code, 1)
        detail = {f["step"]: f["detail"] for f in report["findings"]}
        self.assertIn("static budget is spent", detail["make.kube_linter"])

    def test_in_process_steps_are_not_started_after_the_budget_is_spent(self) -> None:
        clock = iter([0.0] + [5000.0] * 200)
        with unittest.mock.patch.object(
            qa_gates.time, "monotonic", side_effect=lambda: next(clock)
        ):
            code, report, _ = self.run_static("--sha", SHA, paths=HOSTING)
        self.assertEqual(self.make.calls, [])
        self.assertEqual(self.plugin.calls, [])
        self.assertEqual(self.fetch.calls, [])
        self.assertEqual(code, 1)
        outcomes = self.outcomes(report)
        for gate in ("G7", "G7-pulumi", "G8"):
            self.assertEqual(outcomes[gate], ("not run", "timeout"), gate)
        steps = {f["step"] for f in report["findings"]}
        self.assertIn("preview fetch", steps)
        self.assertIn("lint-makefile", steps)

    def test_budget_outside_the_allowed_range_exits_2(self) -> None:
        for value in ("0", "3601"):
            with self.subTest(value=value):
                code, _, err = self.run_static("--budget", value)
                self.assertEqual(code, 2)
                self.assertIn("--budget must be between 1 and 3600", err)
        self.assertEqual(self.make.calls, [])

    def test_g1_runs_lint_before_template_and_g5_has_three_scanners(self) -> None:
        self.run_static()
        self.assertEqual(self.make.calls[:2], ["helm_lint", "helm_template"])
        self.assertEqual(
            self.make.calls[5:8], ["trivy_config", "trivy_image", "trivy_fs"]
        )


class OutcomeTests(Case):
    def test_failed_missing_timeout_and_null_are_never_passed(self) -> None:
        self.make.answers = {
            "helm_lint": failed(),
            "kubeconform": failed("make: *** [x] Error 127", 2),
            "kube_linter": with_status("TIMEOUT"),
            "policy_test": with_status("CAPABILITY_ABSENT", 0),
            "trivy_config": with_status("NOT_STARTED", 2),
        }
        code, report, _ = self.run_static()
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G1"], ("failed", ""))
        self.assertEqual(outcomes["G2"], ("not run", "tool missing"))
        self.assertEqual(outcomes["G3"], ("not run", "timeout"))
        self.assertEqual(outcomes["G4"], ("not run", "capability absent"))
        self.assertEqual(outcomes["G5"], ("not run", "tool missing"))
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "FAILED")
        for row in report["rows"]:
            if row["name"] in ("G1", "G2", "G3", "G4", "G5"):
                self.assertNotEqual(row["outcome"], "passed")

    def test_failing_g3_still_runs_g4_to_g8_and_reports_all_findings(self) -> None:
        self.make.answers = {
            "kube_linter": failed("lint finding"),
            "promtool": failed(),
        }
        code, report, _ = self.run_static()
        self.assertEqual(code, 1)
        self.assertEqual(self.make.calls, MAKE_ORDER)
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G3"][0], "failed")
        self.assertEqual(outcomes["G4"][0], "passed")
        self.assertEqual(outcomes["G6"][0], "failed")
        self.assertEqual(outcomes["G8"][0], "passed")
        gates = [finding["gate"] for finding in report["findings"]]
        self.assertEqual(gates, ["G3", "G6"])
        self.assertIn("lint finding", report["findings"][0]["detail"])

    def test_only_not_run_ends_escalated(self) -> None:
        self.make.answers = {"promtool": with_status("CAPABILITY_ABSENT", 0)}
        code, report, _ = self.run_static()
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "ESCALATED")

    def test_failure_wins_over_not_run_inside_one_gate(self) -> None:
        self.make.answers = {
            "helm_lint": with_status("TIMEOUT"),
            "helm_template": failed(),
        }
        _, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["G1"], ("failed", ""))

    def test_row_with_a_reason_outside_the_closed_set_raises(self) -> None:
        with self.assertRaises(qa_gates.LedgerError):
            qa_gates.make_row("G1", "not run", "flaky")
        with self.assertRaises(qa_gates.LedgerError):
            qa_gates.make_row("G1", "not run", "")
        with self.assertRaises(qa_gates.LedgerError):
            qa_gates.make_row("G1", "passed", "timeout")
        with self.assertRaises(qa_gates.LedgerError):
            qa_gates.make_row("G1", "skipped")
        for reason in qa_gates.REASONS:
            row = qa_gates.make_row("G1", "not run", reason)
            self.assertEqual(row["reason"], reason)
        self.assertEqual(
            qa_gates.make_row("G1", "passed"),
            {"name": "G1", "outcome": "passed", "reason": ""},
        )

    def test_runner_writes_nothing_when_a_row_is_refused(self) -> None:
        with (
            unittest.mock.patch.object(qa_gates, "REASONS", ("capability absent",)),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.make.answers = {"helm_lint": with_status("TIMEOUT")}
            with self.assertRaises(qa_gates.LedgerError):
                qa_gates.main(
                    ["static", "--repo", str(self.root), "--sha", SHA], self.adapters()
                )
        self.assertFalse((self.root / qa_gates.LEDGER_DIR).exists())


class ClassifyTests(unittest.TestCase):
    def test_exec_results(self) -> None:
        cases = [
            (qa_gates.ExecResult(2, "", "refused"), ("not run", "unsupported input")),
            (qa_gates.ExecResult(0, "[1]", ""), ("not run", "unsupported input")),
            (qa_gates.ExecResult(0, "not json", ""), ("not run", "unsupported input")),
            (with_status("CAPABILITY_ABSENT", 0), ("not run", "capability absent")),
            (with_status("NOT_STARTED", 2), ("not run", "tool missing")),
            (with_status("TIMEOUT"), ("not run", "timeout")),
            (failed(exit_code=127), ("not run", "tool missing")),
            (failed("sh: helm: command not found"), ("not run", "tool missing")),
            (
                failed("/bin/sh: 1: helm: not found\nmake: *** [x] Error 127\n"),
                ("not run", "tool missing"),
            ),
            (
                failed("FAIL: expected 'sh: x: command not found' in output"),
                ("failed", ""),
            ),
            (failed("make: *** [t] Error 1\nerror 127 items"), ("failed", "")),
            (failed(), ("failed", "")),
            (completed(), ("passed", "")),
            (with_status("COMPLETED", 1), ("not run", "unsupported input")),
            (with_status("SOMETHING", 0), ("not run", "unsupported input")),
        ]
        for result, expected in cases:
            outcome, reason, _ = qa_gates.classify_exec(result)
            self.assertEqual((outcome, reason), expected, result)

    def test_long_detail_is_cut_at_a_word_boundary(self) -> None:
        words = " ".join(f"word{i:03d}" for i in range(200))
        detail = qa_gates.classify_exec(failed(words))[2]
        self.assertLessEqual(len(detail), qa_gates.DETAIL_LIMIT)
        self.assertTrue(detail.startswith("word"))
        self.assertTrue(words.endswith(detail))

    def test_detail_cut_exactly_at_a_space_is_kept_whole(self) -> None:
        text = "a " + "b" * qa_gates.DETAIL_LIMIT
        detail = qa_gates.classify_exec(failed(text))[2]
        self.assertEqual(detail, "b" * qa_gates.DETAIL_LIMIT)
        text = "x" + "b" * (qa_gates.DETAIL_LIMIT - 1) + " " + "c" * 5
        detail = qa_gates.classify_exec(failed(text))[2]
        self.assertEqual(detail, "c" * 5)

    def test_failed_detail_is_redacted_and_short(self) -> None:
        detail = qa_gates.classify_exec(failed("x" * 1000))[2]
        self.assertEqual(len(detail), qa_gates.DETAIL_LIMIT)

    def test_plugin_results(self) -> None:
        self.assertEqual(
            qa_gates.classify_plugin(qa_gates.ExecResult(0, "OK", "")),
            ("passed", "", ""),
        )
        self.assertEqual(
            qa_gates.classify_plugin(qa_gates.ExecResult(1, "VIOLATION: a", ""))[:2],
            ("failed", ""),
        )
        self.assertEqual(
            qa_gates.classify_plugin(qa_gates.ExecResult(2, "", "bad"))[:2],
            ("not run", "unsupported input"),
        )

    def test_combine(self) -> None:
        self.assertEqual(qa_gates.combine([]), ("passed", ""))
        self.assertEqual(qa_gates.combine([("passed", "")]), ("passed", ""))
        parts = [("not run", "timeout"), ("not run", "tool missing")]
        self.assertEqual(qa_gates.combine(parts), ("not run", "timeout"))
        self.assertEqual(
            qa_gates.combine([("not run", "timeout"), ("failed", "")]), ("failed", "")
        )


class HostingTests(Case):
    def test_hosting_change_runs_pulumi_validate_fetch_and_check(self) -> None:
        code, report, _ = self.run_static("--sha", SHA, paths=HOSTING)
        self.assertEqual(code, 0)
        self.assertEqual(self.make.calls[-2:], ["pulumi_validate", "conftest"])
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G7"], ("passed", ""))
        self.assertEqual(outcomes["G7-pulumi"], ("passed", ""))
        repo, sha, key, out = self.fetch.calls[0]
        self.assertEqual((repo, sha, key), ("acme/platform", SHA, "pulumi-preview"))
        self.assertEqual(out, self.root / qa_gates.PREVIEW_DIR)
        self.assertIn("hosting_scope check", self.plugin.commands())

    def test_conftest_runs_after_the_preview_is_fetched(self) -> None:
        seen: list[bool] = []
        preview = self.root / qa_gates.PREVIEW_DIR / "preview.json"

        def factory(root: Path, profile: Path, timeout: int):
            def run(key: str) -> qa_gates.ExecResult:
                if key == "conftest":
                    seen.append(preview.is_file())
                return completed()

            return run

        adapters = qa_gates.Adapters(factory, self.plugin, self.fetch, self.gh)
        self.run_static("--sha", SHA, paths=HOSTING, adapters=adapters)
        self.assertEqual(seen, [True])
        steps = [argv[0] for name, argv in self.plugin.calls if name == "hosting_scope"]
        self.assertEqual(steps, ["check"])

    def test_conftest_still_runs_when_the_preview_is_missing(self) -> None:
        self.fetch.error = hosting_scope.ArtifactMissingError("missing")
        self.run_static("--sha", SHA, paths=HOSTING)
        self.assertIn("conftest", self.make.calls)

    def test_repo_slug_overrides_the_profile_repository(self) -> None:
        self.run_static("--sha", SHA, "--repo-slug", "o/r", paths=HOSTING)
        self.assertEqual(self.fetch.calls[0][0], "o/r")

    def test_stale_preview_directory_is_replaced(self) -> None:
        stale = self.root / qa_gates.PREVIEW_DIR
        stale.mkdir(parents=True)
        (stale / "old.json").write_text("{}", encoding="utf-8")
        code, _, _ = self.run_static("--sha", SHA, paths=HOSTING)
        self.assertEqual(code, 0)
        self.assertFalse((stale / "old.json").exists())

    def test_missing_artifact_makes_g7_not_run_and_escalates(self) -> None:
        self.fetch.error = hosting_scope.ArtifactMissingError("missing")
        code, report, _ = self.run_static("--sha", SHA, paths=HOSTING)
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G7"], ("not run", "preview artifact missing"))
        self.assertEqual(outcomes["G7-pulumi"], ("not run", "preview artifact missing"))
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "ESCALATED")
        self.assertNotIn("hosting_scope check", self.plugin.commands())

    def test_unusable_artifact_is_not_run_unsupported_input(self) -> None:
        self.fetch.error = ValueError("sha must be a full commit id")
        _, report, _ = self.run_static("--sha", SHA, paths=HOSTING)
        self.assertEqual(self.outcomes(report)["G7"], ("not run", "unsupported input"))
        self.assertIn("cannot fetch", report["findings"][0]["detail"])

    def test_null_pulumi_validate_is_capability_absent(self) -> None:
        self.make.answers = {"pulumi_validate": with_status("CAPABILITY_ABSENT", 0)}
        code, report, _ = self.run_static("--sha", SHA, paths=HOSTING)
        self.assertEqual(self.outcomes(report)["G7"], ("not run", "capability absent"))
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(code, 1)

    def test_failed_hosting_check_fails_g7(self) -> None:
        self.plugin.codes = {("hosting_scope", "check"): 1}
        code, report, _ = self.run_static("--sha", SHA, paths=HOSTING)
        self.assertEqual(self.outcomes(report)["G7"], ("failed", ""))
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "FAILED")

    def test_conftest_alone_decides_g7_outside_the_hosting_layer(self) -> None:
        self.make.answers = {"conftest": failed()}
        _, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["G7"], ("failed", ""))
        self.assertNotIn("pulumi_validate", self.make.calls)
        self.assertEqual(self.fetch.calls, [])
        self.assertEqual(report["findings"][0]["step"], "make.conftest")

    def test_without_a_change_list_the_hosting_layer_is_assumed_touched(self) -> None:
        argv = ["static", "--repo", str(self.root), "--sha", SHA]
        with contextlib.redirect_stdout(io.StringIO()):
            qa_gates.main(argv, self.adapters())
        self.assertIn("pulumi_validate", self.make.calls)

    def test_without_globs_and_without_a_change_list_there_is_no_layer(self) -> None:
        self.edit_profile('hosting_globs: ["infra/hosting/**"]', "hosting_globs: []")
        argv = ["static", "--repo", str(self.root)]
        with contextlib.redirect_stdout(io.StringIO()):
            qa_gates.main(argv, self.adapters())
        self.assertNotIn("pulumi_validate", self.make.calls)

    def test_hosting_change_without_a_commit_id_is_a_usage_error(self) -> None:
        code, _, err = self.run_static(paths=HOSTING)
        self.assertEqual(code, 2)
        self.assertIn("needs --sha", err)
        self.assertEqual(self.fetch.calls, [])

    def test_head_commit_id_stands_in_for_sha(self) -> None:
        code, _, _ = self.run_static("--head", SHA, paths=HOSTING)
        self.assertEqual(code, 0)
        self.assertEqual(self.fetch.calls[0][1], SHA)

    def test_head_that_is_not_a_commit_id_does_not_stand_in(self) -> None:
        code, _, err = self.run_static("--head", "feat", paths=HOSTING)
        self.assertEqual(code, 2)
        self.assertIn("needs --sha", err)

    def test_deploy_scope_and_other_changes_need_no_commit_id(self) -> None:
        code, _, _ = self.run_static(paths=CHART)
        self.assertEqual(code, 0)

    def test_preview_directory_symlinked_outside_is_refused(self) -> None:
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, True)
        (outside / "keep.txt").write_text("x", encoding="utf-8")
        link = self.root / qa_gates.PREVIEW_DIR
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(outside, target_is_directory=True)
        code, _, err = self.run_static("--sha", SHA, paths=HOSTING)
        self.assertEqual(code, 2)
        self.assertIn("outside the repository", err)
        self.assertTrue((outside / "keep.txt").is_file())
        self.assertEqual(self.fetch.calls, [])

    def test_git_range_supplies_the_change_list(self) -> None:
        argv = ["static", "--repo", str(self.root), "--base", "main", "--head", "feat"]
        with (
            unittest.mock.patch.object(
                result_record, "git_diff_names", return_value=CHART
            ) as diff,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = qa_gates.main(argv, self.adapters())
        diff.assert_called_once_with("main", "feat", cwd=self.root)
        self.assertEqual(code, 0)


class RenderGateTests(Case):
    def test_g8_lints_each_render_set_and_compares_them(self) -> None:
        self.run_static()
        lint = [argv for name, argv in self.plugin.calls if argv[0] == "lint-manifests"]
        envs = [argv[argv.index("--env") + 1] for argv in lint[:3]]
        self.assertEqual(envs, ["local", "test", "prod"])
        compare = lint[3]
        self.assertEqual(compare[1], "--compare")
        self.assertEqual(
            [Path(p).name for p in compare[2:5]], ["local", "test", "prod"]
        )
        self.assertIn("--profile", compare)
        self.assertEqual(self.plugin.commands()[4], "contract_check lint-makefile")

    def test_missing_render_set_after_a_failed_g1_is_upstream_gate_failed(self) -> None:
        shutil.rmtree(self.root / qa_gates.RENDER_DIR / "prod")
        self.make.answers = {"helm_template": failed()}
        _, report, _ = self.run_static()
        self.assertEqual(
            self.outcomes(report)["G8"], ("not run", "upstream gate failed")
        )

    def test_missing_render_set_after_a_passed_g1_is_unsupported_input(self) -> None:
        shutil.rmtree(self.root / qa_gates.RENDER_DIR / "local")
        _, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["G8"], ("not run", "unsupported input"))

    def test_failing_manifest_lint_fails_g8(self) -> None:
        self.plugin.codes = {("contract_check", "lint-manifests"): 1}
        code, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["G8"], ("failed", ""))
        self.assertEqual(code, 1)

    def test_missing_makefile_is_not_run(self) -> None:
        (self.root / "Makefile").unlink()
        _, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["G8"], ("not run", "unsupported input"))
        self.assertEqual(report["findings"][0]["detail"], "no Makefile")

    def test_mapped_contract_lint_target_runs_through_make(self) -> None:
        self.edit_profile("contract_lint: null", "contract_lint: contract-lint")
        self.make.answers = {"contract_lint": failed()}
        _, report, _ = self.run_static()
        self.assertEqual(self.make.calls[-1], "contract_lint")
        self.assertEqual(self.outcomes(report)["G8"], ("failed", ""))


class GitRangeTests(Case):
    def git(self, *args: str) -> None:
        env = {
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
            "PATH": os.environ["PATH"],
            "HOME": str(self.root),
        }
        subprocess.run(
            ["git", "-C", str(self.root), *args],
            check=True,
            env=env,
            capture_output=True,
        )

    def test_the_range_is_read_from_the_repo_not_the_working_directory(self) -> None:
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        hosting = self.root / "infra" / "hosting"
        hosting.mkdir(parents=True)
        (hosting / "main.py").write_text("x = 1\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")
        elsewhere = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, elsewhere, True)
        argv = ["static", "--repo", str(self.root), "--sha", SHA]
        argv += ["--base", "HEAD~1", "--head", "HEAD"]
        previous = Path.cwd()
        os.chdir(elsewhere)
        self.addCleanup(os.chdir, previous)
        with contextlib.redirect_stdout(io.StringIO()):
            qa_gates.main(argv, self.adapters())
        self.assertIn("pulumi_validate", self.make.calls)
        self.assertEqual(len(self.fetch.calls), 1)


class FlagTests(Case):
    def test_flag_files_are_checked_with_their_peer(self) -> None:
        self.run_static()
        checks = [argv for name, argv in self.plugin.calls if name == "flag_files"]
        self.assertEqual(len(checks), 2)
        first = checks[0]
        self.assertEqual(first[0], "check")
        self.assertEqual(first[first.index("--env") + 1], "test")
        self.assertTrue(first[first.index("--peer") + 1].endswith("prod.yaml"))

    def test_a_single_flag_file_has_no_peer(self) -> None:
        self.edit_profile("flags: true}", "flags: false}")
        self.edit_profile(
            "files: {test: deploy/flags/test.yaml, prod: deploy/flags/prod.yaml}",
            "files: {test: deploy/flags/test.yaml}",
        )
        self.run_static()
        checks = [argv for name, argv in self.plugin.calls if name == "flag_files"]
        self.assertEqual(len(checks), 1)
        self.assertNotIn("--peer", checks[0])

    def test_profile_without_flags_has_no_flag_step_and_no_note(self) -> None:
        self.edit_profile("flags: true}", "flags: false}")
        self.edit_profile(
            "flags:\n  files: {test: deploy/flags/test.yaml, "
            "prod: deploy/flags/prod.yaml}\n",
            "",
        )
        _, report, _ = self.run_static()
        self.assertNotIn("flag_files", [name for name, _ in self.plugin.calls])
        self.assertEqual(report["degrade_notes"], [])

    def test_no_base_flags_is_noted(self) -> None:
        _, report, _ = self.run_static()
        self.assertEqual(
            report["degrade_notes"],
            ["flag ladder not run: no --base-flags directory given"],
        )

    def test_changed_flag_file_without_base_flags_is_not_run(self) -> None:
        code, report, _ = self.run_static(paths=["deploy/flags/test.yaml"])
        self.assertEqual(self.outcomes(report)["G8"], ("not run", "unsupported input"))
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(code, 1)
        self.assertEqual(report["findings"][0]["step"], "flag ladder")

    def test_unrelated_change_without_base_flags_only_notes(self) -> None:
        code, report, _ = self.run_static(paths=["./deploy/flags/other.yaml"])
        self.assertEqual(self.outcomes(report)["G8"], ("passed", ""))
        self.assertEqual(code, 0)

    def test_dot_slash_path_matches_the_flag_file(self) -> None:
        _, report, _ = self.run_static(paths=["./deploy/flags/prod.yaml"])
        self.assertEqual(self.outcomes(report)["G8"], ("not run", "unsupported input"))

    def test_without_a_change_list_missing_base_flags_fail_closed(self) -> None:
        argv = ["static", "--repo", str(self.root), "--sha", SHA]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = qa_gates.main(argv, self.adapters())
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.getvalue())["status"], "ESCALATED")

    def test_ladder_runs_for_each_changed_flag(self) -> None:
        self.flags()
        base = self.root / "base"
        self.flags(base)
        changed = self.root / "deploy" / "flags" / "test.yaml"
        changed.write_text(
            (FIXTURES / "flags" / "ladder" / "pct-5.yaml").read_text("utf-8"), "utf-8"
        )
        (base / "deploy" / "flags" / "test.yaml").write_text(
            (FIXTURES / "flags" / "ladder" / "pct-1.yaml").read_text("utf-8"), "utf-8"
        )
        rules = FIXTURES / "flags" / "ladder" / "rules.yml"
        body = self.root / "body.md"
        body.write_text("body\n", encoding="utf-8")
        _, report, _ = self.run_static(
            "--base-flags", str(base), "--rules", str(rules), "--pr-body", str(body)
        )
        ladders = [argv for name, argv in self.plugin.calls if argv[0] == "ladder"]
        self.assertEqual(len(ladders), 1)
        argv = ladders[0]
        self.assertEqual(argv[argv.index("--flag") + 1], "billing.new-invoice-view")
        self.assertEqual(argv[argv.index("--rules") + 1], str(rules))
        self.assertEqual(argv[argv.index("--pr-body") + 1], str(body))
        self.assertEqual(argv[argv.index("--env") + 1], "test")
        self.assertEqual(report["degrade_notes"], [])

    def test_ladder_defaults_to_the_profile_and_the_written_body(self) -> None:
        self.flags()
        base = self.root / "base"
        self.flags(base)
        (base / "deploy" / "flags" / "prod.yaml").write_text(
            "other.flag:\n  variations: {}\n", encoding="utf-8"
        )
        self.run_static("--base-flags", str(base))
        ladders = [argv for name, argv in self.plugin.calls if argv[0] == "ladder"]
        self.assertTrue(ladders)
        argv = ladders[0]
        self.assertEqual(
            argv[argv.index("--rules") + 1],
            str(self.root / ".claude" / "devops-sdlc.yml"),
        )
        self.assertEqual(
            argv[argv.index("--pr-body") + 1], str(self.root / qa_gates.DEFAULT_BODY)
        )

    def test_unreadable_base_flags_are_not_run(self) -> None:
        self.flags()
        base = self.root / "base"
        self.flags(base)
        (base / "deploy" / "flags" / "test.yaml").write_text(
            "\t- [x\n", encoding="utf-8"
        )
        _, report, _ = self.run_static("--base-flags", str(base))
        outcome = self.outcomes(report)["G8"]
        self.assertEqual(outcome, ("not run", "unsupported input"))
        self.assertIn("cannot read the flag files", report["findings"][0]["detail"])

    def test_new_flag_file_missing_at_the_base_is_laddered_in_full(self) -> None:
        self.flags()
        base = self.root / "base"
        self.flags(base)
        (base / "deploy" / "flags" / "test.yaml").unlink()
        code, report, _ = self.run_static("--base-flags", str(base))
        ladders = [argv for _, argv in self.plugin.calls if argv[0] == "ladder"]
        test_flags = [
            argv[argv.index("--flag") + 1]
            for argv in ladders
            if argv[argv.index("--env") + 1] == "test"
        ]
        self.assertTrue(test_flags)
        self.assertEqual(self.outcomes(report)["G8"], ("passed", ""))
        self.assertEqual(code, 0)

    def test_non_mapping_flag_file_has_no_changed_flags(self) -> None:
        self.flags()
        base = self.root / "base"
        self.flags(base)
        (base / "deploy" / "flags" / "test.yaml").write_text("- a\n", encoding="utf-8")
        self.run_static("--base-flags", str(base))
        ladders = [argv for name, argv in self.plugin.calls if argv[0] == "ladder"]
        keys = {argv[argv.index("--env") + 1] for argv in ladders}
        self.assertIn("test", keys)

    def test_failed_ladder_fails_g8(self) -> None:
        self.flags()
        base = self.root / "base"
        self.flags(base)
        (base / "deploy" / "flags" / "test.yaml").write_text(
            "other.flag:\n  variations: {}\n", encoding="utf-8"
        )
        self.plugin.codes = {("flag_files", "ladder"): 1}
        code, report, _ = self.run_static("--base-flags", str(base))
        self.assertEqual(self.outcomes(report)["G8"], ("failed", ""))
        self.assertEqual(code, 1)


class DeployScopeTests(Case):
    def deploy(self, *extra: str, author: str = "agent-bot", **keywords):
        diff = self.root / "pr.diff"
        diff.write_text("", encoding="utf-8")
        body = self.root / "body.md"
        body.write_text("body\n", encoding="utf-8")
        return self.run_static(
            "--scope",
            "deploy",
            "--author",
            author,
            "--diff",
            str(diff),
            "--body",
            str(body),
            *extra,
            **keywords,
        )

    def test_only_g1_g2_g3_g4_g8_run_and_runtime_gates_are_not_run(self) -> None:
        code, report, _ = self.deploy()
        self.assertEqual(code, 0)
        self.assertEqual(
            [r["name"] for r in report["rows"]], ["G1", "G2", "G3", "G4", "G8"]
        )
        self.assertEqual(
            self.make.calls,
            ["helm_lint", "helm_template", "kubeconform", "kube_linter", "policy_test"],
        )
        self.assertEqual(report["not_run_gates"], ["R1", "R2", "R3", "R4"])
        ledger = self.root / qa_gates.LEDGER_DIR / "static-deploy.json"
        self.assertTrue(ledger.is_file())
        self.assertEqual(self.gh.calls, [])

    def test_opener_is_agent_for_the_agent_and_app_for_the_org_app(self) -> None:
        self.deploy(author="agent-bot")
        self.deploy(author="Acme-Release-App[bot]")
        self.deploy(author="app/acme-release-app")
        openers = [
            argv[argv.index("--opener") + 1]
            for _, argv in self.plugin.calls
            if argv[0] == "lint-deploy-diff"
        ]
        self.assertEqual(openers, ["agent", "app", "app"])

    def test_a_plain_user_named_like_the_app_is_an_agent(self) -> None:
        self.deploy(author="acme-release-app")
        self.deploy(author="app/other-app")
        self.deploy(author="acme-release-app[bot]-x")
        openers = [
            argv[argv.index("--opener") + 1]
            for _, argv in self.plugin.calls
            if argv[0] == "lint-deploy-diff"
        ]
        self.assertEqual(openers, ["agent", "agent", "agent"])

    def test_ledger_directory_symlinked_outside_is_refused(self) -> None:
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, True)
        link = self.root / qa_gates.LEDGER_DIR
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(outside, target_is_directory=True)
        code, _, err = self.run_static()
        self.assertEqual(code, 2)
        self.assertIn("outside the repository", err)
        self.assertEqual(list(outside.iterdir()), [])

    def test_without_an_org_app_every_author_is_an_agent(self) -> None:
        self.edit_profile("platform_repo: acme/bootstrap-infrastructure\n", "")
        self.edit_profile("org_app: acme-release-app\n", "")
        self.deploy(author="acme-release-app")
        argv = next(a for _, a in self.plugin.calls if a[0] == "lint-deploy-diff")
        self.assertEqual(argv[argv.index("--opener") + 1], "agent")
        self.assertEqual(argv[argv.index("--head") + 1], str(self.root))

    def test_checkout_directory_is_passed_as_head(self) -> None:
        self.deploy("--checkout", "/tmp/head")
        argv = next(a for _, a in self.plugin.calls if a[0] == "lint-deploy-diff")
        self.assertEqual(argv[argv.index("--head") + 1], "/tmp/head")

    def test_deploy_diff_violation_fails_g8(self) -> None:
        self.plugin.codes = {("contract_check", "lint-deploy-diff"): 1}
        code, report, _ = self.deploy()
        self.assertEqual(self.outcomes(report)["G8"], ("failed", ""))
        self.assertEqual(code, 1)

    def test_status_is_posted_on_the_head(self) -> None:
        code, report, _ = self.deploy("--post-status", "--allow-network", "--sha", SHA)
        self.assertEqual(code, 0)
        args, stdin = self.gh.calls[0]
        self.assertEqual(
            args,
            [
                "api",
                "-X",
                "POST",
                f"repos/acme/platform/statuses/{SHA}",
                "--input",
                "-",
            ],
        )
        payload = json.loads(stdin or "")
        self.assertEqual(payload["state"], "success")
        self.assertEqual(payload["context"], "devops-sdlc/static-gates")

    def test_failing_gates_post_a_failure_status(self) -> None:
        self.make.answers = {"kubeconform": failed()}
        code, _, _ = self.deploy(
            "--post-status",
            "--allow-network",
            "--sha",
            SHA,
            "--repo-slug",
            "o/r",
        )
        self.assertEqual(code, 1)
        args, stdin = self.gh.calls[0]
        self.assertIn("repos/o/r/statuses/", args[3])
        self.assertEqual(json.loads(stdin or "")["state"], "failure")

    def test_posting_needs_the_network_flag(self) -> None:
        code, report, err = self.deploy("--post-status", "--sha", SHA)
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err)
        self.assertEqual(report, {})
        self.assertEqual(self.make.calls, [])
        self.assertFalse((self.root / qa_gates.LEDGER_DIR).exists())
        self.assertEqual(self.gh.calls, [])

    def test_bad_repository_or_sha_is_refused(self) -> None:
        code, _, err = self.deploy(
            "--post-status", "--allow-network", "--sha", SHA, "--repo-slug", "x/../y"
        )
        self.assertEqual(code, 2)
        self.assertIn("owner/name", err)
        code, _, err = self.deploy("--post-status", "--allow-network", "--sha", "abc")
        self.assertEqual(code, 2)
        self.assertIn("full commit id", err)
        self.assertEqual(self.gh.calls, [])

    def test_usage_problems_exit_2(self) -> None:
        code, _, err = self.run_static("--scope", "deploy")
        self.assertEqual(code, 2)
        self.assertIn("--author", err)
        code, _, err = self.run_static("--post-status", "--sha", SHA)
        self.assertEqual(code, 2)
        self.assertIn("--post-status needs", err)

    def test_timeout_outside_the_allowed_range_exits_2(self) -> None:
        for value in ("0", "3601", "-5"):
            with self.subTest(value=value):
                code, _, err = self.run_static("--timeout", value)
                self.assertEqual(code, 2)
                self.assertIn("--timeout must be between 1 and 3600", err)
        self.assertEqual(self.make.calls, [])
        code, _, _ = self.run_static("--timeout", "3600")
        self.assertEqual(code, 0)


class EntryTests(Case):
    def test_exec_factory_calls_devops_k8s_exec_with_the_make_key(self) -> None:
        profile = self.root / ".claude" / "devops-sdlc.yml"

        def fake(argv: list[str]) -> int:
            print("{}")
            print("warn", file=sys.stderr)
            return 0

        with unittest.mock.patch.object(
            qa_gates.devops_k8s, "main", side_effect=fake
        ) as main:
            result = qa_gates.exec_factory(self.root, profile, 30)("helm_lint")
        argv = main.call_args.args[0]
        self.assertEqual(argv[0], "exec")
        self.assertEqual(argv[argv.index("--make-key") + 1], "helm_lint")
        self.assertEqual(argv[argv.index("--timeout") + 1], "30")
        self.assertEqual(result, qa_gates.ExecResult(0, "{}\n", "warn\n"))

    def test_run_plugin_maps_argparse_exits_to_code_2(self) -> None:
        result = qa_gates.run_plugin("flag_files", ["nope"])
        self.assertEqual(result.code, 2)
        with (
            unittest.mock.patch.dict(qa_gates._plugins(), {}, clear=False),
            unittest.mock.patch.object(
                qa_gates, "_plugins", return_value={"x": lambda argv: sys.exit("text")}
            ),
        ):
            self.assertEqual(qa_gates.run_plugin("x", []).code, 2)

    def test_fetch_preview_delegates_to_the_hosting_scope_adapter(self) -> None:
        with unittest.mock.patch.object(
            hosting_scope, "fetch", return_value=["a"]
        ) as fetch:
            names = qa_gates.fetch_preview("o/r", SHA, "k", Path("out"))
        fetch.assert_called_once_with("o/r", SHA, "k", Path("out"))
        self.assertEqual(names, ["a"])

    def test_default_adapters_are_the_real_ones(self) -> None:
        adapters = qa_gates.default_adapters()
        self.assertIs(adapters.exec_factory, qa_gates.exec_factory)
        self.assertIs(adapters.plugin, qa_gates.run_plugin)
        self.assertIs(adapters.fetch, qa_gates.fetch_preview)
        self.assertIs(adapters.gh_runner, gh_comments.default_runner)

    def test_main_uses_the_default_adapters(self) -> None:
        with (
            unittest.mock.patch.object(
                qa_gates, "default_adapters", return_value=self.adapters()
            ) as default,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = qa_gates.main(
                ["static", "--repo", str(self.root), "--paths", self.paths_file(CHART)]
            )
        default.assert_called_once_with()
        self.assertEqual(code, 0)

    def test_bad_profile_exits_2_with_violations(self) -> None:
        self.profile("schema_version: 2\n")
        code, _, err = self.run_static()
        self.assertEqual(code, 2)
        self.assertIn("VIOLATION", err)

    def test_missing_repository_exits_2(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = qa_gates.main(
                ["static", "--repo", str(self.root / "nowhere")], self.adapters()
            )
        self.assertEqual(code, 2)
        self.assertIn("does not exist", err.getvalue())

    def test_unreadable_change_list_exits_2(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = qa_gates.main(
                ["static", "--repo", str(self.root), "--paths", str(self.root / "no")],
                self.adapters(),
            )
        self.assertEqual(code, 2)
        self.assertIn("error:", err.getvalue())
        self.assertIn(str(self.root / "no"), err.getvalue())

    def test_oserror_without_a_filename_prints_its_reason(self) -> None:
        self.assertEqual(qa_gates._describe(OSError(28, "disk full")), "disk full")

    def test_bad_git_ref_exits_2(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = qa_gates.main(
                ["static", "--repo", str(self.root), "--base=-x", "--head", "y"],
                self.adapters(),
            )
        self.assertEqual(code, 2)

    def test_ledger_write_failure_leaves_no_temporary_file(self) -> None:
        with unittest.mock.patch.object(
            qa_gates.os, "replace", side_effect=OSError(28, "disk full")
        ):
            code, _, err = self.run_static()
        self.assertEqual(code, 2)
        self.assertIn("disk full", err)
        ledger = self.root / qa_gates.LEDGER_DIR
        self.assertEqual(list(ledger.iterdir()), [])

    def test_explicit_profile_path_is_used(self) -> None:
        elsewhere = self.root / "other.yml"
        shutil.copy(VALID, elsewhere)
        code, _, _ = self.run_static("--profile", str(elsewhere))
        self.assertEqual(code, 0)

    def test_script_runs_as_main(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            with unittest.mock.patch.object(sys, "argv", [str(SCRIPT), "--help"]):
                runpy.run_path(str(SCRIPT), run_name="__main__")


class RealExecTests(Case):
    """The gates run through the real ``devops_k8s.py exec`` and a real Makefile."""

    def test_success_failure_missing_tool_timeout_and_null_key(self) -> None:
        (self.root / "Makefile").write_text(
            "helm-lint:\n\t@true\n"
            "helm-template:\n\t@echo broken chart >&2; exit 1\n"
            "kubeconform:\n\t@definitely-missing-tool-xyz\n"
            "kube-linter:\n\t@sleep 30\n"
            "policy-test:\n\t@true\n"
            "trivy-config:\n\t@true\n"
            "trivy-image:\n\t@true\n"
            "promtool:\n\t@true\n"
            "conftest:\n\t@true\n",
            encoding="utf-8",
        )
        self.edit_profile("trivy_fs: trivy-fs", "trivy_fs: null")
        adapters = qa_gates.Adapters(
            qa_gates.exec_factory, self.plugin, self.fetch, self.gh
        )
        code, report, _ = self.run_static("--timeout", "1", adapters=adapters)
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G1"], ("failed", ""))
        self.assertEqual(outcomes["G2"], ("not run", "tool missing"))
        self.assertEqual(outcomes["G3"], ("not run", "timeout"))
        self.assertEqual(outcomes["G4"], ("passed", ""))
        self.assertEqual(outcomes["G5"], ("not run", "capability absent"))
        self.assertEqual(outcomes["G6"], ("passed", ""))
        self.assertEqual(outcomes["G7"], ("passed", ""))
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(code, 1)
        detail = {f["step"]: f["detail"] for f in report["findings"]}
        self.assertIn("broken chart", detail["make.helm_template"])


class RealCliContractTests(Case):
    """Every command line the runner builds is accepted by the real plugin CLI."""

    def test_no_plugin_call_is_a_usage_error(self) -> None:
        self.flags()
        base = self.root / "base"
        self.flags(base)
        (base / "deploy" / "flags" / "test.yaml").write_text(
            (FIXTURES / "flags" / "ladder" / "pct-1.yaml").read_text("utf-8"), "utf-8"
        )
        results: list[tuple[str, list[str], int]] = []

        def plugin(name: str, argv: list[str]) -> qa_gates.ExecResult:
            result = qa_gates.run_plugin(name, argv)
            results.append((name, argv, result.code))
            return result

        adapters = qa_gates.Adapters(self.make.factory, plugin, self.fetch, self.gh)
        self.deploy_files()
        code, report, _ = self.run_static(
            "--scope",
            "deploy",
            "--author",
            "a",
            "--diff",
            str(self.root / "pr.diff"),
            "--body",
            str(self.root / "body.md"),
            "--base-flags",
            str(base),
            adapters=adapters,
        )
        self.assertTrue(results)
        for name, argv, exit_code in results:
            self.assertIn(exit_code, (0, 1), (name, argv))
        self.assertIn(code, (0, 1))

        hosting_run: list[tuple[str, list[str], int]] = []
        results.clear()
        self.run_static("--sha", SHA, paths=HOSTING, adapters=adapters)
        hosting_run.extend(results)
        self.assertIn("hosting_scope", [name for name, _, _ in hosting_run])

    def test_flag_file_missing_at_the_base_is_laddered_by_the_real_cli(self) -> None:
        self.flags()
        base = self.root / "base"
        self.flags(base)
        (base / "deploy" / "flags" / "test.yaml").unlink()
        shutil.copy(
            FIXTURES / "flags" / "ladder" / "pct-5.yaml",
            self.root / "deploy" / "flags" / "test.yaml",
        )
        results: list[tuple[list[str], int]] = []

        def plugin(name: str, argv: list[str]) -> qa_gates.ExecResult:
            result = qa_gates.run_plugin(name, argv)
            if argv[0] == "ladder":
                results.append((argv, result.code))
            return result

        adapters = qa_gates.Adapters(self.make.factory, plugin, self.fetch, self.gh)
        _, report, _ = self.run_static("--base-flags", str(base), adapters=adapters)
        test_runs = [r for r in results if r[0][r[0].index("--env") + 1] == "test"]
        self.assertTrue(test_runs)
        for argv, code in test_runs:
            self.assertIn(code, (0, 1), argv)
            self.assertEqual(
                argv[argv.index("--base") + 1],
                str(self.root / qa_gates.EMPTY_FLAGS),
            )
        ladder = [f for f in report["findings"] if f["step"].startswith("flag ladder")]
        for finding in ladder:
            self.assertEqual(finding["outcome"], "failed", finding)
        self.assertFalse((base / "deploy" / "flags" / "test.yaml").exists())

    def deploy_files(self) -> None:
        (self.root / "pr.diff").write_text("", encoding="utf-8")
        (self.root / "body.md").write_text("body\n", encoding="utf-8")


CHART_FIXTURES = FIXTURES / "charts"
EXPECTED = json.loads((CHART_FIXTURES / "expected.json").read_text("utf-8"))
RECORDED = {
    "failed": lambda: failed("recorded failure"),
    "missing": lambda: failed("make: *** [x] Error 127", 2),
    "timeout": lambda: with_status("TIMEOUT"),
    "absent": lambda: with_status("CAPABILITY_ABSENT", 0),
}


class FixtureChartTests(Case):
    """Good and bad rendered charts with the gate outcomes of ``expected.json``."""

    def setUp(self) -> None:
        super().setUp()
        shutil.rmtree(self.root / qa_gates.RENDER_DIR)
        self.flags()
        shutil.copy(FIXTURES / "makefiles" / "good.mk", self.root / "Makefile")
        self.lints: list[tuple[list[str], int]] = []

    def adapters(self) -> qa_gates.Adapters:
        def plugin(name: str, argv: list[str]) -> qa_gates.ExecResult:
            result = qa_gates.run_plugin(name, argv)
            if argv[0] == "lint-manifests":
                self.lints.append((argv, result.code))
            return result

        return qa_gates.Adapters(self.make.factory, plugin, self.fetch, self.gh)

    def load(self, name: str, tools: dict[str, str] | None = None) -> None:
        """Copy the good render sets, overlay the fixture, record the tool outputs."""
        render = self.root / qa_gates.RENDER_DIR
        shutil.copytree(CHART_FIXTURES / "render" / "good", render)
        if name != "good":
            shutil.copytree(
                CHART_FIXTURES / "render" / name, render, dirs_exist_ok=True
            )
        recorded = EXPECTED[name]["tools"] if tools is None else tools
        self.make.answers = {key: RECORDED[how]() for key, how in recorded.items()}

    def states(self, report: dict) -> dict[str, str]:
        return {
            name: outcome if not reason else f"{outcome} ({reason})"
            for name, (outcome, reason) in self.outcomes(report).items()
            # the chart fixtures predate the host and cost rows (see HostRowTests)
            if name not in (qa_gates.HOST_ROW, qa_gates.COST_ROW)
        }

    def test_expected_json_names_every_fixture_and_closed_outcomes(self) -> None:
        on_disk = {"good"} | {
            f"bad/{path.name}" for path in (CHART_FIXTURES / "render" / "bad").iterdir()
        }
        self.assertEqual(set(EXPECTED), on_disk)
        for name, entry in EXPECTED.items():
            with self.subTest(fixture=name):
                self.assertEqual(
                    entry["fails"],
                    [g for g, v in entry["gates"].items() if v == "failed"],
                )
                for state in entry["gates"].values():
                    self.assertRegex(
                        state, r"^(passed|failed|not run \(no hosting layer\))$"
                    )
                for how in entry["tools"].values():
                    self.assertIn(how, RECORDED)

    def test_good_chart_passes_every_gate_in_every_environment(self) -> None:
        self.load("good")
        code, report, _ = self.run_static()
        self.assertEqual(self.states(report), EXPECTED["good"]["gates"])
        self.assertEqual((code, report["status"], report["findings"]), (0, "PASS", []))
        envs = {a[a.index("--env") + 1] for a, _ in self.lints if "--env" in a}
        self.assertEqual(envs, {"local", "test", "prod"})
        self.assertTrue(any("--compare" in a for a, _ in self.lints))
        self.assertTrue(all(c == 0 for _, c in self.lints))

    def test_each_bad_chart_fails_exactly_the_expected_gates(self) -> None:
        for name, entry in EXPECTED.items():
            if name == "good":
                continue
            with self.subTest(fixture=name):
                self.setUp()
                self.load(name)
                code, report, _ = self.run_static()
                self.assertEqual(self.states(report), entry["gates"])
                self.assertEqual((code, report["status"]), (1, "FAILED"))
                failed_gates = [
                    r["name"] for r in report["rows"] if r["outcome"] == "failed"
                ]
                self.assertEqual(failed_gates, entry["fails"])
                if entry["rule"]:
                    detail = " ".join(f["detail"] for f in report["findings"])
                    self.assertIn(f"VIOLATION: {entry['rule']}", detail)

    def test_plain_secret_fixture_carries_both_data_keys_and_both_are_found(
        self,
    ) -> None:
        self.load("bad/plain-secret")
        _, report, _ = self.run_static()
        detail = " ".join(f["detail"] for f in report["findings"])
        self.assertIn("billing-dev", detail)
        self.assertIn("billing-encoded", detail)
        text = (
            CHART_FIXTURES / "render" / "bad" / "plain-secret" / "test" / "secret.yaml"
        ).read_text("utf-8")
        self.assertIn("stringData:", text)
        self.assertRegex(text, r"(?m)^data:$")

    def test_unsigned_image_fixture_digest_is_pinned_and_not_a_known_good_digest(
        self,
    ) -> None:
        digest = r"@sha256:[0-9a-f]{64}"
        bad = (
            CHART_FIXTURES
            / "render"
            / "bad"
            / "unsigned-image"
            / "test"
            / "rollout.yaml"
        ).read_text("utf-8")
        found = re.findall(r"image: \S+" + digest, bad)
        self.assertEqual(len(found), 1)
        known = "".join(
            path.read_text("utf-8")
            for path in (CHART_FIXTURES / "render" / "good").rglob("*.yaml")
        )
        self.assertNotIn(found[0].split("@")[1], known)

    def test_a_gate_that_cannot_run_on_a_bad_chart_is_not_run_never_passed(
        self,
    ) -> None:
        cases = {
            "missing": "tool missing",
            "timeout": "timeout",
            "absent": "capability absent",
        }
        for how, reason in cases.items():
            with self.subTest(how=how):
                self.setUp()
                self.load("bad/one-replica", {"kube_linter": how})
                code, report, _ = self.run_static()
                outcomes = self.outcomes(report)
                self.assertEqual(outcomes["G3"], ("not run", reason))
                self.assertEqual(outcomes["G8"], ("failed", ""))
                self.assertEqual((code, report["status"]), (1, "FAILED"))
                for row in report["rows"]:
                    if row["outcome"] == "not run":
                        self.assertIn(row["reason"], qa_gates.REASONS)

    def test_local_dev_image_and_secret_pass_g8_but_not_in_the_test_set(self) -> None:
        local = (CHART_FIXTURES / "render" / "good" / "local").rglob("*.yaml")
        text = "".join(path.read_text("utf-8") for path in local)
        self.assertIn("k3d-registry.localhost:5000/billing:dev", text)
        self.assertIn('vilna.io/dev-secret: "true"', text)
        self.load("good")
        _, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["G8"], ("passed", ""))
        self.setUp()
        self.load("bad/local-image-in-test")
        _, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["G8"], ("failed", ""))
        steps = {
            f["step"]: f["detail"] for f in report["findings"] if f["gate"] == "G8"
        }
        self.assertEqual(list(steps), ["lint-manifests test"])
        self.assertIn("VIOLATION: image registry", steps["lint-manifests test"])
        self.assertIn(
            "k3d-registry.localhost:5000/billing:dev", steps["lint-manifests test"]
        )


POLICIES = FIXTURES / "policies"
PROMTOOL = FIXTURES / "promtool"
PREVIEWS = FIXTURES / "pulumi-previews"


TOOL_FOR_KIND = {
    "ClusterImagePolicy": "policy-tester",
    "ValidatingAdmissionPolicy": "kubeconform",
}
CASE_TOOL_FOR_KIND = {
    "ClusterImagePolicy": "policy-tester",
    "ValidatingAdmissionPolicy": "kubectl-dry-run-server",
}


def load_documents(path: Path) -> list[dict]:
    return [d for d in miniyaml.loads_all(path.read_text("utf-8")) if d]


def scope_check(path: Path, *flags: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = hosting_scope.main(["check", str(path), *flags])
    return code, out.getvalue()


class PolicyFixtureTests(Case):
    """Policy, rule and preview fixtures for the real tools (Story 3.3)."""

    def test_each_policy_has_a_pass_and_a_fail_case_and_no_kyverno_kind(self) -> None:
        listed = json.loads((POLICIES / "cases.json").read_text("utf-8"))["policies"]
        kinds = set()
        for name, entry in listed.items():
            with self.subTest(policy=name):
                policy = load_documents(POLICIES / name)
                self.assertIn(entry["kind"], [d["kind"] for d in policy])
                kinds.add(entry["kind"])
                expects = {c["expect"] for c in entry["cases"]}
                self.assertEqual(expects, {"fail", "pass"})
                self.assertEqual(entry["tool"], TOOL_FOR_KIND[entry["kind"]])
                for case in entry["cases"]:
                    self.assertEqual(case["tool"], CASE_TOOL_FOR_KIND[entry["kind"]])
                    self.assertNotEqual(case["tool"], "kubeconform")
                for case in entry["cases"]:
                    if entry["kind"] == "ClusterImagePolicy":
                        self.assertRegex(
                            case["image"], r"^ghcr\.io/[^@]+@sha256:[0-9a-f]{64}$"
                        )
                        self.assertNotIn("file", case)
                    else:
                        self.assertTrue((POLICIES / case["file"]).is_file())
                        self.assertEqual(case["runs_in"], "k3d-smoke")
        self.assertEqual(
            listed["image/clusterimagepolicy.yaml"]["tool"], "policy-tester"
        )
        self.assertEqual(listed["admission/pod-rules.yaml"]["tool"], "kubeconform")
        image = load_documents(POLICIES / "image/clusterimagepolicy.yaml")[0]
        self.assertEqual(image["spec"]["mode"], "enforce")
        self.assertEqual(kinds, {"ClusterImagePolicy", "ValidatingAdmissionPolicy"})
        for path in POLICIES.rglob("*.yaml"):
            with self.subTest(file=path.name):
                for doc in load_documents(path):
                    self.assertNotIn("kyverno", str(doc.get("apiVersion", "")))
                    self.assertNotIn("kyverno", doc["kind"].lower())
        on_disk = {p.relative_to(POLICIES).as_posix() for p in POLICIES.rglob("*.yaml")}
        named = set(listed) | {
            c["file"] for e in listed.values() for c in e["cases"] if "file" in c
        }
        self.assertEqual(on_disk, named)

    def test_policy_cases_are_known_inputs_for_the_real_tools(self) -> None:
        listed = json.loads((POLICIES / "cases.json").read_text("utf-8"))["policies"]
        images = listed["image/clusterimagepolicy.yaml"]["cases"]
        self.assertEqual(len({c["image"] for c in images}), 2)
        text = (POLICIES / "image/clusterimagepolicy.yaml").read_text("utf-8")
        self.assertNotIn("publish", text)
        self.assertIn("issuer:", text)
        pod = listed["admission/pod-rules.yaml"]["cases"]
        self.assertIn("admission/fail-registry-pod.yaml", [c["file"] for c in pod])
        self.assertIn("admission/secret-rules.yaml", listed)
        self.assertIn("admission/topic-rules.yaml", listed)

    def test_admission_rules_follow_the_secret_model_and_are_namespace_scoped(
        self,
    ) -> None:
        for name in ("pod", "secret", "topic"):
            docs = load_documents(POLICIES / f"admission/{name}-rules.yaml")
            binding = [
                d for d in docs if d["kind"] == "ValidatingAdmissionPolicyBinding"
            ][0]
            selector = binding["spec"]["matchResources"]["namespaceSelector"]
            self.assertEqual(selector["matchLabels"], {"vilna.io/policy-test": "true"})
        secret = (POLICIES / "admission/secret-rules.yaml").read_text("utf-8")
        for text in ("SealedSecret", "vilna.io/dev-secret"):
            self.assertIn(text, secret)
        self.assertNotIn("external-secrets", secret.lower())
        passed = (POLICIES / "admission/pass-secret.yaml").read_text("utf-8")
        self.assertIn("SealedSecret", passed)
        self.assertNotIn("external-secrets", passed.lower())

    def test_recording_rule_fixtures_cover_the_three_standard_rules(self) -> None:
        expected = json.loads((PROMTOOL / "expected.json").read_text("utf-8"))
        good = expected["good"]
        rules = miniyaml.loads((PROMTOOL / good["rules"]).read_text("utf-8"))
        records = [r["record"] for g in rules["groups"] for r in g["rules"]]
        self.assertEqual(records, good["records"])
        self.assertEqual(
            records,
            [
                "service:http_error_ratio:rate5m",
                "service:http_server_request_duration_seconds:p95_5m",
                "service:container_restarts:increase15m",
            ],
        )
        tests = miniyaml.loads((PROMTOOL / good["tests"]).read_text("utf-8"))
        self.assertEqual(tests["rule_files"], ["recording.rules.yml"])
        tested = [e["expr"] for t in tests["tests"] for e in t["promql_expr_test"]]
        self.assertEqual(tested, records)
        for test in tests["tests"]:
            for check in test["promql_expr_test"]:
                self.assertTrue(check["exp_samples"])
        self.assertEqual(good["expect"], "pass")

    def test_bad_rule_file_has_a_promtool_test_that_fails_on_the_label(self) -> None:
        bad = json.loads((PROMTOOL / "expected.json").read_text("utf-8"))["bad"]
        self.assertTrue((PROMTOOL / bad["tests"]).is_file())
        tests = miniyaml.loads((PROMTOOL / bad["tests"]).read_text("utf-8"))
        self.assertEqual(tests["rule_files"], ["per-user.rules.yml"])
        case = tests["tests"][0]
        series = "\n".join(s["series"] for s in case["input_series"])
        for label in bad["forbidden_labels"]:
            self.assertIn(f'{label}="', series)
        check = case["promql_expr_test"][0]
        self.assertEqual(check["expr"], "service:http_error_ratio:rate5m")
        for sample in check["exp_samples"]:
            for label in bad["forbidden_labels"]:
                self.assertNotIn(label, sample["labels"])

    def test_bad_rule_file_has_a_per_user_label_and_is_expected_to_fail(self) -> None:
        bad = json.loads((PROMTOOL / "expected.json").read_text("utf-8"))["bad"]
        self.assertEqual(bad["expect"], "fail")
        text = (PROMTOOL / bad["rules"]).read_text("utf-8")
        for label in bad["forbidden_labels"]:
            self.assertRegex(text, rf"by \([^)]*\b{label}\b")
        good_text = (PROMTOOL / "good" / "recording.rules.yml").read_text("utf-8")
        for label in bad["forbidden_labels"]:
            self.assertNotIn(label, good_text)

    def test_conftest_fixture_target_references_the_generated_rego(self) -> None:
        conf = POLICIES / "conftest"
        sets = json.loads((conf / "sets.json").read_text("utf-8"))
        make = (conf / sets["makefile"]).read_text("utf-8")
        self.assertRegex(make, r"(?m)^conftest:.*## ")
        self.assertIn("hosting-scope.rego", make)
        self.assertIn(f"--namespace {sets['namespace']}", make)
        rego = PLUGIN / sets["rego"]
        self.assertTrue(rego.is_file())
        self.assertIn(f"package {sets['namespace']}", rego.read_text("utf-8"))
        self.assertEqual(sets["target"], "conftest")
        self.assertRegex(make, r"(?m)^conftest-disallowed:.*## ")
        self.assertIn("disallowed/*.json", make)
        self.assertRegex(make, r"(?m)^conftest-drifted:.*## ")
        self.assertEqual(sets["expected_fail_target"], "conftest-disallowed")
        recipe = {
            m.group(1): m.group(2)
            for m in re.finditer(r"(?m)^(POLICY|PREVIEWS) := (\S+)$", make)
        }
        self.assertEqual((conf / recipe["POLICY"]).resolve(), rego.parent)
        self.assertEqual((conf / recipe["PREVIEWS"]).resolve(), PREVIEWS)
        lines = {
            m.group(1): m.group(0)
            for m in re.finditer(r"(?m)^(conftest[a-z-]*):.*\n\t.*$", make)
        }
        self.assertNotIn("drifted", lines["conftest-disallowed"])
        self.assertIn("drifted/*.json", lines["conftest-drifted"])

    def test_preview_sets_are_tagged_and_behave_as_tagged(self) -> None:
        sets = json.loads((POLICIES / "conftest" / "sets.json").read_text("utf-8"))
        tags = {entry["tag"] for entry in sets["sets"].values()}
        self.assertEqual(tags, {"allowed", "disallowed", "converged", "drifted"})
        for name, entry in sets["sets"].items():
            files = sorted((FIXTURES / entry["dir"]).glob("*.json"))
            self.assertTrue(files, name)
            flags = ["--expect-no-changes"] if entry.get("expect_no_changes") else []
            for path in files:
                with self.subTest(set=name, file=path.name):
                    code, _ = scope_check(path, *flags)
                    self.assertEqual(code, 0 if entry["expect"] == "pass" else 1)
                    if name == "drifted":
                        self.assertEqual(scope_check(path)[0], 0)
                    if name == "disallowed":
                        self.assertEqual(scope_check(path)[0], 1)

    def test_converged_stack_reports_no_changes_on_a_second_preview(self) -> None:
        path = PREVIEWS / "converged" / "converged.json"
        steps = json.loads(path.read_text("utf-8"))["steps"]
        self.assertTrue(steps)
        self.assertEqual({s["op"] for s in steps}, {"same"})
        self.assertEqual(scope_check(path, "--expect-no-changes"), (0, "OK\n"))


class FakeCluster:
    """Fake of the runtime launch: tracks what the run left behind per key."""

    def __init__(self, answers: dict[str, object] | None = None) -> None:
        self.answers = answers or {}
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.logs: list[Path] = []
        self.timeouts: list[int] = []
        self.alive: set[str] = set()
        self.after: dict[str, callable] = {}

    def launch(self, argv, env, log, timeout):
        key = argv[argv.index("--make-key") + 1]
        self.calls.append((key, env))
        self.logs.append(log)
        self.timeouts.append(timeout)
        down = env.get("QA_DOWN")
        if key == "k3d_up":
            self.alive.add(env["QA_CLUSTER"])
        if key == "stack_test":
            self.alive.add(env["QA_CLUSTER"])
        if key in self.after:
            self.after[key](env)
        answer = self.answers.get(key)
        if answer is None and key not in self.answers:
            answer = last_line(key) if key in LAST_LINES else completed()
        if isinstance(answer, Exception):
            raise answer
        if key == "stack_test" and answer is not None:
            self.alive.discard(env["QA_CLUSTER"])
        if key == "k3d_down" and down == "cluster":
            self.alive.discard(env["QA_CLUSTER"])
        if key == "k3d_down" and down == "sweep":
            self.alive.clear()
        return answer

    @property
    def keys(self) -> list[str]:
        return [key for key, _ in self.calls]

    def leftovers(self, run: str) -> list[str]:
        return sorted(f"cluster {name}" for name in self.alive)


class RuntimeCase(Case):
    def setUp(self) -> None:
        super().setUp()
        self.cluster = FakeCluster()
        self.engine = True
        self.now = 0.0

    def adapters(self) -> qa_gates.Adapters:
        return qa_gates.Adapters(
            self.make.factory,
            self.plugin,
            self.fetch,
            self.gh,
            launch=self.cluster.launch,
            engine=lambda: self.engine() if callable(self.engine) else self.engine,
            leftovers=self.cluster.leftovers,
            clock=lambda: self.now,
        )

    def run_runtime(
        self, *extra: str, paths: list[str] | None = None, run: str = "r1"
    ) -> tuple[int, dict, str]:
        argv = ["runtime", "--repo", str(self.root), "--run", run, "--allow-network"]
        argv += ["--paths", self.paths_file(CHART if paths is None else paths)]
        argv += list(extra)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = qa_gates.main(argv, self.adapters())
        text = out.getvalue()
        report = json.loads(text) if text.strip() else {}
        return code, report, err.getvalue()


class RuntimeOrderTests(RuntimeCase):
    def test_gates_run_in_order_and_r4_is_last(self) -> None:
        code, report, _ = self.run_runtime()
        self.assertEqual(
            self.cluster.keys,
            [
                "k3d_up",
                "deploy_local",
                "rollout_dryrun",
                "shadow_e2e",
                "k3d_down",
                "stack_test",
                "k3d_down",
            ],
        )
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(
            [r["name"] for r in report["rows"]], ["R1", "R2", "RS", "R3", "R4"]
        )
        self.assertEqual({r["outcome"] for r in report["rows"]}, {"passed"})
        self.assertEqual(self.cluster.alive, set())

    def test_each_call_gets_its_cluster_label_and_down_mode(self) -> None:
        self.run_runtime(run="abc")
        envs = [(key, env) for key, env in self.cluster.calls]
        for key, env in envs:
            self.assertEqual(env["QA_RUN"], "abc")
            self.assertEqual(env["QA_LABEL"], "vilna.io/qa-run=abc")
        by_position = [env["QA_CLUSTER"] for _, env in envs]
        self.assertEqual(by_position, ["qa-abc-a"] * 5 + ["qa-abc-stack", ""])
        self.assertEqual(
            [env.get("QA_DOWN") for _, env in envs][4:],
            ["cluster", None, "sweep"][0:1] + [None, "sweep"],
        )

    def test_calls_log_under_target_logs_with_budgets_above_the_stage(self) -> None:
        self.run_runtime(run="abc")
        for log in self.cluster.logs:
            self.assertEqual(log.parent, self.root / "target" / "do-sdlc" / "logs")
        self.assertEqual(self.cluster.timeouts[0], 1200 + qa_gates.GRACE_SECONDS)
        self.assertEqual(self.cluster.timeouts[-1], 300 + qa_gates.GRACE_SECONDS)

    def test_ledger_is_written(self) -> None:
        self.run_runtime()
        path = self.root / "target" / "do-sdlc" / "qa" / "runtime.json"
        self.assertEqual(json.loads(path.read_text("utf-8"))["scope"], "runtime")

    def test_rs_not_applicable_still_deletes_the_cluster_before_r3(self) -> None:
        code, report, _ = self.run_runtime(paths=["docs/readme.md"])
        self.assertEqual(
            self.cluster.keys,
            [
                "k3d_up",
                "deploy_local",
                "rollout_dryrun",
                "k3d_down",
                "stack_test",
                "k3d_down",
            ],
        )
        self.assertEqual(self.outcomes(report)["RS"], ("not run", "not applicable"))
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(code, 0)
        self.assertIn("RS is not applicable", report["degrade_notes"][0])

    def test_without_a_change_list_a_service_is_assumed_touched(self) -> None:
        out = io.StringIO()
        argv = ["runtime", "--repo", str(self.root), "--run", "r1", "--allow-network"]
        with contextlib.redirect_stdout(out):
            qa_gates.main(argv, self.adapters())
        self.assertIn("shadow_e2e", self.cluster.keys)

    def test_missing_shadow_target_is_capability_absent_and_escalates(self) -> None:
        self.cluster.answers["shadow_e2e"] = with_status("CAPABILITY_ABSENT", 0)
        code, report, _ = self.run_runtime()
        self.assertEqual(self.outcomes(report)["RS"], ("not run", "capability absent"))
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(code, 1)
        self.assertEqual(self.cluster.keys.count("k3d_down"), 2)


class RuntimeCleanupTests(RuntimeCase):
    def assert_clean(self, report: dict) -> None:
        self.assertEqual(self.cluster.alive, set())
        self.assertEqual(self.cluster.keys[-1], "k3d_down")
        self.assertEqual(self.outcomes(report)["R4"], ("passed", ""))

    def test_r1_failure_skips_r2_and_rs_but_cleans_and_runs_r3(self) -> None:
        self.cluster.answers["k3d_up"] = failed("no docker network")
        code, report, _ = self.run_runtime()
        rows = self.outcomes(report)
        self.assertEqual(rows["R1"], ("failed", ""))
        self.assertEqual(rows["R2"], ("not run", "upstream gate failed"))
        self.assertEqual(rows["RS"], ("not run", "upstream gate failed"))
        self.assertEqual(rows["R3"], ("passed", ""))
        self.assertNotIn("deploy_local", self.cluster.keys)
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(code, 1)
        self.assert_clean(report)

    def test_exception_in_r2_is_a_failed_row_and_the_run_goes_on(self) -> None:
        self.cluster.answers["rollout_dryrun"] = RuntimeError("probe exploded")
        _, report, _ = self.run_runtime()
        rows = self.outcomes(report)
        self.assertEqual(rows["R2"], ("failed", ""))
        self.assertEqual(rows["RS"], ("passed", ""))
        self.assertEqual(rows["R3"], ("passed", ""))
        details = [f["detail"] for f in report["findings"] if f["gate"] == "R2"]
        self.assertIn("probe exploded", details[0])
        self.assert_clean(report)

    def test_sigterm_during_r3_ends_r3_and_still_runs_r4(self) -> None:
        self.cluster.after["stack_test"] = lambda env: os.kill(
            os.getpid(), signal.SIGTERM
        )
        before = signal.getsignal(signal.SIGTERM)
        code, report, _ = self.run_runtime()
        rows = self.outcomes(report)
        self.assertEqual(rows["R1"], ("passed", ""))
        self.assertEqual(rows["R3"], ("failed", ""))
        self.assertEqual(self.cluster.keys[-1], "k3d_down")
        self.assertEqual(self.cluster.keys.count("k3d_down"), 2)
        self.assertEqual(code, 1)
        self.assert_clean(report)
        self.assertIs(signal.getsignal(signal.SIGTERM), before)
        self.assertIn(
            "termination signal", [f["detail"] for f in report["findings"]][0]
        )

    def test_sigterm_during_r2_deletes_the_r1_cluster_in_the_cleanup(self) -> None:
        self.cluster.after["rollout_dryrun"] = lambda env: os.kill(
            os.getpid(), signal.SIGTERM
        )
        _, report, _ = self.run_runtime()
        rows = self.outcomes(report)
        self.assertEqual(rows["R2"], ("failed", ""))
        self.assertEqual(rows["RS"], ("not run", "upstream gate failed"))
        self.assertEqual(rows["R3"], ("not run", "upstream gate failed"))
        self.assertEqual(self.cluster.keys[-2:], ["k3d_down", "k3d_down"])
        self.assert_clean(report)

    def test_sigterm_at_the_boundary_leaves_r4_to_sweep(self) -> None:
        def stop(env: dict[str, str]) -> None:
            if env.get("QA_DOWN") == "cluster":
                os.kill(os.getpid(), signal.SIGTERM)

        self.cluster.after["k3d_down"] = stop
        _, report, _ = self.run_runtime()
        rows = self.outcomes(report)
        self.assertEqual(rows["R3"], ("not run", "upstream gate failed"))
        self.assertEqual(self.cluster.keys.count("k3d_down"), 2)
        self.assert_clean(report)

    def test_signals_during_the_cleanup_are_ignored(self) -> None:
        def stop(env: dict[str, str]) -> None:
            os.kill(os.getpid(), signal.SIGTERM)

        self.cluster.after["stack_test"] = stop
        calls = []

        def sweep(env: dict[str, str]) -> None:
            calls.append(env.get("QA_DOWN"))
            if env.get("QA_DOWN") == "sweep":
                os.kill(os.getpid(), signal.SIGTERM)

        self.cluster.after["k3d_down"] = sweep
        _, report, _ = self.run_runtime()
        self.assertIn("sweep", calls)
        self.assert_clean(report)

    def test_failed_boundary_is_noted_and_r4_sweeps(self) -> None:
        self.cluster.answers["k3d_down"] = failed("busy")
        _, report, _ = self.run_runtime()
        self.assertTrue(
            any("was not deleted" in note for note in report["degrade_notes"])
        )
        self.assertEqual(self.outcomes(report)["R4"], ("failed", ""))

    def test_failed_boundary_does_not_start_r3(self) -> None:
        self.cluster.answers["k3d_down"] = failed("busy")
        _, report, _ = self.run_runtime()
        keys = [key for key, _ in self.cluster.calls]
        self.assertNotIn("stack_test", keys)
        self.assertEqual(
            self.outcomes(report)["R3"], ("not run", "upstream gate failed")
        )
        self.assertTrue(any("R3 is not run" in n for n in report["degrade_notes"]))

    def test_leftovers_fail_r4_and_are_named(self) -> None:
        self.cluster.leftovers = lambda run: ["volume abc123", "cluster qa-r1-a"]
        _, report, _ = self.run_runtime()
        self.assertEqual(self.outcomes(report)["R4"], ("failed", ""))
        detail = [f["detail"] for f in report["findings"] if f["step"] == "listing"]
        self.assertIn("volume abc123", detail[0])

    def test_unreadable_listing_fails_r4(self) -> None:
        def broken(run: str) -> list[str]:
            raise OSError("docker is gone")

        self.cluster.leftovers = broken
        _, report, _ = self.run_runtime()
        self.assertEqual(self.outcomes(report)["R4"], ("failed", ""))
        detail = [f["detail"] for f in report["findings"] if f["step"] == "listing"]
        self.assertIn("docker is gone", detail[0])

    def test_null_k3d_down_with_nothing_left_is_capability_absent(self) -> None:
        self.cluster.answers["k3d_down"] = with_status("CAPABILITY_ABSENT", 0)
        _, report, _ = self.run_runtime()
        self.assertEqual(self.outcomes(report)["R4"], ("not run", "capability absent"))
        self.assertEqual(report["status"], "ESCALATED")


class RuntimeEngineAndBudgetTests(RuntimeCase):
    def test_no_container_engine_marks_every_row_and_exits_1(self) -> None:
        self.engine = False
        code, report, _ = self.run_runtime()
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "ESCALATED")
        for row in report["rows"]:
            self.assertEqual(
                (row["outcome"], row["reason"]), ("not run", "no container engine")
            )
        self.assertEqual(self.cluster.calls, [])
        self.assertEqual(report["findings"][0]["gate"], "runtime")

    def test_a_signal_during_the_engine_probe_still_writes_the_ledger(self) -> None:
        def probe() -> bool:
            os.kill(os.getpid(), signal.SIGTERM)
            return True  # pragma: no cover - the handler raises first

        self.engine = probe  # type: ignore[assignment]
        code, report, _ = self.run_runtime()
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(self.cluster.calls, [])
        self.assertIn("engine probe", report["findings"][0]["detail"])
        self.assertEqual(code, 1)

    def test_timeout_record_is_not_run_timeout(self) -> None:
        self.cluster.answers["stack_test"] = with_status("TIMEOUT")
        _, report, _ = self.run_runtime()
        self.assertEqual(self.outcomes(report)["R3"], ("not run", "timeout"))
        self.assertEqual(report["status"], "ESCALATED")

    def test_a_call_reached_after_the_stage_budget_is_not_started(self) -> None:
        def spend(env: dict[str, str]) -> None:
            self.now += 1300

        self.cluster.after["k3d_up"] = spend
        _, report, _ = self.run_runtime()
        self.assertEqual(self.outcomes(report)["R1"], ("not run", "timeout"))
        self.assertNotIn("deploy_local", self.cluster.keys)

    def test_run_id_is_checked_and_generated_when_missing(self) -> None:
        code, _, err = self.run_runtime(run="Bad Run")
        self.assertEqual(code, 2)
        self.assertIn("--run", err)
        code, _, err = self.run_runtime(run="a" * 24)
        self.assertEqual(code, 2)
        self.assertIn("1 to 23", err)
        code, _, _ = self.run_runtime(run="a" * 23)
        self.assertEqual(code, 0)
        out = io.StringIO()
        argv = ["runtime", "--repo", str(self.root), "--allow-network"]
        with (
            contextlib.redirect_stdout(out),
            unittest.mock.patch.object(
                qa_gates.secrets, "token_hex", return_value="deadbeef"
            ),
        ):
            qa_gates.main(argv, self.adapters())
        self.assertEqual(json.loads(out.getvalue())["run"], "deadbeef")

    def test_unreadable_profile_exits_2(self) -> None:
        (self.root / ".claude" / "devops-sdlc.yml").unlink()
        code, _, err = self.run_runtime()
        self.assertEqual(code, 2)
        self.assertTrue(err)


class LaunchCallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.log = self.dir / "logs" / "x.log"

    def test_output_goes_to_the_logs_and_the_result(self) -> None:
        code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
        result = qa_gates.launch_call(
            [sys.executable, "-c", code], dict(os.environ), self.log, 30
        )
        self.assertEqual(result, qa_gates.ExecResult(3, "out\n", "err\n"))
        self.assertEqual(self.log.read_text("utf-8"), "out\n")
        self.assertEqual(self.log.with_suffix(".err").read_text("utf-8"), "err\n")

    def test_a_call_that_ends_at_once_is_not_held_back(self) -> None:
        sleeps: list[float] = []

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            time.sleep(0.05)

        result = qa_gates.launch_call(
            [sys.executable, "-c", "pass"],
            dict(os.environ),
            self.log,
            30,
            sleep=sleep,
        )
        self.assertEqual(result.code, 0)
        self.assertEqual(sleeps[0], qa_gates.POLL_START_SECONDS)
        self.assertLess(sum(sleeps), 5)

    def test_polls_at_most_every_thirty_seconds_and_ends_a_call_over_budget(
        self,
    ) -> None:
        clock = {"now": 0.0}
        sleeps: list[float] = []

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock["now"] += seconds
            time.sleep(0.01)

        result = qa_gates.launch_call(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            dict(os.environ),
            self.log,
            75,
            clock=lambda: clock["now"],
            sleep=sleep,
        )
        self.assertEqual(sleeps[:7], [0.5, 1, 2, 4, 8, 16, 30])
        self.assertEqual(max(sleeps), 30)
        self.assertEqual(sum(sleeps), 75)
        self.assertEqual(json.loads(result.stdout), {"status": "TIMEOUT"})

    def test_an_exception_while_polling_ends_the_process_group(self) -> None:
        def sleep(seconds: float) -> None:
            raise Terminated_()

        with self.assertRaises(Terminated_):
            qa_gates.launch_call(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                dict(os.environ),
                self.log,
                75,
                sleep=sleep,
            )


class StopCallTests(unittest.TestCase):
    def test_a_vanished_process_and_a_stubborn_one(self) -> None:
        gone = unittest.mock.Mock(pid=1)
        with (
            unittest.mock.patch.object(
                qa_gates.os, "kill", side_effect=ProcessLookupError
            ),
            unittest.mock.patch.object(
                qa_gates.devops, "terminate_process_tree"
            ) as kill,
        ):
            gone.wait.side_effect = [subprocess.TimeoutExpired("x", 1), 0]
            qa_gates._stop_call(gone, grace=0)
        kill.assert_called_once_with(gone)

    def test_a_signal_ends_the_make_tree_not_only_exec(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        marker = root / "marker"
        argv = [
            sys.executable,
            "-c",
            "import os,sys,subprocess,time;"
            "sys.path.insert(0, sys.argv[1]);import devops_k8s;"
            "from pathlib import Path;"
            "devops_k8s._launch(['sh','-c',sys.argv[2]], Path(sys.argv[3]),"
            "dict(os.environ), 60)",
            str(Path(qa_gates.__file__).parent),
            f"echo $$ > {root}/pid; sleep 30; touch {marker}",
            str(root),
        ]

        def stop(seconds: float) -> None:
            if (root / "pid").exists():
                raise Terminated_()
            time.sleep(0.1)

        with self.assertRaises(Terminated_):
            qa_gates.launch_call(
                argv, dict(os.environ), root / "logs" / "x.log", 60, sleep=stop
            )
        pid = int((root / "pid").read_text().strip())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertFalse(marker.exists())

    def test_forward_stop_ends_the_child_and_exits_with_the_signal(self) -> None:
        import threading

        import devops_k8s

        process = subprocess.Popen(["sleep", "30"], start_new_session=True)
        self.addCleanup(process.wait)
        timer = threading.Timer(0.3, os.kill, (os.getpid(), signal.SIGTERM))
        timer.start()
        self.addCleanup(timer.join)
        before = signal.getsignal(signal.SIGTERM)
        with self.assertRaises(SystemExit) as caught:
            with devops_k8s._forward_stop(process):
                process.wait(timeout=10)
        self.assertEqual(caught.exception.code, 128 + signal.SIGTERM)
        self.assertIsNotNone(process.wait(timeout=5))
        self.assertIs(signal.getsignal(signal.SIGTERM), before)

    def test_forward_stop_without_a_main_thread_installs_nothing(self) -> None:
        import threading

        import devops_k8s

        seen: list[str] = []

        def body() -> None:
            with devops_k8s._forward_stop(unittest.mock.Mock()):
                seen.append("ran")

        thread = threading.Thread(target=body)
        thread.start()
        thread.join()
        self.assertEqual(seen, ["ran"])


class Terminated_(BaseException):
    pass


class DefaultAdapterTests(unittest.TestCase):
    def test_container_engine(self) -> None:
        run = unittest.mock.patch.object(qa_gates.subprocess, "run")
        which = unittest.mock.patch.object(qa_gates.shutil, "which")
        with which as found, run as call:
            found.return_value = None
            self.assertFalse(qa_gates.container_engine())
            found.return_value = "/usr/bin/docker"
            call.return_value = subprocess.CompletedProcess([], 0)
            self.assertTrue(qa_gates.container_engine())
            call.return_value = subprocess.CompletedProcess([], 1)
            self.assertFalse(qa_gates.container_engine())
            call.side_effect = OSError("gone")
            self.assertFalse(qa_gates.container_engine())

    def test_list_leftovers_reads_docker_and_k3d(self) -> None:
        answers = {
            "ps": "c1\n",
            "network": "n1\n\n",
            "volume": "",
            "cluster": json.dumps(
                [
                    {"name": "qa-r1-a"},
                    {"name": "other"},
                    "junk",
                    {"name": "qa-r1-stack"},
                ]
            ),
        }
        seen: list[list[str]] = []

        def fake(argv, **kwargs):
            seen.append(argv)
            return subprocess.CompletedProcess(argv, 0, answers[argv[1]], "")

        which = unittest.mock.patch.object(
            qa_gates.shutil, "which", side_effect=lambda name: "/bin/" + name
        )
        with which, unittest.mock.patch.object(qa_gates.subprocess, "run", fake):
            found = qa_gates.list_leftovers("r1")
        self.assertEqual(
            found,
            [
                "container c1",
                "network n1",
                "cluster qa-r1-a",
                "cluster qa-r1-stack",
            ],
        )
        self.assertIn("label=vilna.io/qa-run=r1", seen[0])

    def test_list_leftovers_without_k3d_or_docker_on_path(self) -> None:
        def fake(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 0, "", "")

        which = unittest.mock.patch.object(qa_gates.shutil, "which", return_value=None)
        with which, unittest.mock.patch.object(qa_gates.subprocess, "run", fake):
            self.assertEqual(qa_gates.list_leftovers("r1"), [])
        self.assertEqual(qa_gates._cluster_names("", "r1"), [])

    def test_default_adapters_use_the_real_functions(self) -> None:
        adapters = qa_gates.default_adapters()
        self.assertIs(adapters.launch, qa_gates.launch_call)
        self.assertIs(adapters.engine, qa_gates.container_engine)
        self.assertIs(adapters.leftovers, qa_gates.list_leftovers)


class RealRuntimeTests(RuntimeCase):
    """Real ``devops_k8s.py exec``, real Makefile, real background launch."""

    def test_make_targets_see_the_run_variables(self) -> None:
        state = self.root / "state.txt"
        recipe = f"\t@echo $@ $(QA_CLUSTER) $${{QA_RUN}} $${{QA_DOWN}} >> {state}\n"
        recipe += "\t@echo '" + json.dumps(LAST_LINES["rollout_dryrun"]) + "'\n"
        names = "k3d-up deploy-local rollout-dryrun shadow-e2e stack-test k3d-down"
        text = "".join(f"{name}:\n{recipe}" for name in names.split())
        (self.root / "Makefile").write_text(text, encoding="utf-8")
        adapters = qa_gates.Adapters(
            self.make.factory,
            self.plugin,
            self.fetch,
            self.gh,
            engine=lambda: True,
            leftovers=lambda run: [],
        )
        argv = ["runtime", "--repo", str(self.root), "--run", "real", "--allow-network"]
        argv += ["--paths", self.paths_file(CHART)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = qa_gates.main(argv, adapters)
        self.assertEqual(code, 0, out.getvalue())
        lines = state.read_text("utf-8").splitlines()
        self.assertEqual(lines[0], "k3d-up qa-real-a real")
        self.assertEqual(lines[4], "k3d-down qa-real-a real cluster")
        self.assertEqual(lines[5], "stack-test qa-real-stack real")
        self.assertEqual(lines[6], "k3d-down real sweep")
        self.assertTrue(
            list(
                (self.root / "target" / "do-sdlc" / "logs").glob(
                    "real-R4-k3d_down-????????T??????Z.log"
                )
            )
        )


class LogNameTests(RuntimeCase):
    def test_a_rerun_in_the_same_second_never_reuses_a_log(self) -> None:
        with unittest.mock.patch.object(
            qa_gates.time, "strftime", return_value="20260101T000000Z"
        ):
            self.run_runtime(run="same")
            first = list(self.cluster.logs)
            for log in first:
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_text("earlier call\n", encoding="utf-8")
            self.cluster.logs.clear()
            self.run_runtime(run="same")
        second = list(self.cluster.logs)
        self.assertTrue(first and second)
        self.assertFalse(set(first) & set(second))
        for log in first:
            self.assertEqual(log.read_text("utf-8"), "earlier call\n")

    def test_unused_log_counts_up_over_log_and_error_files(self) -> None:
        directory = self.root / "logs"
        directory.mkdir()
        first = qa_gates._unused_log(directory, "a")
        self.assertEqual(first.name, "a.log")
        first.with_suffix(".err").write_text("", encoding="utf-8")
        second = qa_gates._unused_log(directory, "a")
        self.assertEqual(second.name, "a-2.log")
        second.write_text("", encoding="utf-8")
        self.assertEqual(qa_gates._unused_log(directory, "a").name, "a-3.log")


class UnusedLogReservationTests(RuntimeCase):
    def test_both_files_are_reserved_and_a_dangling_link_is_skipped(self) -> None:
        directory = self.root / "logs2"
        directory.mkdir()
        outside = self.root / "outside.txt"
        (directory / "a.log").symlink_to(outside)
        log = qa_gates._unused_log(directory, "a")
        self.assertEqual(log.name, "a-2.log")
        self.assertTrue(log.exists() and log.with_suffix(".err").exists())
        self.assertFalse(outside.exists())

    def test_a_taken_error_file_releases_the_log_and_counts_up(self) -> None:
        directory = self.root / "logs3"
        directory.mkdir()
        (directory / "b.err").write_text("", encoding="utf-8")
        log = qa_gates._unused_log(directory, "b")
        self.assertEqual(log.name, "b-2.log")
        self.assertFalse((directory / "b.log").exists())


class LastLineTests(RuntimeCase):
    """The last line of R2, RS and R3 is validated (Story 3.6, FR-20, NFR-18)."""

    def row(self, report: dict, name: str) -> dict:
        return next(r for r in report["rows"] if r["name"] == name)

    def test_unit_cases(self) -> None:
        check = qa_gates.last_line_problem
        good = json.dumps(LAST_LINES["stack_test"])
        self.assertEqual(check("stack_test", f"noise\n{good}\n\n"), "")
        self.assertIn("no last line", check("stack_test", " \n"))
        self.assertIn("not a JSON object", check("stack_test", "done\n"))
        self.assertIn("not a JSON object", check("stack_test", "[1]\n"))
        self.assertIn("status 'failed'", check("stack_test", '{"status": "failed"}'))
        self.assertIn("status 'None'", check("stack_test", "{}"))
        cases = json.dumps(LAST_LINES["rollout_dryrun"])
        self.assertEqual(check("rollout_dryrun", cases), "")
        self.assertIn("cases", check("rollout_dryrun", '{"status": "ok"}'))
        bad = json.dumps({"status": "ok", "cases": {"good": "Failed"}})
        self.assertIn("cases", check("rollout_dryrun", bad))

    def test_r3_with_a_last_line_that_is_not_json_is_failed(self) -> None:
        self.cluster.answers["stack_test"] = with_output("all green\n")
        code, report, _ = self.run_runtime()
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(self.row(report, "R3")["outcome"], "failed")
        self.assertIn("not a JSON object", report["findings"][0]["detail"])

    def test_r3_with_a_status_other_than_ok_is_failed(self) -> None:
        line = json.dumps({"command": "stack-test", "status": "failed"})
        self.cluster.answers["stack_test"] = with_output(line + "\n")
        _, report, _ = self.run_runtime()
        self.assertEqual(self.row(report, "R3")["outcome"], "failed")
        self.assertEqual(self.row(report, "R4")["outcome"], "passed")

    def test_r3_without_any_output_is_failed(self) -> None:
        self.cluster.answers["stack_test"] = completed()
        _, report, _ = self.run_runtime()
        self.assertEqual(self.row(report, "R3")["outcome"], "failed")

    def test_r2_needs_the_three_expected_cases_and_rs_needs_status_ok(self) -> None:
        self.cluster.answers["rollout_dryrun"] = with_output('{"status": "ok"}\n')
        self.cluster.answers["shadow_e2e"] = with_output('{"status": "failed"}\n')
        _, report, _ = self.run_runtime()
        self.assertEqual(self.row(report, "R2")["outcome"], "failed")
        self.assertEqual(self.row(report, "RS")["outcome"], "failed")

    def test_a_target_outside_the_checked_keys_is_not_read(self) -> None:
        self.cluster.answers["k3d_up"] = with_output("no json here\n")
        _, report, _ = self.run_runtime()
        self.assertEqual(self.row(report, "R1")["outcome"], "passed")


EPICS = """# Epics

### Story 1.1: First

text

### Story 2.1: Second

text

### Story 2.2: Third
"""
BOOT = """bootstrap:
  waive: [R3]
  repositories: [acme/platform]
  until: "2099-12-31"
  approved_by: maintainer
  approval_ref: "acme/platform#12"
"""
SERVICE_CHANGE = ["services/api/main.rs"]
DOC_CHANGE = ["docs/readme.md"]


class ReportCase(Case):
    """``qa_gates.py report``: verdict, evidence table and fix story (Story 3.6)."""

    def ledgers(
        self,
        static: dict[str, tuple[str, str]] | None = None,
        runtime: dict[str, tuple[str, str]] | None = None,
        findings: list | None = None,
        runtime_ledger: bool = True,
    ) -> None:
        directory = self.root / qa_gates.LEDGER_DIR
        directory.mkdir(parents=True, exist_ok=True)

        def rows(names, given) -> list[dict]:
            out = []
            for name in names:
                outcome, reason = (given or {}).get(name, ("passed", ""))
                out.append(qa_gates.make_row(name, outcome, reason))
            return out

        static_rows = rows(
            [*qa_gates.STATIC_GATES, qa_gates.PULUMI_ROW, qa_gates.COST_ROW], static
        )
        for row in static_rows:
            if row["name"] == qa_gates.PULUMI_ROW and row["outcome"] == "passed":
                row.update(outcome="not run", reason="no hosting layer")
        document = {"scope": "service", "rows": static_rows, "findings": findings or []}
        (directory / "static-service.json").write_text(json.dumps(document), "utf-8")
        if runtime_ledger:
            document = {
                "scope": "runtime",
                "rows": rows(qa_gates.RUNTIME_ORDER, runtime),
            }
            (directory / "runtime.json").write_text(json.dumps(document), "utf-8")

    def epics(self, text: str = EPICS) -> Path:
        target = self.root / "epics.md"
        target.write_text(text, encoding="utf-8")
        return target

    def report(self, *extra: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = ["report", "--repo", str(self.root), *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = qa_gates.main(argv)
        return code, out.getvalue(), err.getvalue()

    def summary(self, out: str) -> dict:
        return json.loads(out.strip().splitlines()[-1])

    def waiver_profile(self, boot: str = BOOT) -> None:
        text = (self.root / ".claude" / "devops-sdlc.yml").read_text("utf-8")
        text = text.replace("stack_test: stack-test", "stack_test: null")
        self.profile(text.replace("bootstrap: null\n", boot))


FAILING = {"G3": ("failed", ""), "R2": ("failed", "")}


class VerdictTests(ReportCase):
    def drop_cost(self, name: str = "static-service.json") -> None:
        path = self.root / qa_gates.LEDGER_DIR / name
        document = json.loads(path.read_text("utf-8"))
        document["rows"] = [r for r in document["rows"] if r["name"] != "cost"]
        path.write_text(json.dumps(document), "utf-8")

    def test_a_service_ledger_without_a_cost_row_is_not_a_pass(self) -> None:
        self.ledgers()
        self.drop_cost()
        code, out, _ = self.report("--paths", self.paths_file(CHART))
        self.assertEqual(code, 1)
        self.assertIn("cost has no ledger row", out)
        self.assertEqual(self.summary(out)["run"], "ESCALATED")

    def test_a_ledger_without_the_service_scope_does_not_owe_the_cost_row(self) -> None:
        self.ledgers()
        self.drop_cost()
        path = self.root / qa_gates.LEDGER_DIR / "static-service.json"
        document = json.loads(path.read_text("utf-8"))
        document["scope"] = "deploy"
        path.write_text(json.dumps(document), "utf-8")
        code, out, _ = self.report("--paths", self.paths_file(CHART))
        self.assertNotIn("cost has no ledger row", out)
        self.assertEqual(code, 0, out)

    def test_a_ledger_whose_scope_is_not_a_string_is_a_usage_error(self) -> None:
        for bad in ([], 3, None):
            self.ledgers()
            path = self.root / qa_gates.LEDGER_DIR / "static-service.json"
            document = json.loads(path.read_text("utf-8"))
            document["scope"] = bad
            path.write_text(json.dumps(document), "utf-8")
            code, _, err = self.report("--paths", self.paths_file(CHART))
            self.assertEqual(code, 2)
            self.assertIn("scope must be a string", err)

    def test_a_ledger_that_names_no_scope_counts_as_a_service_ledger(self) -> None:
        self.ledgers()
        path = self.root / qa_gates.LEDGER_DIR / "static-service.json"
        document = json.loads(path.read_text("utf-8"))
        del document["scope"]
        path.write_text(json.dumps(document), "utf-8")
        scopes = qa_gates._ledger_scopes([path])
        self.assertEqual(scopes, frozenset({"service"}))

    def test_all_passed_is_a_pass_with_one_evidence_row_per_gate(self) -> None:
        self.ledgers()
        code, out, _ = self.report("--paths", self.paths_file(CHART))
        self.assertEqual(code, 0)
        self.assertIn("QA verdict: PASS (PASS)", out)
        table = re.findall(r"^\| (?:G\d|R\w) \|", out, re.MULTILINE)
        self.assertEqual(len(table), 13)
        self.assertNotIn("G7-pulumi", out)
        self.assertNotIn("Fix QA findings", out)
        self.assertEqual(
            self.summary(out),
            {
                "command": "report",
                "status": "ok",
                "verdict": "PASS",
                "run": "PASS",
                "fix_story": "none",
            },
        )

    def test_failed_rows_give_a_fail_and_a_fix_story_block(self) -> None:
        findings = [
            {"gate": "G3", "step": "make.kube_linter", "detail": "no   limits\nset"},
            "skipped",
        ]
        self.ledgers(static={"G3": ("failed", "")}, runtime=FAILING, findings=findings)
        epics = self.epics()
        code, out, _ = self.report("--epics", str(epics))
        self.assertEqual(code, 1)
        self.assertIn("QA verdict: FAIL (FAILED)", out)
        self.assertIn("### Story 2.3: Fix QA findings 1", out)
        given = [line for line in out.splitlines() if line.startswith("- **Given**")]
        self.assertEqual(len(given), 2)
        self.assertIn("QA gate G3 is recorded `failed` (no limits set)", given[0])
        self.assertIn("**When**", given[0])
        self.assertIn("**Then** it is `passed`", given[0])
        self.assertIn("QA gate R2 is recorded `failed` (the gate failed)", given[1])
        self.assertEqual(epics.read_text("utf-8"), EPICS)
        self.assertEqual(self.summary(out)["fix_story"], "none")

    def test_without_an_epics_file_the_block_keeps_placeholders(self) -> None:
        self.ledgers(runtime=FAILING)
        code, out, _ = self.report()
        self.assertEqual(code, 1)
        self.assertIn("### Story <E>.<k>: Fix QA findings <n>", out)

    def test_a_long_detail_is_cut(self) -> None:
        findings = [{"gate": "G3", "detail": "x" * 500}]
        self.ledgers(static={"G3": ("failed", "")}, findings=findings)
        _, out, _ = self.report()
        line = next(x for x in out.splitlines() if x.startswith("- **Given**"))
        self.assertIn("x" * 160 + "...", line)
        self.assertLess(len(line), 400)

    def test_not_run_rows_are_open_and_escalate(self) -> None:
        self.ledgers(runtime={"R1": ("not run", "no container engine")})
        code, out, _ = self.report()
        self.assertEqual(code, 1)
        self.assertIn("(ESCALATED)", out)
        self.assertIn("recorded `not run (no container engine)`", out)

    def test_a_missing_gate_is_recorded_not_run(self) -> None:
        self.ledgers(runtime_ledger=False)
        code, out, _ = self.report()
        self.assertEqual(code, 1)
        self.assertIn("R1 has no ledger row", out)
        self.assertIn("| R3 | not run | upstream gate failed |", out)

    def test_failure_wins_over_not_run(self) -> None:
        self.ledgers(static={"G1": ("failed", "")}, runtime_ledger=False)
        _, out, _ = self.report()
        self.assertIn("(FAILED)", out)

    def test_extra_rows_follow_the_expected_ones(self) -> None:
        self.ledgers()
        path = self.root / qa_gates.LEDGER_DIR / "extra.json"
        extra = {"rows": [qa_gates.make_row("X1", "failed")]}
        path.write_text(json.dumps(extra), "utf-8")
        _, out, _ = self.report("--ledger", str(path))
        self.assertIn("| X1 | failed | - |", out)
        self.assertIn("R1 has no ledger row", out)

    def test_the_conditional_ledger_is_folded_when_it_exists(self) -> None:
        self.ledgers()
        _, out, _ = self.report()
        self.assertNotIn("| R6 |", out)
        directory = self.root / qa_gates.LEDGER_DIR
        rows = [qa_gates.make_row("R6", "failed")]
        (directory / "conditional.json").write_text(
            json.dumps({"scope": "conditional", "rows": rows}), "utf-8"
        )
        code, out, _ = self.report()
        self.assertEqual(code, 1)
        self.assertIn("| R6 | failed | - |", out)

    def write_conditional(self, rows: list[dict]) -> None:
        directory = self.root / qa_gates.LEDGER_DIR
        (directory / "conditional.json").write_text(
            json.dumps({"scope": "conditional", "rows": rows}), "utf-8"
        )

    def test_a_conditional_not_applicable_row_does_not_block_the_report(self) -> None:
        self.ledgers()
        self.write_conditional(
            [
                qa_gates.make_row("DE", "not run", "not applicable"),
                qa_gates.make_row("G7-host", "not run", "no hosting layer"),
            ]
        )
        code, out, _ = self.report()
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)

    def test_a_conditional_budget_timeout_escalates_the_report(self) -> None:
        self.ledgers()
        self.write_conditional([qa_gates.make_row("budget", "not run", "timeout")])
        code, out, _ = self.report()
        self.assertEqual(code, 1)
        self.assertIn("ESCALATED", out)
        self.assertIn("budget", out)

    def test_a_base_row_not_applicable_still_escalates(self) -> None:
        self.ledgers(runtime={"R1": ("not run", "not applicable")})
        code, out, _ = self.report()
        self.assertEqual(code, 1)
        self.assertIn("ESCALATED", out)

    def test_explicit_ledgers_are_merged_later_wins(self) -> None:
        self.ledgers(runtime=FAILING)
        directory = self.root / qa_gates.LEDGER_DIR
        fixed = {"rows": [qa_gates.make_row("R2", "passed")]}
        later = directory / "later.json"
        later.write_text(json.dumps(fixed), "utf-8")
        args = [str(directory / "static-service.json"), str(directory / "runtime.json")]
        _, out, _ = self.report(
            "--ledger", args[0], "--ledger", args[1], "--ledger", str(later)
        )
        self.assertIn("| R2 | passed | - |", out)

    def test_bad_inputs_exit_2(self) -> None:
        self.ledgers()
        directory = self.root / qa_gates.LEDGER_DIR
        bad = directory / "bad.json"
        for text in ("not json", "[]", '{"rows": [{"name": "G1"}]}'):
            bad.write_text(text, "utf-8")
            code, _, err = self.report("--ledger", str(bad))
            self.assertEqual(code, 2, text)
            self.assertIn("is not a QA ledger", err)
        bad.write_text('{"rows": [{"name": "G1", "outcome": "?"}]}', "utf-8")
        self.assertEqual(self.report("--ledger", str(bad))[0], 2)
        code, _, err = self.report("--ledger", str(directory / "missing.json"))
        self.assertEqual(code, 2)
        self.assertIn("missing.json", err)
        code, _, err = self.report("--base", "a")
        self.assertEqual((code, "--base together" in err), (2, True))
        (directory / "static-service.json").unlink()
        self.assertEqual(self.report()[0], 2)

    def test_base_and_head_name_the_changed_paths(self) -> None:
        self.ledgers(runtime={"RS": ("not run", "not applicable")})
        with unittest.mock.patch.object(
            result_record, "git_diff_names", return_value=SERVICE_CHANGE
        ) as diff:
            code, out, _ = self.report("--base", "a", "--head", "b")
        self.assertEqual(diff.call_args.args, ("a", "b"))
        self.assertEqual(code, 1)
        self.assertIn("touches 1 service directories", out)


class ScopeAndWaiverTests(ReportCase):
    RS_NA = {"RS": ("not run", "not applicable")}

    def test_rs_not_applicable_without_a_service_change_is_a_pass(self) -> None:
        self.ledgers(runtime=self.RS_NA)
        code, out, _ = self.report("--paths", self.paths_file(DOC_CHANGE))
        self.assertEqual(code, 0)
        self.assertIn("| RS | not run | not applicable |", out)
        self.assertEqual(self.summary(out)["run"], "PASS")

    def test_rs_not_applicable_with_a_service_change_is_not_a_pass(self) -> None:
        self.ledgers(runtime=self.RS_NA)
        code, out, _ = self.report("--paths", self.paths_file(SERVICE_CHANGE))
        self.assertEqual(code, 1)
        self.assertEqual(self.summary(out)["run"], "ESCALATED")

    def test_rs_not_applicable_without_a_change_list_is_taken_from_the_ledger(
        self,
    ) -> None:
        self.ledgers(runtime=self.RS_NA)
        self.assertEqual(self.report()[0], 0)

    def test_null_shadow_key_with_services_touched_escalates(self) -> None:
        self.ledgers(runtime={"RS": ("not run", "capability absent")})
        code, out, _ = self.report("--paths", self.paths_file(SERVICE_CHANGE))
        self.assertEqual((code, self.summary(out)["run"]), (1, "ESCALATED"))
        self.assertIn("QA gate RS is recorded `not run (capability absent)`", out)

    def test_valid_waiver_records_r3_and_passes(self) -> None:
        self.waiver_profile()
        self.ledgers(runtime={"R3": ("not run", "capability absent"), **self.RS_NA})
        code, out, _ = self.report("--paths", self.paths_file(DOC_CHANGE))
        self.assertEqual(code, 0, out)
        reason = "not applicable: bootstrap, stack not yet available"
        self.assertIn(f"| R3 | not run | {reason} |", out)
        self.assertIn(
            "note: bootstrap-mode: R3 waived for acme/platform until 2099-12-31, "
            "approved acme/platform#12",
            out,
        )
        self.assertEqual(self.summary(out)["run"], "PASS")

    def test_waiver_does_not_excuse_rs_or_r1(self) -> None:
        self.waiver_profile()
        r3 = ("not run", "capability absent")
        for name, row in (
            ("RS", ("not run", "capability absent")),
            ("RS", ("failed", "")),
            ("R1", ("failed", "")),
            ("R4", ("not run", "timeout")),
        ):
            self.ledgers(runtime={"R3": r3, name: row})
            code, out, _ = self.report("--paths", self.paths_file(SERVICE_CHANGE))
            self.assertEqual(code, 1, (name, row))
            self.assertIn("(FAILED)" if row[0] == "failed" else "(ESCALATED)", out)

    def test_invalid_waivers_fail_and_escalate(self) -> None:
        r3 = {"R3": ("not run", "capability absent")}
        cases = {
            "expired": BOOT.replace("2099-12-31", "2000-01-01"),
            "other repo": BOOT.replace("[acme/platform]", "[acme/other]"),
            "no approver": BOOT.replace("approved_by: maintainer", "approved_by: ''"),
        }
        for name, boot in cases.items():
            self.waiver_profile(boot)
            self.ledgers(runtime=r3)
            code, out, _ = self.report()
            self.assertEqual((code, self.summary(out)["run"]), (1, "ESCALATED"), name)
            self.assertIn("QA gate R3 is recorded `not run (capability absent)`", out)
            self.assertNotIn("bootstrap-mode:", out)

    def test_no_bootstrap_entry_leaves_r3_escalated(self) -> None:
        self.ledgers(runtime={"R3": ("not run", "capability absent")})
        code, out, _ = self.report()
        self.assertEqual(code, 1)
        self.assertIn("the profile has no bootstrap entry", out)

    def test_available_stack_forbids_the_waiver(self) -> None:
        self.waiver_profile()
        contract = self.root / "contract.yml"
        text = (PLUGIN / "contract" / "platform-contract.yml").read_text("utf-8")
        contract.write_text(text.replace("status: planned", "status: available"))
        self.ledgers(runtime={"R3": ("not run", "capability absent")})
        code, out, _ = self.report("--contract", str(contract))
        self.assertEqual(code, 1)
        self.assertIn("stack.status is available", out)

    def test_waiver_applies_to_a_capability_absent_r3_only(self) -> None:
        self.waiver_profile()
        self.ledgers(runtime={"R3": ("not run", "timeout")})
        code, out, _ = self.report()
        self.assertEqual(code, 1)
        self.assertNotIn("bootstrap-mode:", out)


class SelectionReportTests(ReportCase):
    def selection(self, *gates: str) -> str:
        target = self.root / "sel.json"
        items = [{"id": "C-05", "proof": list(gates)}]
        target.write_text(json.dumps({"components": items}), encoding="utf-8")
        return str(target)

    def test_a_missing_conditional_ledger_is_not_a_pass_for_a_selection(self) -> None:
        self.ledgers()
        selection = self.selection("R6")
        code, out, _ = self.report("--paths", self.paths_file(CHART))
        self.assertEqual(code, 0, out)
        code, out, _ = self.report(
            "--paths", self.paths_file(CHART), "--selection", selection
        )
        self.assertEqual(code, 1)
        self.assertIn("R6 is required by the selection and has no ledger row", out)
        self.assertIn('"run": "ESCALATED"', out)

    def test_the_verdict_procedure_passes_the_selection_to_report(self) -> None:
        skill = Path(__file__).resolve().parents[1] / "skills" / "k8s-qa" / "SKILL.md"
        text = " ".join(skill.read_text(encoding="utf-8").split())
        self.assertIn("qa_gates.py report --selection FILE", text)

    def test_a_selection_without_conditional_gates_still_passes(self) -> None:
        self.ledgers()
        code, out, _ = self.report(
            "--paths", self.paths_file(CHART), "--selection", self.selection("R1")
        )
        self.assertEqual(code, 0, out)

    def test_a_row_in_the_ledger_satisfies_the_selection(self) -> None:
        self.ledgers()
        document = {"scope": "conditional", "rows": [qa_gates.make_row("R6", "passed")]}
        path = self.root / qa_gates.LEDGER_DIR / "conditional.json"
        path.write_text(json.dumps(document), "utf-8")
        code, out, _ = self.report(
            "--paths", self.paths_file(CHART), "--selection", self.selection("R6")
        )
        self.assertEqual(code, 0, out)

    def test_an_unreadable_selection_is_a_usage_error(self) -> None:
        self.ledgers()
        bad = self.root / "bad.json"
        bad.write_text("not json", encoding="utf-8")
        code, _, err = self.report(
            "--paths", self.paths_file(CHART), "--selection", str(bad)
        )
        self.assertEqual(code, 2)
        self.assertIn("--selection is not readable", err)


class AppendTests(ReportCase):
    def test_block_is_appended_once_with_the_next_story_number(self) -> None:
        self.ledgers(runtime=FAILING)
        epics = self.epics()
        code, out, _ = self.report("--append", str(epics))
        self.assertEqual(code, 0)
        self.assertEqual(self.summary(out)["fix_story"], "appended")
        text = epics.read_text("utf-8")
        self.assertTrue(text.startswith(EPICS + "\n### Story 2.3: Fix QA findings 1"))
        self.assertTrue(text.endswith("**Traces:** FR-20\n"))
        self.assertEqual(text.count("Fix QA findings"), 1)
        again, out, _ = self.report("--append", str(epics))
        self.assertEqual(
            (again, self.summary(out)["fix_story"]), (0, "already present")
        )
        self.assertEqual(epics.read_text("utf-8"), text)
        self.assertIn("### Story 2.3: Fix QA findings 1", out)
        self.assertNotIn("Story 2.4", out)

    def test_present_lines_without_a_heading_use_the_whole_text(self) -> None:
        self.ledgers(runtime=FAILING)
        self.report("--append", str(self.epics()))
        block = (self.root / "epics.md").read_text("utf-8").split("\n### Story 2.3")[1]
        bare = "\n".join(x for x in block.splitlines() if x.startswith("- **Given"))
        epics = self.epics(EPICS + bare)
        _, out, _ = self.report("--epics", str(epics))
        self.assertIn("### Story 2.2: Fix QA findings 1", out)

    def test_epics_and_append_exclude_each_other(self) -> None:
        self.ledgers(runtime=FAILING)
        epics = self.epics()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.report("--epics", str(epics), "--append", str(epics))

    def test_pulumi_row_state_is_the_recorded_one(self) -> None:
        verdict = qa_gates.verdict_of(
            {"G7-pulumi": qa_gates.make_row("G7-pulumi", "failed", "")},
            result_record.Context(profile=None, paths=None, contract={}),
        )
        rows = {"G1": qa_gates.make_row("G1", "passed")}
        qa_gates.verdict_of(rows, result_record.Context(None, None, {}))
        self.assertEqual(list(rows), ["G1"])
        self.assertIn("recorded `failed`", qa_gates.fix_lines(verdict, [])[-1])

    def test_other_rows_give_a_second_block_with_the_next_numbers(self) -> None:
        epics = self.epics()
        self.ledgers(runtime=FAILING)
        self.report("--append", str(epics))
        self.ledgers(static={"G5": ("failed", "")})
        self.report("--append", str(epics))
        text = epics.read_text("utf-8")
        self.assertIn("### Story 2.4: Fix QA findings 2", text)

    def test_a_pass_appends_nothing(self) -> None:
        self.ledgers()
        epics = self.epics()
        code, out, _ = self.report("--append", str(epics))
        self.assertEqual(code, 0)
        self.assertEqual(self.summary(out)["fix_story"], "none")
        self.assertEqual(epics.read_text("utf-8"), EPICS)

    def test_report_without_append_only_prints(self) -> None:
        self.ledgers(runtime=FAILING)
        epics = self.epics()
        self.report("--epics", str(epics))
        self.assertEqual(epics.read_text("utf-8"), EPICS)

    def test_files_without_a_final_newline_or_blank_line_are_separated(self) -> None:
        self.ledgers(runtime=FAILING)
        for ending, gap in (("", "\n\n"), ("\n", "\n"), ("\n\n", "")):
            epics = self.epics("### Story 3.1: A" + ending)
            self.report("--append", str(epics))
            text = epics.read_text("utf-8")
            self.assertTrue(
                text.startswith("### Story 3.1: A" + ending + gap + "### Story 3.2:")
            )

    def test_missing_directory_and_unwritable_files_exit_2_untouched(self) -> None:
        self.ledgers(runtime=FAILING)
        code, _, err = self.report("--append", str(self.root / "nope.md"))
        self.assertEqual(code, 2)
        self.assertIn("nope.md", err)
        code, _, _ = self.report("--append", str(self.root))
        self.assertEqual(code, 2)
        epics = self.epics()
        real = Path.open

        def refuse(path, mode="r", *args, **kwargs):
            if mode.startswith("a"):
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, mode, *args, **kwargs)

        with unittest.mock.patch.object(Path, "open", refuse):
            code, _, err = self.report("--append", str(epics))
        self.assertEqual(code, 2)
        self.assertIn("Permission denied", err)
        self.assertEqual(epics.read_text("utf-8"), EPICS)

    def test_a_pass_with_a_missing_file_still_exits_2(self) -> None:
        self.ledgers()
        self.assertEqual(self.report("--append", str(self.root / "none.md"))[0], 2)

    def test_a_file_without_story_headings_exits_2_untouched(self) -> None:
        self.ledgers(runtime=FAILING)
        epics = self.epics("# Nothing here\n")
        code, _, err = self.report("--append", str(epics))
        self.assertEqual(code, 2)
        self.assertIn("no '### Story", err)
        self.assertEqual(epics.read_text("utf-8"), "# Nothing here\n")


class ReportEntrypointTests(ReportCase):
    def test_script_runs_as_a_program(self) -> None:
        self.ledgers()
        done = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "report", "--repo", str(self.root)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout.splitlines()[-1])["verdict"], "PASS")


HOST_PATHS = ["pulumi/clusters/cloud-init/user-data.yaml"]
HOST_FLAGS_GOOD = """\
secrets-encryption: true
disable:
  - servicelb
  - traefik
etcd-s3: true
etcd-s3-bucket: "example-bucket"
etcd-snapshot-schedule-cron: "0 */6 * * *"
"""
HOST_NFT_GOOD = """\
table inet filter {
  set peers {
    type ipv4_addr
    elements = { 10.8.0.2, 10.8.0.3 }
  }
  chain input {
    type filter hook input priority 0; policy drop;
    iif "lo" accept
    ct state established,related accept
    ip saddr @peers udp dport 51820 accept
    ip saddr { 10.8.0.2, 10.8.0.3 } tcp dport 22 accept
    counter drop
  }
}
"""
HOST_NFT_OPEN_SSH = HOST_NFT_GOOD.replace(
    "ip saddr { 10.8.0.2, 10.8.0.3 } tcp dport 22 accept", "tcp dport 22 accept"
)
HOST_PLUGINS = ("host_check", "cost_check")


class HostCase(Case):
    """Static runs whose host and cost lints are the real ones."""

    def adapters(self) -> qa_gates.Adapters:
        def plugin(name: str, argv: list[str]) -> qa_gates.ExecResult:
            if name in HOST_PLUGINS:
                self.plugin.calls.append((name, argv))
                return qa_gates.run_plugin(name, argv)
            return self.plugin(name, argv)

        return qa_gates.Adapters(self.make.factory, plugin, self.fetch, self.gh)

    def setUp(self) -> None:
        super().setUp()
        self.rendered: list[tuple[str, str]] = []
        original = self.make.factory

        def factory(root: Path, profile: Path, timeout: int):
            run = original(root, profile, timeout)

            def render(key: str) -> qa_gates.ExecResult:
                if key == "host_static":
                    self.write_host(self.rendered)
                return run(key)

            return render

        self.make.factory = factory  # type: ignore[method-assign]

    def write_host(self, files: list[tuple[str, str]]) -> None:
        directory = self.root / qa_gates.HOST_DIR
        directory.mkdir(parents=True, exist_ok=True)
        for name, text in files:
            (directory / name).write_text(text, encoding="utf-8")

    def render_host(
        self, flags: str | None = HOST_FLAGS_GOOD, *rules: tuple[str, str]
    ) -> None:
        """Stage what the fake ``make.host_static`` renders."""
        files = [] if flags is None else [(qa_gates.HOST_FLAGS, flags)]
        files.extend(rules or (("rules.nft", HOST_NFT_GOOD),))
        self.rendered = files
        self.write_host(files)

    def run_host(self, *extra: str) -> tuple[int, dict, str]:
        return self.run_static(*extra, paths=HOST_PATHS)

    def host_calls(self) -> list[str]:
        return [c for c in self.plugin.commands() if c.startswith("host_check")]

    def details(self, report: dict, step: str) -> str:
        return " ".join(f["detail"] for f in report["findings"] if f["step"] == step)


class HostRowTests(HostCase):
    def test_row_order_is_pinned(self) -> None:
        self.assertEqual(
            qa_gates.STATIC_ROWS,
            (*qa_gates.STATIC_GATES[:7], "G7-pulumi", "G7-host", "G8", "cost"),
        )
        self.assertEqual(qa_gates.SUB_ROWS, ("G7-pulumi", "G7-host"))

    def test_shipped_host_globs_are_those_of_four_components(self) -> None:
        patterns = qa_gates._host_patterns(None)
        self.assertTrue(any(p.fullmatch(HOST_PATHS[0]) for p in patterns))
        self.assertFalse(any(p.fullmatch(CHART[0]) for p in patterns))

    def test_a_host_change_runs_the_target_and_the_offline_checks(self) -> None:
        self.render_host()
        code, report, _ = self.run_host()
        self.assertEqual(code, 0, report)
        self.assertEqual(self.make.calls, [*MAKE_ORDER, "host_static"])
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G7-host"], ("passed", ""))
        self.assertEqual(outcomes["G7"], ("passed", ""))
        self.assertEqual(outcomes["G7-pulumi"], ("not run", "no hosting layer"))
        host = [c for c in self.plugin.commands() if c.startswith("host_check")]
        self.assertEqual(host, ["host_check flags", "host_check nft"])

    def test_a_change_outside_the_host_globs_is_decided_by_conftest(self) -> None:
        code, report, _ = self.run_static(paths=CHART)
        self.assertEqual(code, 0)
        self.assertNotIn("host_static", self.make.calls)
        self.assertEqual(
            self.outcomes(report)["G7-host"], ("not run", "no hosting layer")
        )
        self.assertEqual(report["findings"], [])

    def test_a_service_repository_without_a_change_list_has_no_host_layer(self) -> None:
        self.edit_profile('hosting_globs: ["infra/hosting/**"]', "hosting_globs: []")
        argv = ["static", "--repo", str(self.root)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            qa_gates.main(argv, self.adapters())
        report = json.loads(out.getvalue())
        self.assertNotIn("host_static", self.make.calls)
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G7"], ("passed", ""))
        self.assertEqual(outcomes["G7-host"], ("not run", "no hosting layer"))

    def test_a_host_template_in_the_repository_makes_the_layer_touched(self) -> None:
        template = self.root / "pulumi" / "clusters" / "k3s" / "flags.yaml"
        template.parent.mkdir(parents=True)
        template.write_text("x: 1\n", encoding="utf-8")
        skipped = self.root / "node_modules" / "pulumi" / "clusters" / "k3s" / "a.yaml"
        skipped.parent.mkdir(parents=True)
        skipped.write_text("x: 1\n", encoding="utf-8")
        self.render_host()
        argv = ["static", "--repo", str(self.root), "--sha", SHA]
        with contextlib.redirect_stdout(io.StringIO()):
            qa_gates.main(argv, self.adapters())
        self.assertIn("host_static", self.make.calls)

    def test_a_mapped_host_target_makes_the_layer_touched(self) -> None:
        self.edit_profile(
            "  helm_lint: helm-lint\n",
            "  helm_lint: helm-lint\n  host_static: host-static\n",
        )
        self.render_host()
        argv = ["static", "--repo", str(self.root), "--sha", SHA]
        with contextlib.redirect_stdout(io.StringIO()):
            code = qa_gates.main(argv, self.adapters())
        self.assertEqual(code, 1)
        self.assertIn("host_static", self.make.calls)
        self.assertIn("pulumi_validate", self.make.calls)

    def test_a_stale_render_is_cleared_before_the_target_runs(self) -> None:
        self.render_host()
        self.rendered = []
        self.make.answers["host_static"] = failed("boom", 1)
        code, report, _ = self.run_host()
        self.assertEqual(code, 1)
        self.assertEqual(self.outcomes(report)["G7-host"], ("failed", ""))
        self.assertEqual(self.host_calls(), [])
        self.assertIn(qa_gates.HOST_FLAGS, self.details(report, "host render"))

    def test_each_flag_fault_is_a_named_failure(self) -> None:
        faults = {
            "servicelb-not-disabled": ("  - servicelb\n", ""),
            "secrets-encryption-off": ("secrets-encryption: true\n", ""),
            "etcd-s3-missing": ("etcd-s3: true\n", ""),
        }
        for name, (old, new) in faults.items():
            with self.subTest(name):
                self.setUp()
                self.render_host(HOST_FLAGS_GOOD.replace(old, new))
                code, report, _ = self.run_host()
                outcomes = self.outcomes(report)
                self.assertEqual((code, outcomes["G7-host"]), (1, ("failed", "")))
                self.assertEqual(outcomes["G7"], ("failed", ""))
                self.assertEqual(report["status"], "FAILED")
                self.assertIn(f"finding {name}", self.details(report, "host flags"))

    def test_an_open_ssh_port_is_a_named_failure(self) -> None:
        self.render_host(HOST_FLAGS_GOOD, ("rules.nft", HOST_NFT_OPEN_SSH))
        code, report, _ = self.run_host()
        self.assertEqual(self.outcomes(report)["G7-host"], ("failed", ""))
        self.assertEqual(code, 1)
        text = self.details(report, "host nft rules.nft")
        self.assertIn("SSH", text)

    def test_every_rule_file_is_checked(self) -> None:
        self.render_host(
            HOST_FLAGS_GOOD, ("a.nft", HOST_NFT_GOOD), ("b.nft", HOST_NFT_OPEN_SSH)
        )
        _, report, _ = self.run_host()
        steps = {f["step"] for f in report["findings"]}
        self.assertEqual(steps, {"host nft b.nft"})

    def test_a_tool_error_of_the_target_is_named_and_the_checks_still_run(self) -> None:
        for text in (
            "nft: syntax error, unexpected end of file",
            "cloud-init schema: 1",
        ):
            with self.subTest(text):
                self.setUp()
                self.render_host(HOST_FLAGS_GOOD.replace("etcd-s3: true\n", ""))
                self.make.answers["host_static"] = failed(text, 1)
                _, report, _ = self.run_host()
                self.assertEqual(self.outcomes(report)["G7-host"], ("failed", ""))
                self.assertIn(text, self.details(report, "make.host_static"))
                self.assertIn("etcd-s3-missing", self.details(report, "host flags"))

    def test_a_null_mapping_is_capability_absent_and_escalates(self) -> None:
        self.make.answers["host_static"] = with_status("CAPABILITY_ABSENT")
        code, report, _ = self.run_host()
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G7-host"], ("not run", "capability absent"))
        self.assertEqual(outcomes["G7"], ("not run", "capability absent"))
        self.assertEqual((code, report["status"]), (1, "ESCALATED"))
        self.assertEqual(self.host_calls(), [])

    def test_a_missing_tool_is_not_run_tool_missing(self) -> None:
        self.render_host()
        self.make.answers["host_static"] = failed("make: *** Error 127", 127)
        code, report, _ = self.run_host()
        self.assertEqual(self.outcomes(report)["G7-host"], ("not run", "tool missing"))
        self.assertEqual((code, report["status"]), (1, "ESCALATED"))
        self.assertEqual(self.host_calls(), [])

    def test_a_missing_render_is_unsupported_input(self) -> None:
        for flags, rules in ((None, ()), (HOST_FLAGS_GOOD, None)):
            with self.subTest(flags=flags is None):
                self.setUp()
                directory = self.root / qa_gates.HOST_DIR
                directory.mkdir(parents=True)
                if flags:
                    (directory / qa_gates.HOST_FLAGS).write_text(flags, "utf-8")
                if rules is not None:
                    (directory / "rules.nft").write_text(HOST_NFT_GOOD, "utf-8")
                code, report, _ = self.run_host()
                self.assertEqual(
                    self.outcomes(report)["G7-host"], ("not run", "unsupported input")
                )
                self.assertEqual((code, report["status"]), (1, "ESCALATED"))

    def test_a_failed_make_target_with_no_render_is_a_named_failure(self) -> None:
        self.make.answers["host_static"] = failed("cloud-init: schema error", 1)
        code, report, _ = self.run_host()
        self.assertEqual(self.outcomes(report)["G7-host"], ("failed", ""))
        self.assertEqual((code, report["status"]), (1, "FAILED"))
        self.assertIn("host render", {f["step"] for f in report["findings"]})

    def test_an_unreadable_catalog_is_a_usage_error(self) -> None:
        bad = self.root / "catalog.yml"
        bad.write_text("components: 3\n", encoding="utf-8")
        code, _, err = self.run_host("--catalog", str(bad))
        self.assertEqual(code, 2)
        self.assertIn("cannot read the component catalog", err)
        code, _, err = self.run_host("--catalog", str(self.root / "none.yml"))
        self.assertEqual(code, 2)

    def test_host_and_pulumi_layers_can_both_be_touched(self) -> None:
        self.render_host()
        code, report, _ = self.run_static("--sha", SHA, paths=[*HOSTING, *HOST_PATHS])
        outcomes = self.outcomes(report)
        self.assertEqual(outcomes["G7-host"], ("passed", ""))
        self.assertEqual(outcomes["G7-pulumi"], ("passed", ""))
        self.assertEqual(code, 0, report)

    def test_the_deploy_scope_has_no_host_or_cost_row(self) -> None:
        body = self.root / "body.md"
        body.write_text("x\n", encoding="utf-8")
        diff = self.root / "d.diff"
        diff.write_text("", encoding="utf-8")
        _, report, _ = self.run_static(
            *("--scope", "deploy", "--author", "dev", "--diff", str(diff)),
            *("--body", str(body)),
        )
        self.assertEqual(
            [r["name"] for r in report["rows"]], ["G1", "G2", "G3", "G4", "G8"]
        )


def families(directory: str = "schemas") -> str:
    entries = []
    for name in (
        "rollouts gateway-api servicemonitor prometheusrule clusterimagepolicy "
        "cloudnativepg sealedsecret argo-cd cert-manager system-upgrade-controller "
        "victoria-metrics-operator perses"
    ).split():
        entries.append(
            f"    - {{name: {name}, group: {name}.example.io, kinds: [Kind],"
            f" schema_dir: {directory}/{name}, date: 2026-12-01}}"
        )
    return "  crd_families:\n" + "\n".join(entries) + "\n"


class SchemaFamilyTests(Case):
    def setUp(self) -> None:
        super().setUp()
        self.seen: list[str | None] = []
        answers = self.make
        original = answers.factory

        def factory(root: Path, profile: Path, timeout: int):
            run = original(root, profile, timeout)

            def spy(key: str) -> qa_gates.ExecResult:
                if key == "kubeconform":
                    self.seen.append(os.environ.get(qa_gates.SCHEMA_ENV))
                return run(key)

            return spy

        self.make.factory = factory  # type: ignore[method-assign]

    def with_families(self, create: bool = True) -> list[str]:
        self.edit_profile(
            "  max_policy_failures: 0\n", "  max_policy_failures: 0\n" + families()
        )
        names = [
            f"schemas/{n}"
            for n in re.findall(r"schema_dir: schemas/(\S+),", families())
        ]
        if create:
            for name in names:
                (self.root / name).mkdir(parents=True)
        return names

    def test_the_pinned_schema_dirs_reach_kubeconform(self) -> None:
        names = self.with_families()
        code, report, _ = self.run_static()
        self.assertEqual(code, 0, report)
        self.assertEqual(self.seen, [",".join(names)])
        self.assertNotIn(qa_gates.SCHEMA_ENV, os.environ)

    def test_a_repeated_schema_dir_is_passed_once(self) -> None:
        self.with_families()
        self.edit_profile("schemas/perses,", "schemas/rollouts,")
        _, _, _ = self.run_static()
        self.assertEqual(self.seen[0].count("schemas/rollouts"), 1)

    def test_a_missing_schema_dir_is_unsupported_input_and_never_passes(self) -> None:
        self.with_families(create=False)
        code, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["G2"], ("not run", "unsupported input"))
        self.assertEqual((code, report["status"]), (1, "ESCALATED"))
        self.assertEqual(self.seen, [])
        self.assertNotIn("kubeconform", self.make.calls)

    def test_a_profile_without_families_runs_the_plain_target(self) -> None:
        self.run_static()
        self.assertEqual(self.seen, [None])

    def test_a_variable_that_was_set_is_restored(self) -> None:
        self.with_families()
        with unittest.mock.patch.dict(os.environ, {qa_gates.SCHEMA_ENV: "keep"}):
            self.run_static()
            self.assertEqual(os.environ[qa_gates.SCHEMA_ENV], "keep")


COST_BLOCK = """\
cost:
  cap_usd_incl_vat: 125
  vat_percent: 20
  scenario: worst
  price_table:
    server_price_eur: 15.5
    second_region_fee_eur: 5
    usd_per_eur: 1.3
"""


def node_sizes(count: int, **over: int) -> str:
    lines = [f"main_nodes: {count}", "nodes:"]
    for index in range(count):
        figures = {
            "name": f"n{index}",
            "memory_gb": 24,
            "cpu": 8,
            "memory_requests_gb": 8,
            "cpu_requests": 3,
            "disk_gb": 100,
            "disk_used_gb": 50,
            **(over if index == 0 else {}),
        }
        lines.append("  - {" + ", ".join(f"{k}: {v}" for k, v in figures.items()) + "}")
    return "\n".join(lines) + "\n"


class CostRowTests(HostCase):
    def setUp(self) -> None:
        super().setUp()
        text = (self.root / ".claude" / "devops-sdlc.yml").read_text("utf-8")
        self.profile(text + COST_BLOCK)

    def sizes(self, text: str) -> str:
        target = self.root / "sizes.yaml"
        target.write_text(text, encoding="utf-8")
        return str(target)

    def test_without_a_sizing_file_the_cap_check_still_runs(self) -> None:
        code, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["cost"], ("passed", ""))
        self.assertEqual((code, report["status"], report["findings"]), (0, "PASS", []))
        calls = [c for c in self.plugin.commands() if c.startswith("cost_check")]
        self.assertEqual(calls, ["cost_check money"])

    def test_a_profile_without_a_cost_block_is_not_applicable_and_allowed(self) -> None:
        text = (self.root / ".claude" / "devops-sdlc.yml").read_text("utf-8")
        self.profile(text.replace(COST_BLOCK, ""))
        code, report, _ = self.run_static()
        self.assertEqual(self.outcomes(report)["cost"], ("not run", "not applicable"))
        self.assertEqual((code, report["status"], report["findings"]), (0, "PASS", []))

    def test_sizes_without_a_cost_block_run_the_capacity_check_alone(self) -> None:
        text = (self.root / ".claude" / "devops-sdlc.yml").read_text("utf-8")
        self.profile(text.replace(COST_BLOCK, ""))
        code, report, _ = self.run_static("--sizes", self.sizes(node_sizes(3)))
        calls = [c for c in self.plugin.commands() if c.startswith("cost_check")]
        self.assertEqual(calls, ["cost_check capacity"])
        self.assertEqual(self.outcomes(report)["cost"][0], "passed", report)

    def test_a_plan_within_the_cap_and_the_limits_passes(self) -> None:
        code, report, _ = self.run_static("--sizes", self.sizes(node_sizes(3)))
        self.assertEqual(code, 0, report)
        self.assertEqual(self.outcomes(report)["cost"], ("passed", ""))
        calls = [c for c in self.plugin.commands() if c.startswith("cost_check")]
        self.assertEqual(calls, ["cost_check money", "cost_check capacity"])

    def test_a_fourth_server_is_above_the_cap_and_fails(self) -> None:
        code, report, _ = self.run_static("--sizes", self.sizes(node_sizes(4)))
        self.assertEqual((code, report["status"]), (1, "FAILED"))
        self.assertEqual(self.outcomes(report)["cost"], ("failed", ""))
        self.assertIn("cost money", {f["step"] for f in report["findings"]})

    def test_a_node_above_a_capacity_limit_fails(self) -> None:
        sizes = self.sizes(node_sizes(3, disk_used_gb=90))
        code, report, _ = self.run_static("--sizes", sizes)
        self.assertEqual(self.outcomes(report)["cost"], ("failed", ""))
        self.assertEqual(code, 1)
        steps = {f["step"] for f in report["findings"]}
        self.assertEqual(steps, {"cost capacity"})

    def test_a_sizing_file_without_nodes_cannot_pass(self) -> None:
        code, report, _ = self.run_static("--sizes", self.sizes("main_nodes: 3\n"))
        self.assertEqual(
            self.outcomes(report)["cost"], ("not run", "unsupported input")
        )
        self.assertEqual((code, report["status"]), (1, "ESCALATED"))


class AllowedNotRunTests(Case):
    def test_only_the_two_exempt_rows_are_allowed(self) -> None:
        allowed = qa_gates._allowed_not_run
        self.assertTrue(allowed("G7-host", "no hosting layer"))
        self.assertTrue(allowed("G7-pulumi", "no hosting layer"))
        self.assertTrue(allowed("cost", "not applicable"))
        self.assertFalse(allowed("G7-host", "capability absent"))
        self.assertFalse(allowed("G7", "no hosting layer"))
        self.assertFalse(allowed("cost", "timeout"))

    def test_the_verdict_accepts_them_and_keeps_the_sub_row_out_of_the_table(
        self,
    ) -> None:
        rows = {n: qa_gates.make_row(n, "passed") for n in qa_gates.EXPECTED_ROWS}
        rows["G7-host"] = qa_gates.make_row("G7-host", "not run", "no hosting layer")
        rows["cost"] = qa_gates.make_row("cost", "not run", "not applicable")
        context = result_record.Context(None, None, {})
        verdict = qa_gates.verdict_of(rows, context)
        self.assertEqual(verdict.status, "PASS")
        names = [row["name"] for row in verdict.rows]
        self.assertNotIn("G7-host", names)
        self.assertEqual(names[-1], "cost")
        rows["G7-host"] = qa_gates.make_row("G7-host", "not run", "capability absent")
        verdict = qa_gates.verdict_of(rows, context)
        self.assertEqual(verdict.status, "ESCALATED")
        self.assertIn("G7-host", verdict.open_rows)


def proof_report(
    gate: str,
    outcome: str = "passed",
    reason: str = "",
    code: int = 0,
    extra: list[dict[str, str]] | None = None,
) -> qa_gates.ExecResult:
    """What a proof script prints: summary lines, then its JSON report."""
    row = {"name": gate, "outcome": outcome, "reason": reason}
    report = {"rows": [*(extra or []), row], "lines": [f"{gate}: {outcome}"]}
    return qa_gates.ExecResult(code, f"{gate}: {outcome}\n{json.dumps(report)}\n", "")


class FakeProof:
    """Fake proof modules: records every call and answers per module and command."""

    def __init__(
        self, answers: dict[str, qa_gates.ExecResult | Exception] | None = None
    ) -> None:
        self.answers = answers or {}
        self.calls: list[tuple[str, list[str]]] = []

    def __call__(self, name: str, argv: list[str]) -> qa_gates.ExecResult:
        self.calls.append((name, argv))
        key = f"{name}:{argv[0]}"
        if key in self.answers:
            answer = self.answers[key]
            if isinstance(answer, Exception):
                raise answer
            return answer
        gate = {
            "addon_proof:run": "R5",
            "addon_proof:cluster": "R5-cluster",
            "datatier_proof:run": "R6",
            "pipeline_proof:run": "R7",
        }.get(key, "DE")
        return proof_report(gate)

    @property
    def order(self) -> list[str]:
        return [f"{name}:{argv[0]}" for name, argv in self.calls]


ALL_GATES = ["G7-host", "R5", "R5-cluster", "R6", "R7", "DE"]
PASSED_HOST = {"rows": [{"name": "G7-host", "outcome": "passed", "reason": ""}]}


class ConditionalTests(Case):
    def setUp(self) -> None:
        super().setUp()
        self.proof = FakeProof()
        self.seconds = 1.0
        self.ticks = 0.0

    def clock(self) -> float:
        value = self.ticks
        self.ticks += self.seconds
        return value

    def adapters(self) -> qa_gates.Adapters:
        return qa_gates.Adapters(
            self.make.factory,
            self.plugin,
            self.fetch,
            self.gh,
            clock=self.clock,
            proof=self.proof,
        )

    def selection(self, *gates: str, ids: tuple[str, ...] = ("C-05", "C-29")) -> str:
        items = [{"id": ids[0], "proof": list(gates[:3])}]
        items.append({"id": ids[1], "proof": list(gates[2:] + ("R1",))})
        target = self.root / "selection.json"
        target.write_text(json.dumps({"components": items}), encoding="utf-8")
        return str(target)

    def ledger(self, document: dict | None) -> str:
        target = self.root / "static.json"
        target.write_text(json.dumps(document or PASSED_HOST), encoding="utf-8")
        return str(target)

    def conditional(self, selection: str, *extra: str) -> tuple[int, dict, str]:
        argv = ["conditional", "--repo", str(self.root), "--selection", selection]
        argv += ["--allow-network"]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = qa_gates.main([*argv, *extra], self.adapters())
        text = out.getvalue()
        body = text[text.index("{") :] if "{" in text else ""
        return code, json.loads(body) if body else {}, err.getvalue()

    def full(self, *extra: str) -> tuple[int, dict, str]:
        selection = self.selection(*ALL_GATES)
        args = ["--static-ledger", self.ledger(None), "--diff", "a..b"]
        args += ["--records", "recs", "--cluster", "test", "--phase", "P2"]
        args += ["--now", "2026-12-12T00:00:00Z"]
        return self.conditional(selection, *args, *extra)

    def test_conditional_refuses_without_the_network_flag(self) -> None:
        selection = self.selection(*ALL_GATES)
        argv = ["conditional", "--repo", str(self.root), "--selection", selection]
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = qa_gates.main(argv, self.adapters())
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err.getvalue())
        self.assertEqual(self.proof.calls, [])

    def test_every_proof_call_carries_the_network_flag(self) -> None:
        self.full()
        runs = [argv for name, argv in self.proof.calls if name != "drill_evidence"]
        self.assertGreater(len(runs), 0)
        for argv in runs:
            self.assertIn("--allow-network", argv)

    def test_runtime_refuses_without_the_network_flag(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = qa_gates.main(["runtime", "--repo", str(self.root)], self.adapters())
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err.getvalue())

    def test_the_new_reason_is_part_of_the_closed_set(self) -> None:
        self.assertIn("drill evidence missing", qa_gates.REASONS)
        self.assertEqual(qa_gates.CONDITIONAL_ORDER, tuple(ALL_GATES))
        self.assertIs(qa_gates.default_adapters().proof, qa_gates.run_proof)

    def test_the_selected_rows_run_in_the_fixed_order_and_pass(self) -> None:
        code, report, _ = self.full()
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual([r["name"] for r in report["rows"]], ALL_GATES)
        self.assertEqual(
            self.proof.order,
            [
                "addon_proof:run",
                "addon_proof:cluster",
                "datatier_proof:run",
                "pipeline_proof:run",
                "drill_evidence:check",
            ],
        )
        self.assertEqual(report["selected"]["R5-cluster"], ["C-05", "C-29"])
        self.assertEqual(report["lines"][0], "G7-host: passed")
        self.assertTrue(
            (self.root / qa_gates.LEDGER_DIR / "conditional.json").is_file()
        )

    def test_only_the_proofs_that_the_selection_lists_are_required(self) -> None:
        selection = self.selection("R6", "R7", "R6", ids=("C-30", "C-31"))
        code, report, _ = self.conditional(selection)
        self.assertEqual(code, 0)
        self.assertEqual([r["name"] for r in report["rows"]], ["R6", "R7"])
        self.assertEqual(self.proof.order, ["datatier_proof:run", "pipeline_proof:run"])

    def test_a_drill_entry_with_its_name_requires_the_de_row(self) -> None:
        items = [
            {"id": "C-03", "proof": ["DE full-rebuild", "DE state-export-restore"]},
            {"id": "C-29", "proof": ["DE pitr-restore", "G2", "R6", "  "]},
        ]
        target = self.root / "real.json"
        target.write_text(json.dumps({"components": items}), encoding="utf-8")
        code, report, _ = self.conditional(str(target))
        self.assertEqual(code, 3)
        self.assertEqual([r["name"] for r in report["rows"]], ["R6", "DE"])
        self.assertEqual(report["selected"]["DE"], ["C-03", "C-29"])
        self.assertEqual(
            self.outcomes(report)["DE"], ("not run", "drill evidence missing")
        )
        self.assertEqual(report["escalations"][0]["owner"], "maintainer")

    def test_the_selection_of_the_real_catalog_requires_the_de_row(self) -> None:
        import component_catalog

        changes = self.root / "none.txt"
        changes.write_text("", encoding="utf-8")
        out = io.StringIO()
        argv = ["select", "--changes", str(changes), "--hints", "C-29,C-03,C-25"]
        with contextlib.redirect_stdout(out):
            component_catalog.main([*argv, "--root", str(self.root)])
        target = self.root / "catalog.json"
        target.write_text(out.getvalue(), encoding="utf-8")
        code, report, _ = self.conditional(str(target))
        self.assertEqual(code, 3)
        names = [r["name"] for r in report["rows"]]
        self.assertEqual(names, ["R5", "R6", "R7", "DE"])
        self.assertEqual(report["selected"]["DE"], ["C-03", "C-29"])

    def test_a_proof_that_raises_is_a_failed_row_with_its_detail(self) -> None:
        self.proof.answers = {"datatier_proof:run": OSError("disk")}
        selection = self.selection("R6", "R7", "R7", ids=("C-30", "C-31"))
        code, report, _ = self.conditional(selection)
        self.assertEqual(code, 1)
        self.assertEqual(self.outcomes(report)["R6"], ("failed", ""))
        self.assertEqual(self.outcomes(report)["R7"], ("passed", ""))
        self.assertEqual(report["details"]["R6"], "the proof raised OSError")
        self.assertTrue(
            (self.root / qa_gates.LEDGER_DIR / "conditional.json").is_file()
        )

    def test_a_selection_without_a_conditional_proof_requires_nothing(self) -> None:
        target = self.root / "none.json"
        target.write_text('{"components": []}', encoding="utf-8")
        code, report, _ = self.conditional(str(target))
        self.assertEqual((code, report["rows"], self.proof.calls), (0, [], []))
        self.assertNotIn("budget", report["details"])

    def test_the_profile_decides_which_listed_gates_are_conditional(self) -> None:
        self.edit_profile(
            "  required_gates:",
            "  conditional_gates: [G7-host, R5, R5-cluster, R6, R7, DE, X1]\n"
            "  max_qa_minutes: 100\n  required_gates:",
        )
        selection = self.selection("X1", "R6", "R6")
        code, report, _ = self.conditional(selection)
        self.assertEqual(code, 3)
        self.assertEqual([r["name"] for r in report["rows"]], ["R6", "X1"])
        self.assertEqual(self.outcomes(report)["X1"], ("not run", "capability absent"))
        self.assertEqual(report["budget"]["limit_seconds"], 6000)

    def test_the_proof_arguments_carry_the_inputs(self) -> None:
        code, report, _ = self.full("--mode", "image", "--run", "r1")
        calls = dict(((n, a[0]), a) for n, a in self.proof.calls)
        addon = calls[("addon_proof", "run")]
        self.assertEqual(addon[addon.index("--diff") + 1], "a..b")
        self.assertIn("--static-ledger", addon)
        self.assertEqual(addon[addon.index("--run") + 1], "r1")
        cluster = calls[("addon_proof", "cluster")]
        self.assertEqual(cluster[cluster.index("--mode") + 1], "image")
        drill = calls[("drill_evidence", "check")]
        self.assertEqual(
            drill[2:], ["recs", "test", "2026-12-12T00:00:00Z", "P2", "C-05,C-29"]
        )
        selection = self.selection("R5", "R5", "R5")
        self.proof.calls.clear()
        self.conditional(
            selection, "--base-versions", "b.yaml", "--head-versions", "h.yaml"
        )
        argv = self.proof.calls[0][1]
        self.assertEqual(argv[argv.index("--base-versions") + 1], "b.yaml")
        self.assertEqual(argv[argv.index("--head-versions") + 1], "h.yaml")
        self.assertNotIn("--static-ledger", argv)
        self.assertNotIn("--diff", argv)

    def test_a_failed_proof_fails_the_run_and_later_rows_still_run(self) -> None:
        self.proof.answers["datatier_proof:run"] = proof_report("R6", "failed")
        code, report, _ = self.full()
        self.assertEqual((code, report["status"]), (1, "FAILED"))
        self.assertEqual(self.outcomes(report)["R7"], ("passed", ""))

    def test_a_required_proof_that_does_not_run_escalates(self) -> None:
        reply = proof_report("R7", "not run", "no container engine", 3)
        self.proof.answers["pipeline_proof:run"] = reply
        code, report, _ = self.full()
        self.assertEqual((code, report["status"]), (3, "ESCALATED"))
        escalation = report["escalations"][0]
        self.assertEqual(escalation["row"], "R7")
        self.assertEqual(escalation["owner"], "agent")
        self.assertEqual(report["lines"][4], "R7: not run (no container engine)")

    def test_a_not_applicable_proof_is_listed_and_does_not_escalate(self) -> None:
        reply = proof_report("R6", "not run", "not applicable")
        self.proof.answers["datatier_proof:run"] = reply
        code, report, _ = self.full()
        self.assertEqual(code, 0)
        self.assertEqual(self.outcomes(report)["R6"], ("not run", "not applicable"))
        self.assertEqual(report["escalations"], [])

    def test_r5_with_no_add_on_is_not_applicable_and_does_not_fail(self) -> None:
        output = {
            "scope": "R5",
            "status": "PASS",
            "rows": [],
            "lines": [],
            "degrade_notes": ["R5 is not selected: no add-on is touched"],
        }
        self.proof.answers["addon_proof:run"] = qa_gates.ExecResult(
            0, json.dumps(output) + "\n", ""
        )
        code, report, _ = self.full()
        self.assertEqual(code, 0)
        self.assertEqual(self.outcomes(report)["R5"], ("not run", "not applicable"))
        self.assertIn("no add-on is touched", report["details"]["R5"])
        self.assertEqual(report["escalations"], [])

    def test_exit_zero_with_no_report_stays_failed(self) -> None:
        self.proof.answers["addon_proof:run"] = qa_gates.ExecResult(0, "ok\n", "")
        _, report, _ = self.full()
        self.assertEqual(self.outcomes(report)["R5"], ("failed", ""))

    def test_a_passing_report_without_rows_is_not_idle_for_other_gates(self) -> None:
        empty = {"status": "PASS", "rows": []}
        self.proof.answers["addon_proof:run"] = qa_gates.ExecResult(
            0, json.dumps({**empty, "status": "FAILED"}), ""
        )
        _, report, _ = self.full()
        self.assertEqual(self.outcomes(report)["R5"], ("failed", ""))
        row, _ = qa_gates.proof_row("G9", qa_gates.ExecResult(0, json.dumps(empty), ""))
        self.assertEqual(row["outcome"], "failed")

    def test_not_applicable_blocks_a_row_that_may_not_be_idle(self) -> None:
        self.assertTrue(qa_gates._idle_row("R6", "not applicable"))
        self.assertFalse(qa_gates._idle_row("X9", "not applicable"))
        self.assertFalse(qa_gates._idle_row("R6", "capability absent"))
        self.assertFalse(qa_gates._accepted_not_run("X9", "not run", "not applicable"))
        self.assertTrue(qa_gates._accepted_not_run("DE", "not run", "not applicable"))

    def test_the_static_ledger_of_the_run_is_the_default(self) -> None:
        directory = self.root / qa_gates.LEDGER_DIR
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "static-service.json").write_text(
            json.dumps(PASSED_HOST), encoding="utf-8"
        )
        selection = self.selection("G7-host", "G7-host", "G7-host")
        code, report, _ = self.conditional(selection)
        self.assertEqual((code, report["status"]), (0, "PASS"))
        self.assertEqual(self.outcomes(report)["G7-host"], ("passed", ""))

    def test_g7_host_is_read_from_the_static_ledger(self) -> None:
        selection = self.selection("G7-host", "G7-host", "G7-host")
        code, report, _ = self.conditional(selection)
        self.assertEqual(code, 3)
        row = self.outcomes(report)["G7-host"]
        self.assertEqual(row, ("not run", "upstream gate failed"))
        self.assertEqual(self.proof.calls, [])
        layer = {
            "rows": [
                {"name": "G7-host", "outcome": "not run", "reason": "no hosting layer"}
            ]
        }
        code, report, _ = self.conditional(
            selection, "--static-ledger", self.ledger(layer)
        )
        self.assertEqual(
            self.outcomes(report)["G7-host"], ("not run", "no hosting layer")
        )
        self.assertEqual((code, report["status"]), (0, "PASS"))
        self.assertEqual(report["escalations"], [])
        other = self.ledger({"rows": [{"name": "G1", "outcome": "passed"}]})
        code, report, _ = self.conditional(selection, "--static-ledger", other)
        self.assertEqual(self.outcomes(report)["G7-host"][1], "upstream gate failed")

    def test_de_without_a_record_is_drill_evidence_missing_for_the_maintainer(
        self,
    ) -> None:
        selection = self.selection("DE", "DE", "DE")
        code, report, _ = self.conditional(selection)
        self.assertEqual(code, 3)
        self.assertEqual(
            self.outcomes(report)["DE"], ("not run", "drill evidence missing")
        )
        escalation = report["escalations"][0]
        self.assertEqual(
            (escalation["row"], escalation["reason"], escalation["owner"]),
            ("DE", "drill evidence missing", "maintainer"),
        )
        self.assertEqual(self.proof.calls, [])

    def test_de_needs_its_cluster_date_and_phase(self) -> None:
        selection = self.selection("DE", "DE", "DE")
        code, report, _ = self.conditional(selection, "--records", "recs")
        self.assertEqual(code, 3)
        self.assertEqual(self.outcomes(report)["DE"], ("not run", "unsupported input"))
        self.assertEqual(self.proof.calls, [])

    def test_de_rows_read_the_drill_evidence_output(self) -> None:
        missing = qa_gates.drill_evidence.MISSING
        cases = [
            (qa_gates.ExecResult(0, "DE a [x]: pass\n", ""), ("passed", "")),
            (
                qa_gates.ExecResult(0, "DE: not run (not applicable)\n", ""),
                ("not run", "not applicable"),
            ),
            (
                qa_gates.ExecResult(1, f"DE a [x]: {missing}\n", ""),
                ("not run", "drill evidence missing"),
            ),
            (
                qa_gates.ExecResult(1, f"DE a [x]: {missing}\nDE b [y]: failed\n", ""),
                ("failed", ""),
            ),
            (qa_gates.ExecResult(1, "", "ERROR: bad drill record: x"), ("failed", "")),
            (
                qa_gates.ExecResult(2, "", "ERROR: usage"),
                ("not run", "unsupported input"),
            ),
        ]
        for result, want in cases:
            with self.subTest(result=result):
                row, _ = qa_gates.drill_row(result)
                self.assertEqual((row["outcome"], row["reason"]), want)

    def test_proof_rows_without_a_report_follow_the_exit_code(self) -> None:
        cases = [
            (
                qa_gates.ExecResult(3, "R6: not run (timeout)\n", ""),
                ("not run", "timeout"),
            ),
            (
                qa_gates.ExecResult(3, "R6: not run (odd)\n", ""),
                ("not run", "unsupported input"),
            ),
            (qa_gates.ExecResult(3, "nothing\n", ""), ("not run", "unsupported input")),
            (qa_gates.ExecResult(2, "", "usage"), ("not run", "unsupported input")),
            (qa_gates.ExecResult(1, "", "boom"), ("failed", "")),
            (qa_gates.ExecResult(0, "{}\n", ""), ("failed", "")),
            (qa_gates.ExecResult(0, "{broken\n", ""), ("failed", "")),
        ]
        for result, want in cases:
            with self.subTest(result=result):
                row, _ = qa_gates.proof_row("R6", result)
                self.assertEqual((row["outcome"], row["reason"]), want)

    def test_a_proof_row_outside_the_vocabulary_fails_closed(self) -> None:
        reply = proof_report("R6", "not run", "because", 3)
        row, detail = qa_gates.proof_row("R6", reply)
        self.assertEqual((row["outcome"], row["reason"]), ("failed", ""))
        self.assertIn("malformed proof row", detail)

    def test_the_gate_row_is_picked_among_the_rows_of_a_report(self) -> None:
        extra = [{"name": "R5-cert-manager", "outcome": "failed", "reason": ""}, "x"]
        row, _ = qa_gates.proof_row("R5", proof_report("R5", extra=extra))
        self.assertEqual(row["outcome"], "passed")

    def test_two_runtime_rows_sum_up_against_max_qa_minutes(self) -> None:
        self.seconds = 4000.0
        selection = self.selection("R5", "R5-cluster", "R6", ids=("C-05", "C-29"))
        code, report, _ = self.conditional(selection)
        self.assertEqual(code, 3)
        self.assertEqual(
            [r["name"] for r in report["rows"]], ["R5", "R5-cluster", "R6", "budget"]
        )
        self.assertEqual(self.outcomes(report)["R6"], ("passed", ""))
        self.assertEqual(self.outcomes(report)["budget"], ("not run", "timeout"))
        self.assertEqual(report["budget"]["used_seconds"], 12000.0)
        self.assertEqual(report["budget"]["limit_seconds"], 9000)

    def test_a_row_reached_over_the_budget_is_not_started(self) -> None:
        self.seconds = 6000.0
        selection = self.selection("R5", "R5-cluster", "R6")
        code, report, _ = self.conditional(selection)
        self.assertEqual(self.proof.order, ["addon_proof:run", "addon_proof:cluster"])
        self.assertEqual(self.outcomes(report)["R6"], ("not run", "timeout"))
        self.assertEqual(report["status"], "ESCALATED")

    def test_a_sum_exactly_at_the_limit_is_within_the_budget(self) -> None:
        self.seconds = 4500.0
        selection = self.selection("R5", "R5-cluster", "R5-cluster")
        code, report, _ = self.conditional(selection)
        self.assertEqual((code, report["budget"]["used_seconds"]), (0, 9000.0))
        self.assertNotIn("budget", self.outcomes(report))

    def test_unusable_selections_and_run_ids_are_usage_errors(self) -> None:
        bad = self.root / "bad.json"
        for text in (
            "[]",
            '{"components": [{"id": "C-1"}]}',
            '{"components": [1]}',
            "x",
        ):
            bad.write_text(text, encoding="utf-8")
            with self.subTest(text=text):
                code, _, err = self.conditional(str(bad))
                self.assertEqual(code, 2)
                self.assertIn("error:", err)
        code, _, err = self.conditional(
            self.selection("R6", "R6", "R6"), "--run", "Bad_Run"
        )
        self.assertEqual(code, 2)
        self.assertIn("--run", err)

    def test_the_real_adapter_runs_a_proof_module_in_process(self) -> None:
        target = self.root / "empty.json"
        target.write_text('{"components": []}', encoding="utf-8")
        result = qa_gates.run_proof("addon_proof", ["plan", "--selection", str(target)])
        self.assertEqual(result.code, 0)
        self.assertEqual(json.loads(result.stdout), {"addons": []})

    def test_the_proof_module_is_chosen_by_a_literal_import(self) -> None:
        for name in (
            "addon_proof",
            "datatier_proof",
            "pipeline_proof",
            "drill_evidence",
        ):
            with self.subTest(module=name):
                self.assertIs(qa_gates.proof_main(name), sys.modules[name].main)
        with self.assertRaises(ValueError):
            qa_gates.proof_main("other_proof")


if __name__ == "__main__":
    unittest.main()
