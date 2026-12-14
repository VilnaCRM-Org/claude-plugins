"""Tests of the R7 pipeline proof (Story 8.19): alerts, Vector pipelines, readiness."""

from __future__ import annotations

import contextlib
import io
import json
import runpy
import shutil
import signal
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import addon_proof  # noqa: E402
import component_catalog  # noqa: E402
import devops  # noqa: E402
import pipeline_proof  # noqa: E402
import qa_gates  # noqa: E402
import validate_profile  # noqa: E402

VALID = PLUGIN / "tests" / "fixtures" / "profiles" / "valid.yml"
SCRIPT = PLUGIN / "scripts" / "pipeline_proof.py"
RULE = "platform/observability/rules/api-alerts.yml"
ROUTE = "platform/observability/alert-routes/pager.yml"
RETENTION = "platform/addons/victoria-logs/values.yaml"
PIPELINE = {
    "name": "app-logs",
    "events_in": 5,
    "json_parsed": True,
    "has_trace_id": True,
    "secret_forwarded": False,
    "archive_routed": True,
}
GOOD = {
    "unit": {"pin": "confirmed", "pipelines": [PIPELINE]},
    "alert": {
        "samples": 4,
        "rule": "HighErrorRate",
        "expected_receiver": "pager",
        "route_receiver": "pager",
        "received": True,
        "seconds": 45,
        "payload": {"alertname": "HighErrorRate", "service": "api", "env": "test"},
    },
}


def altered(name: str, **changes: object) -> dict:
    return {**GOOD[name], **changes}


def piped(**changes: object) -> dict:
    return altered("unit", pipelines=[{**PIPELINE, **changes}])


def record(status: str = "COMPLETED", stdout: str = "", stderr: str = "") -> str:
    code = 0 if status == "COMPLETED" else 1
    return json.dumps(
        {"status": status, "exit_code": code, "stdout": stdout, "stderr": stderr}
    )


class Fake:
    """A fake runner that replays recorded ``prove`` outputs and records its calls."""

    def __init__(self, outputs: dict[str, object] | None = None) -> None:
        self.outputs = {name: json.dumps(GOOD[name]) for name in GOOD}
        for name, value in (outputs or {}).items():
            self.outputs[name] = value if isinstance(value, str) else json.dumps(value)
        self.status: dict[tuple[str, str], str] = {}
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.hook = None

    def __call__(
        self, op: str, env: dict[str, str], timeout: int
    ) -> qa_gates.ExecResult:
        self.calls.append((op, dict(env)))
        if self.hook:
            self.hook(op, env)
        status = self.status.get((op, env["PIPELINE_PROOF"]), "COMPLETED")
        text = self.outputs.get(env["PIPELINE_PROOF"], "") if op == "prove" else ""
        return qa_gates.ExecResult(
            0 if status == "COMPLETED" else 1, record(status, text), ""
        )

    def ops(self) -> list[str]:
        return [op for op, _ in self.calls]


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def selection(*paths: str, ident: str = "C-25") -> dict:
    item: dict = {"id": ident, "proof": ["G2", "R7"], "paths": list(paths)}
    return {"components": [item]}


class ProofCase(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.engine = True
        self.left: list[list[str]] = []

    def leftovers(self, run: str) -> list[str]:
        return self.left.pop(0) if self.left else []

    def adapters(self, runner: Fake) -> addon_proof.Adapters:
        return addon_proof.Adapters(
            runner,
            engine=lambda: self.engine,
            leftovers=self.leftovers,
            foreign=lambda _run: [],
            clock=self.clock,
            sleep=self.clock.sleep,
        )

    def prove(
        self,
        runner: Fake,
        parts: list[str] | None = None,
        upstream: bool = False,
        unready: list[str] | None = None,
    ) -> pipeline_proof.PipelineProof:
        names = list(pipeline_proof.PARTS) if parts is None else parts
        proof = pipeline_proof.PipelineProof(
            "r1", self.adapters(runner), names, unready or []
        )
        pipeline_proof.run_proof(proof, upstream)
        return proof

    def report(self, runner: Fake, parts: list[str] | None = None) -> dict:
        return pipeline_proof.report_of(self.prove(runner, parts))

    def line(self, report: dict, name: str) -> str:
        return next(x for x in report["lines"] if x.startswith(f"R7-{name}:"))

    def failing(self, name: str, finding: str, record_: dict) -> dict:
        report = self.report(Fake({name: record_}), [name])
        self.assertEqual(report["status"], "FAILED")
        self.assertIn(finding, self.line(report, name))
        self.assertIn(finding, json.dumps(report["findings"]))
        return report


class GoodRunTests(ProofCase):
    def test_good_records_pass_and_the_cluster_is_deleted(self) -> None:
        runner = Fake()
        report = self.report(runner)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(
            report["lines"],
            ["R7: passed", "R7-unit: passed", "R7-alert: passed"],
        )
        self.assertEqual(runner.ops(), ["prove", "create", "prove", "delete", "delete"])
        env = runner.calls[2][1]
        self.assertEqual(env["QA_CLUSTER"], "qa-r1-r7")
        self.assertEqual(env["PIPELINE_STEP"], "prove")
        self.assertEqual(runner.calls[3][1]["QA_DOWN"], "cluster")
        self.assertEqual(runner.calls[4][1]["QA_DOWN"], "sweep")
        self.assertIn(pipeline_proof.PROMTOOL_NOTE, report["degrade_notes"])
        self.assertIn("vector test pin confirmed", report["degrade_notes"])

    def test_timing_of_exactly_120_seconds_passes_and_121_fails(self) -> None:
        for seconds, status in ((120, "PASS"), (121, "FAILED"), (120.5, "FAILED")):
            report = self.report(Fake({"alert": altered("alert", seconds=seconds)}))
            self.assertEqual(report["status"], status, seconds)
        self.assertEqual(pipeline_proof.WINDOW_SECONDS, 120)

    def test_the_budget_is_12_minutes(self) -> None:
        self.assertEqual(pipeline_proof.R7_BUDGET_MINUTES, 12)
        self.assertEqual(pipeline_proof.R7_BUDGET_SECONDS, 720)
        self.assertEqual(component_catalog.FIXED_MINUTES["R7"], 12)

    def test_promtool_stays_in_g6(self) -> None:
        self.assertEqual(qa_gates.MAKE_STEPS["G6"], ("promtool",))
        self.assertNotIn("promtool", pipeline_proof.MAKE_KEY)
        self.assertIn("G6", pipeline_proof.PROMTOOL_NOTE)


class FindingTests(ProofCase):
    def test_wrong_receiver_name_in_a_route(self) -> None:
        bad = altered("alert", route_receiver="slack", received=False, payload=None)
        report = self.failing("alert", "wrong-receiver", bad)
        self.assertIn("alert-not-received", self.line(report, "alert"))

    def test_pipeline_that_drops_trace_id(self) -> None:
        self.failing("unit", "trace-id-dropped:app-logs", piped(has_trace_id=False))

    def test_pipeline_that_forwards_a_secret_shaped_string(self) -> None:
        self.failing("unit", "secret-forwarded:app-logs", piped(secret_forwarded=True))

    def test_pipeline_that_does_not_parse_json_or_route_to_the_archive(self) -> None:
        self.failing("unit", "json-not-parsed:app-logs", piped(json_parsed=False))
        self.failing("unit", "archive-not-routed:app-logs", piped(archive_routed=False))

    def test_late_and_incomplete_payloads(self) -> None:
        self.failing("alert", "receiver-late", altered("alert", seconds=130))
        payload = {"alertname": "A", "service": "", "env": "test"}
        self.failing(
            "alert", "payload-missing:service", altered("alert", payload=payload)
        )

    def test_no_data_is_inconclusive_and_the_row_is_failed(self) -> None:
        cases = (
            ("unit", piped(events_in=0), "no-data:app-logs"),
            ("unit", altered("unit", pipelines=[]), "no-data"),
            ("alert", altered("alert", samples=0), "no-data"),
        )
        for name, data, finding in cases:
            report = self.report(Fake({name: data}), [name])
            self.assertEqual(report["status"], "FAILED", name)
            self.assertEqual(report["rows"][0]["outcome"], "failed")
            line = self.line(report, name)
            self.assertIn("inconclusive", line)
            self.assertIn(finding, line)
            self.assertNotIn("passed", line)

    def test_a_failure_beats_a_pipeline_with_no_data(self) -> None:
        pipes = [
            {**PIPELINE, "events_in": 0, "name": "quiet"},
            {**PIPELINE, "has_trace_id": False},
        ]
        report = self.report(Fake({"unit": altered("unit", pipelines=pipes)}), ["unit"])
        line = self.line(report, "unit")
        self.assertIn("failed", line)
        self.assertIn("trace-id-dropped:app-logs", line)
        self.assertIn("no-data:quiet", line)

    def test_deferred_vector_pin_with_no_pipeline_never_passes(self) -> None:
        data = {"pin": "deferred", "pipelines": []}
        report = self.report(Fake({"unit": data}), ["unit"])
        self.assertEqual(report["status"], "FAILED")
        self.assertIn("vector test pin deferred", report["degrade_notes"])
        line = self.line(report, "unit")
        self.assertIn("inconclusive (vector-test-deferred)", line)
        self.assertNotIn("passed", line)

    def test_budget_is_the_catalog_budget(self) -> None:
        self.assertEqual(
            pipeline_proof.R7_BUDGET_SECONDS,
            pipeline_proof.addon_proof.R7_BUDGET_SECONDS,
        )

    def test_malformed_records_fail_closed(self) -> None:
        bad_unit = [
            "not json",
            "[]",
            "{}",
            {"pin": "later", "pipelines": []},
            {"pin": "confirmed", "pipelines": "x"},
            piped(events_in=True),
            piped(json_parsed="yes"),
            piped(name=4),
        ]
        bad_alert = [
            altered("alert", received="yes"),
            altered("alert", seconds="soon"),
            altered("alert", seconds=True),
            altered("alert", seconds=-1),
            altered("alert", seconds=float("nan")),
            altered("alert", seconds=float("inf")),
            altered("alert", payload="x"),
            altered("alert", samples=None),
            altered("alert", rule=""),
            altered("alert", rule=3),
        ]
        for name, group in (("unit", bad_unit), ("alert", bad_alert)):
            for value in group:
                report = self.report(Fake({name: value}), [name])
                self.assertEqual(report["status"], "FAILED", value)
                self.assertIn(pipeline_proof.MALFORMED, self.line(report, name))


class AlertPartTests(ProofCase):
    def test_retention_change_runs_the_unit_part_and_skips_the_alert_part(self) -> None:
        parts = pipeline_proof.selected_parts(selection(RETENTION, ident="C-26"))
        self.assertEqual(parts, ["unit"])
        runner = Fake()
        report = self.report(runner, parts)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(
            report["lines"],
            [
                "R7: passed",
                "R7-unit: passed",
                "R7-alert: not run (not applicable)",
            ],
        )
        self.assertEqual(runner.ops(), ["prove", "delete"])

    def test_chart_and_values_changes_are_not_routes(self) -> None:
        for name in ("Chart.yaml", "values.yaml", "templates/cm.yaml"):
            path = f"platform/addons/alertmanager/{name}"
            self.assertFalse(pipeline_proof._is_route(path), name)  # noqa: SLF001
            sel = selection(path)
            self.assertEqual(pipeline_proof.readiness(sel, lambda _n: False), [])
            self.assertEqual(
                pipeline_proof.selected_parts(sel), list(pipeline_proof.PARTS)
            )
        routes = "platform/addons/alertmanager/routes.yaml"
        self.assertTrue(pipeline_proof._is_route(routes))  # noqa: SLF001
        self.assertEqual(
            pipeline_proof.readiness(selection(routes), lambda _n: False),
            ["route-without-test-alert:routes"],
        )

    def test_payload_naming_another_rule_fails(self) -> None:
        payload = {"alertname": "Other", "service": "api", "env": "test"}
        report = self.report(
            Fake({"alert": altered("alert", payload=payload)}), ["alert"]
        )
        self.assertIn("payload-wrong-alertname", self.line(report, "alert"))

    def test_rule_route_and_hint_changes_run_both_parts(self) -> None:
        both = list(pipeline_proof.PARTS)
        for paths in ([RULE], [ROUTE], ["platform/addons/alertmanager/config.yml"]):
            self.assertEqual(pipeline_proof.selected_parts(selection(*paths)), both)
        side = "platform/addons/victoria-metrics/vmalert-rules.yaml"
        self.assertEqual(pipeline_proof.selected_parts(selection(side)), both)
        plain = "platform/addons/victoria-metrics/values.yaml"
        self.assertEqual(pipeline_proof.selected_parts(selection(plain)), ["unit"])
        self.assertEqual(pipeline_proof.selected_parts(selection()), both)
        notes = "platform/observability/alert-routes/README.md"
        self.assertEqual(pipeline_proof.selected_parts(selection(notes)), ["unit"])

    def test_untouched_components_are_not_applicable(self) -> None:
        other = {"components": [{"id": "C-30", "proof": ["R6"], "paths": [RULE]}]}
        self.assertEqual(pipeline_proof.selected_parts(other), [])
        self.assertEqual(pipeline_proof.selected_parts({"components": [3]}), [])
        for bad in ([], {"components": 1}, {"nothing": []}):
            with self.assertRaises(ValueError):
                pipeline_proof.selected_parts(bad)
        runner = Fake()
        report = pipeline_proof.report_of(self.prove(runner, []))
        self.assertEqual(report["lines"], ["R7: not run (not applicable)"])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(runner.calls, [])

    def test_real_catalog_selects_the_observability_components(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            changes = Path(tmp) / "changes.txt"
            for text, expected in (
                ("docs/readme.md\n", []),
                (f"{RETENTION}\n", ["unit"]),
                (f"{RULE}\n", ["unit", "alert"]),
            ):
                changes.write_text(text, encoding="utf-8")
                out = io.StringIO()
                with (
                    contextlib.redirect_stdout(out),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    component_catalog.main(["select", "--changes", str(changes)])
                found = pipeline_proof.selected_parts(json.loads(out.getvalue()))
                self.assertEqual(found, expected)


class ReadinessTests(ProofCase):
    def test_route_change_without_a_test_alert_fails(self) -> None:
        found = pipeline_proof.readiness(selection(ROUTE, RULE), lambda name: False)
        self.assertEqual(found, ["route-without-test-alert:pager"])
        self.assertEqual(
            pipeline_proof.readiness(selection(ROUTE, RULE), lambda name: True), []
        )

    def test_run_fails_the_alert_part_without_creating_a_cluster(self) -> None:
        runner = Fake()
        proof = self.prove(runner, unready=["route-without-test-alert:pager"])
        report = pipeline_proof.report_of(proof)
        self.assertEqual(report["status"], "FAILED")
        self.assertIn("route-without-test-alert:pager", report["lines"][2])
        self.assertEqual(runner.ops(), ["prove", "delete"])
        self.assertIn("readiness", json.dumps(report["findings"]))


class RequiredRowTests(ProofCase):
    def test_upstream_gate_failed_starts_nothing(self) -> None:
        runner = Fake()
        report = pipeline_proof.report_of(self.prove(runner, upstream=True))
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(
            report["lines"],
            [
                "R7: not run (upstream gate failed)",
                "R7-unit: not run (upstream gate failed)",
                "R7-alert: not run (upstream gate failed)",
            ],
        )
        self.assertEqual(runner.calls, [])

    def test_no_container_engine(self) -> None:
        self.engine = False
        runner = Fake()
        report = self.report(runner)
        self.assertEqual(report["lines"][0], "R7: not run (no container engine)")
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(runner.calls, [])

    def test_unit_prove_that_times_out_stops_the_alert_part(self) -> None:
        runner = Fake()
        runner.status[("prove", "unit")] = "TIMEOUT"
        report = self.report(runner)
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(report["lines"][0], "R7: not run (timeout)")
        self.assertEqual(report["lines"][2], "R7-alert: not run (timeout)")
        self.assertEqual(runner.ops(), ["prove", "delete"])

    def test_failed_unit_call_is_a_failed_row_and_the_alert_waits(self) -> None:
        runner = Fake()
        runner.status[("prove", "unit")] = "FAILED"
        report = self.report(runner)
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(report["lines"][1], "R7-unit: failed (prove step)")
        self.assertEqual(report["lines"][2], "R7-alert: not run (upstream gate failed)")
        self.assertIn(
            {"name": "R7-unit", "outcome": "failed", "reason": ""}, report["rows"]
        )

    def test_spent_budget_is_not_run_timeout(self) -> None:
        runner = Fake()

        def slow(op: str, env: dict[str, str]) -> None:
            if op == "prove" and env["PIPELINE_PROOF"] == "unit":
                self.clock.now += pipeline_proof.R7_BUDGET_SECONDS + 1

        runner.hook = slow
        report = self.report(runner)
        self.assertEqual(report["lines"][0], "R7: not run (timeout)")
        self.assertIn("budget is spent", json.dumps(report["findings"]))

    def test_create_that_fails_stops_the_alert_part(self) -> None:
        runner = Fake()
        runner.status[("create", "")] = "FAILED"
        report = self.report(runner, ["alert"])
        self.assertEqual(report["status"], "FAILED")
        self.assertNotIn("prove", runner.ops())

    def test_foreign_cluster_stops_the_alert_part(self) -> None:
        self.left = [["cluster qa-r1-a"], []]
        runner = Fake()
        report = self.report(runner, ["alert"])
        self.assertEqual(report["status"], "FAILED")
        self.assertNotIn("create", runner.ops())
        self.assertIn("a run cluster still exists", json.dumps(report["findings"]))


class CleanupTests(ProofCase):
    def test_leftover_after_the_sweep_fails_the_run(self) -> None:
        self.left = [[], ["volume qa-r1-x"]]
        report = self.report(Fake(), ["alert"])
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(report["lines"][0], "R7: failed")
        self.assertEqual(report["cleanup"], {"leftovers": ["volume qa-r1-x"]})

    def test_signal_during_the_alert_part_cleans_up(self) -> None:
        runner = Fake()

        def stop(op: str, env: dict[str, str]) -> None:
            if op == "prove" and env["PIPELINE_PROOF"] == "alert":
                raise qa_gates.Terminated(15)

        runner.hook = stop
        report = self.report(runner)
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])
        self.assertIn("termination signal", json.dumps(report["findings"]))

    def test_signal_during_the_unit_part_still_sweeps(self) -> None:
        runner = Fake()

        def stop(op: str, env: dict[str, str]) -> None:
            if op == "prove":
                raise qa_gates.Terminated(2)

        runner.hook = stop
        report = self.report(runner)
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(runner.ops(), ["prove", "delete"])
        self.assertIn("termination signal", json.dumps(report["findings"]))
        self.assertIn("termination signal ended R7", " ".join(report["degrade_notes"]))
        self.assertEqual(report["lines"][0], "R7: failed")
        self.assertEqual(report["lines"][2], "R7-alert: not run (upstream gate failed)")

    def test_terminable_turns_one_signal_into_terminated(self) -> None:
        proof = pipeline_proof.PipelineProof("r1", self.adapters(Fake()), [], [])
        with addon_proof._terminable(proof):
            with self.assertRaises(qa_gates.Terminated):
                signal.raise_signal(signal.SIGTERM)


class CliCase(ProofCase):
    def setUp(self) -> None:
        super().setUp()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        profile = self.root / ".claude" / "devops-sdlc.yml"
        profile.parent.mkdir(parents=True)
        shutil.copy(VALID, profile)
        self.selection = self.write("selection.json", json.dumps(selection(RULE)))

    def write(self, name: str, text: str) -> str:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def main(self, argv: list[str], runner: Fake | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        use = self.adapters(runner) if runner else None
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pipeline_proof.main(argv, use)
        return code, out.getvalue(), err.getvalue()

    def run_argv(self, *extra: str) -> list[str]:
        argv = ["run", "--selection", self.selection, "--repo", str(self.root)]
        return argv + ["--run", "r1", "--allow-network", *extra]


class CommandLineTests(CliCase):
    def test_plan_prints_the_parts(self) -> None:
        code, out, _ = self.main(["plan", "--selection", self.selection])
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out), {"parts": ["unit", "alert"], "applicable": True}
        )

    def test_readiness_names_a_route_without_a_test_alert(self) -> None:
        routed = self.write("routed.json", json.dumps(selection(ROUTE)))
        argv = ["readiness", "--selection", routed, "--repo", str(self.root)]
        code, out, _ = self.main(argv)
        self.assertEqual(code, 1)
        self.assertEqual(
            json.loads(out), {"findings": ["route-without-test-alert:pager"]}
        )
        tests = self.root / pipeline_proof.TEST_ALERT_DIR
        tests.mkdir(parents=True)
        (tests / "pager.yml").write_text("alert: x\n", encoding="utf-8")
        code, out, _ = self.main(argv)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"findings": []})

    def test_run_prints_lines_scope_note_and_writes_the_ledger(self) -> None:
        code, out, _ = self.main(self.run_argv(), Fake())
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith("R7: passed\nR7-unit: passed\n"))
        self.assertIn("rule unit tests are G6", out)
        ledger = json.loads(
            (self.root / qa_gates.LEDGER_DIR / "r7.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger["scope"], "R7")

    def test_run_fails_a_route_change_without_a_test_alert(self) -> None:
        routed = self.write("routed.json", json.dumps(selection(ROUTE)))
        argv = [
            "run",
            "--selection",
            routed,
            "--repo",
            str(self.root),
            "--run",
            "r1",
            "--allow-network",
        ]
        code, out, _ = self.main(argv, Fake())
        self.assertEqual(code, 1)
        self.assertIn("route-without-test-alert:pager", out)

    def test_failed_proof_exits_1(self) -> None:
        runner = Fake({"unit": piped(has_trace_id=False)})
        code, out, _ = self.main(self.run_argv(), runner)
        self.assertEqual(code, 1)
        self.assertIn("R7-unit: failed (trace-id-dropped:app-logs)", out)

    def test_not_run_exits_3_and_names_the_reason_first(self) -> None:
        self.engine = False
        code, out, _ = self.main(self.run_argv(), Fake())
        self.assertEqual(code, 3)
        self.assertEqual(out.splitlines()[0], "R7: not run (no container engine)")

    def test_run_refuses_without_the_network_flag(self) -> None:
        argv = [a for a in self.run_argv() if a != "--allow-network"]
        code, out, err = self.main(argv, Fake())
        self.assertEqual((code, out), (2, ""))
        self.assertIn("--allow-network", err)

    def test_not_applicable_exits_0(self) -> None:
        empty = self.write("empty.json", json.dumps({"components": []}))
        argv = [
            "run",
            "--selection",
            empty,
            "--repo",
            str(self.root),
            "--run",
            "r1",
            "--allow-network",
        ]
        code, out, _ = self.main(argv, Fake())
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[0], "R7: not run (not applicable)")

    def test_failed_static_ledger_stops_r7(self) -> None:
        ledger = self.write(
            "static.json",
            json.dumps({"rows": [{"name": "G2", "outcome": "failed", "reason": ""}]}),
        )
        code, out, _ = self.main(self.run_argv("--static-ledger", ledger), Fake())
        self.assertEqual(code, 3)
        self.assertIn("upstream gate failed", out)

    def test_usage_errors_exit_2(self) -> None:
        bad = self.write("bad.json", "{}")
        cases = [
            ["plan", "--selection", bad],
            ["plan", "--selection", str(self.root / "missing.json")],
            self.run_argv()[:-3] + ["--run", "Bad Run", "--allow-network"],
            self.run_argv("--static-ledger", bad),
        ]
        for argv in cases:
            code, _, err = self.main(argv, Fake())
            self.assertEqual(code, 2, argv)
            self.assertIn("error:", err)

    def test_invalid_profile_exits_2(self) -> None:
        error = validate_profile.ProfileError([("make.x", "bad")])
        with unittest.mock.patch.object(devops, "repository", side_effect=error):
            code, _, err = self.main(self.run_argv())
        self.assertEqual(code, 2)
        self.assertIn("VIOLATION: make.x: bad", err)

    def test_script_entry_point(self) -> None:
        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            unittest.mock.patch.object(
                sys, "argv", [str(SCRIPT), "plan", "--selection", self.selection]
            ),
        ):
            with self.assertRaises(SystemExit) as stop:
                runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(stop.exception.code, 0)
        self.assertIn("alert", out.getvalue())


class RealRunnerTests(unittest.TestCase):
    def test_runner_builds_the_exec_vector_with_the_pipeline_key(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        launched: list[tuple[list[str], dict[str, str], Path, int]] = []

        def launch(argv, env, log, timeout):  # noqa: ANN001
            launched.append((argv, env, log, timeout))
            return qa_gates.ExecResult(0, record(), "")

        runner = pipeline_proof.make_runner(root, root / "profile.yml", "r1")
        env = {"QA_RUN": "r1", "PIPELINE_STEP": "prove", "PIPELINE_PROOF": "alert"}
        with unittest.mock.patch.object(qa_gates, "launch_call", launch):
            runner("prove", env, 120)
            runner("delete", {**env, "PIPELINE_PROOF": ""}, 60)
        argv, full, log, timeout = launched[0]
        self.assertIn("exec", argv)
        self.assertEqual(argv[argv.index("--make-key") + 1], "pipeline_proof")
        self.assertEqual(full["PIPELINE_PROOF"], "alert")
        self.assertEqual(timeout, 120 + qa_gates.GRACE_SECONDS)
        self.assertTrue(log.name.startswith("r1-R7-alert-prove-"))
        self.assertTrue(launched[1][2].name.startswith("r1-R7-cluster-delete-"))


if __name__ == "__main__":
    unittest.main()
