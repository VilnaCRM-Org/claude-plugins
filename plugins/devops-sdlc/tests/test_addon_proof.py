"""Tests of the R5 add-on proof (Story 8.16): install, upgrade, reasons, cleanup."""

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
import qa_gates  # noqa: E402
import validate_profile  # noqa: E402

FIXTURES = PLUGIN / "tests" / "fixtures"
RECORDED = FIXTURES / "k3d-recorded"
VALID = FIXTURES / "profiles" / "valid.yml"
SCRIPT = PLUGIN / "scripts" / "addon_proof.py"
BASE = "cert-manager: 1.18.0\nother: 2.0.0\n"
HEAD = "cert-manager: 1.19.1\nother: 2.0.0\n"


def record(status: str = "COMPLETED", stdout: str = "", stderr: str = "") -> str:
    code = 0 if status == "COMPLETED" else 1
    return json.dumps(
        {"status": status, "exit_code": code, "stdout": stdout, "stderr": stderr}
    )


class Replay:
    """A fake k3d runner that replays the recorded outputs of one scenario."""

    def __init__(self, scenario: str) -> None:
        path = RECORDED / f"{scenario}.json"
        self.script = json.loads(path.read_text(encoding="utf-8"))
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.hook = None

    def __call__(
        self, op: str, env: dict[str, str], timeout: int
    ) -> qa_gates.ExecResult:
        self.calls.append((op, dict(env)))
        if self.hook:
            self.hook(op, env)
        if op == "delete":  # a stopped run leaves unused entries before the delete
            while self.script and self.script[0]["op"] != "delete":
                self.script.pop(0)
        entry = self.script.pop(0)
        assert entry["op"] == op, f"scenario expected {entry['op']}, got {op}"
        status = entry.get("status", "COMPLETED")
        text = ""
        if "file" in entry:
            text = (RECORDED / entry["file"]).read_text(encoding="utf-8")
        out = record(status, text, entry.get("stderr", ""))
        return qa_gates.ExecResult(0 if status == "COMPLETED" else 1, out, "")

    def ops(self) -> list[str]:
        return [op for op, _ in self.calls]


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class ProofCase(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.left: list[list[str]] = []
        self.engine = True
        self.listed = 0

    def leftovers(self, run: str) -> list[str]:
        self.listed += 1
        return self.left.pop(0) if self.left else []

    def adapters(self, runner: Replay) -> addon_proof.Adapters:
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
        runner: Replay,
        addons: list[str] | None = None,
        base: str = BASE,
        head: str = HEAD,
        upstream: bool = False,
    ) -> addon_proof.Proof:
        names = ["cert-manager"] if addons is None else addons
        proof = addon_proof.Proof("r1", self.adapters(runner), names, (base, head))
        addon_proof.run_proof(proof, upstream)
        return proof


class InstallAndUpgradeTests(ProofCase):
    def test_good_run_installs_at_base_pin_then_upgrades(self) -> None:
        runner = Replay("good")
        proof = self.prove(runner)
        report = addon_proof.report_of(proof)
        self.assertEqual(
            report["lines"], ["R5-cert-manager: install passed, upgrade passed"]
        )
        self.assertEqual(report["status"], "PASS")
        names = [row["name"] for row in report["rows"]]
        self.assertEqual(names, ["R5", "R5-cert-manager"])
        calls = dict(
            (op, env["ADDON_VERSION"])
            for op, env in runner.calls
            if op in ("install", "upgrade")
        )
        self.assertEqual(calls, {"install": "1.18.0", "upgrade": "1.19.1"})
        first = runner.calls[0][1]
        self.assertEqual(first["QA_CLUSTER"], "qa-r1-r5")
        self.assertEqual(first["QA_LABEL"], "vilna.io/qa-run=r1")
        self.assertEqual(first["ADDON"], "cert-manager")
        downs = [env.get("QA_DOWN") for op, env in runner.calls if op == "delete"]
        self.assertEqual(downs, ["cluster", "sweep"])
        self.assertEqual(report["cleanup"], {"leftovers": []})

    def test_crash_looping_new_pod_fails_the_upgrade_step(self) -> None:
        runner = Replay("crashloop")
        report = addon_proof.report_of(self.prove(runner))
        self.assertEqual(
            report["lines"], ["R5-cert-manager: install passed, upgrade failed"]
        )
        self.assertEqual(report["status"], "FAILED")
        self.assertIn("crash-looping (controller)", json.dumps(report["findings"]))
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])

    def test_missing_previous_pin_fails_and_installs_nothing(self) -> None:
        for base in ("", "[a]"):
            runner = Replay("good")
            proof = self.prove(runner, base=base)
            report = addon_proof.report_of(proof)
            self.assertIn("failed (previous pin missing", report["lines"][0])
            self.assertEqual(report["status"], "FAILED")
            self.assertEqual(runner.ops(), ["delete"])  # only the final sweep

    def test_unreadable_base_pin_fails(self) -> None:
        runner = Replay("good")
        report = addon_proof.report_of(
            self.prove(runner, base="cert-manager:\n  a: 1\n")
        )
        self.assertIn("the base pin is unreadable", report["lines"][0])
        self.assertEqual(runner.ops(), ["delete"])

    def test_head_without_a_pin_fails(self) -> None:
        runner = Replay("good")
        report = addon_proof.report_of(self.prove(runner, head="other: 2.0.0\n"))
        self.assertIn("head versions.yaml has no readable pin", report["lines"][0])

    def test_new_addon_records_upgrade_not_applicable(self) -> None:
        runner = Replay("new-addon")
        proof = self.prove(runner, base="other: 2.0.0\n")
        report = addon_proof.report_of(proof)
        self.assertEqual(
            report["lines"],
            ["R5-cert-manager: install passed, upgrade n/a (new add-on)"],
        )
        self.assertEqual(report["status"], "PASS")
        self.assertNotIn("upgrade", runner.ops())
        installs = [e["ADDON_VERSION"] for op, e in runner.calls if op == "install"]
        self.assertEqual(installs, ["1.19.1"])

    def test_unparseable_versions_file_reads_as_missing(self) -> None:
        pins = addon_proof.pins_of("a", "a: [unclosed\n", "a: 1\n")
        self.assertIn("previous pin missing", pins.problem)

    def test_mapping_pin_with_version_key_is_read(self) -> None:
        pins = addon_proof.pins_of(
            "a", "a:\n  version: 1.0.0\n", "a:\n  version: 1.1.0\n"
        )
        self.assertEqual((pins.base, pins.head, pins.problem), ("1.0.0", "1.1.0", ""))
        numeric = addon_proof.pins_of("a", "a: 1.5\n", "a: 2\n")
        self.assertEqual((numeric.base, numeric.head), ("1.5", "2"))
        flag = addon_proof.pins_of("a", "a: true\n", "a: 1\n")
        self.assertIn("unreadable", flag.problem)


class TimeoutAndBudgetTests(ProofCase):
    def test_call_timeout_is_not_run_timeout_and_escalates(self) -> None:
        runner = Replay("timeout")
        report = addon_proof.report_of(self.prove(runner))
        self.assertEqual(report["lines"], ["R5-cert-manager: not run (timeout)"])
        self.assertEqual(report["status"], "ESCALATED")
        row = report["rows"][1]
        self.assertEqual(
            row, {"name": "R5-cert-manager", "outcome": "not run", "reason": "timeout"}
        )
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])

    def test_spent_add_on_budget_is_not_run_timeout(self) -> None:
        runner = Replay("good")

        def jump(op: str, env: dict[str, str]) -> None:
            if op == "create":
                self.clock.now += addon_proof.BUDGET_SECONDS + 1

        runner.hook = jump
        runner.script = [{"op": "create"}, {"op": "delete"}, {"op": "delete"}]
        report = addon_proof.report_of(self.prove(runner))
        self.assertEqual(report["lines"], ["R5-cert-manager: not run (timeout)"])
        self.assertEqual(report["status"], "ESCALATED")

    def test_health_wait_that_never_ends_fails_after_the_wait_window(self) -> None:
        runner = Replay("good")
        pending = [
            {"op": "create"},
            {"op": "install"},
        ]
        for _ in range(80):
            pending.append({"op": "health", "file": "health-pending.json"})
            pending.append({"op": "apps", "file": "apps-synced.json"})
        runner.script = pending + [{"op": "delete"}, {"op": "delete"}]
        report = addon_proof.report_of(self.prove(runner))
        self.assertEqual(report["lines"], ["R5-cert-manager: install failed"])
        self.assertIn("not healthy after 600 s", json.dumps(report["findings"]))

    def test_wait_that_outlives_the_budget_is_not_run_timeout(self) -> None:
        runner = Replay("good")
        runner.script = [
            {"op": "create"},
            {"op": "install"},
            {"op": "health", "file": "health-pending.json"},
            {"op": "apps", "file": "apps-synced.json"},
            {"op": "delete"},
            {"op": "delete"},
        ]
        self.clock.sleep = lambda seconds: setattr(  # type: ignore[method-assign]
            self.clock, "now", self.clock.now + 5000
        )
        proof = self.prove(runner)
        self.assertEqual(proof.lines, ["R5-cert-manager: not run (timeout)"])

    def test_wait_that_ends_at_the_add_on_deadline_is_not_run_timeout(self) -> None:
        runner = Replay("good")
        runner.script = [
            {"op": "create"},
            {"op": "install"},
            {"op": "health", "file": "health-pending.json"},
            {"op": "apps", "file": "apps-synced.json"},
            {"op": "delete"},
            {"op": "delete"},
        ]

        def late(op: str, env: dict[str, str]) -> None:
            if op == "install":
                self.clock.now += addon_proof.BUDGET_SECONDS - 300
            if op == "apps":
                self.clock.now += 400

        runner.hook = late
        proof = self.prove(runner)
        self.assertEqual(proof.lines, ["R5-cert-manager: not run (timeout)"])

    def test_failed_cleanup_shows_in_the_summary_line(self) -> None:
        runner = Replay("good")
        runner.script = runner.script[:-2] + [
            {"op": "delete", "status": "FAILED"},
            {"op": "delete"},
        ]
        report = addon_proof.report_of(self.prove(runner))
        self.assertEqual(
            report["lines"],
            ["R5-cert-manager: install passed, upgrade passed, cleanup failed"],
        )
        self.assertEqual(report["status"], "FAILED")

    def test_signal_during_the_add_on_delete_keeps_the_row(self) -> None:
        runner = Replay("good")
        proof_box: list[addon_proof.Proof] = []

        def stop(op: str, env: dict[str, str]) -> None:
            if op == "delete" and env.get("QA_DOWN") == "cluster":
                self.assertTrue(proof_box[0].stopping)

        runner.hook = stop
        proof = addon_proof.Proof(
            "r1", self.adapters(runner), ["cert-manager"], (BASE, HEAD)
        )
        proof_box.append(proof)
        addon_proof.run_proof(proof, False)
        self.assertEqual(len(proof.rows), 1)

    def test_foreign_run_cluster_stops_the_proof(self) -> None:
        runner = Replay("good")
        runner.script = [{"op": "delete"}]
        proof = addon_proof.Proof(
            "r1",
            addon_proof.Adapters(
                runner,
                engine=lambda: True,
                leftovers=self.leftovers,
                foreign=lambda _run: ["cluster qa-other-r5"],
                clock=self.clock,
                sleep=self.clock.sleep,
            ),
            ["cert-manager"],
            (BASE, HEAD),
        )
        addon_proof.run_proof(proof, False)
        self.assertEqual(proof.lines, ["R5-cert-manager: install failed"])
        self.assertIn("qa-other-r5", json.dumps(addon_proof.report_of(proof)))

    def test_other_run_clusters_lists_only_another_runs_qa_clusters(self) -> None:
        names = json.dumps(
            [{"name": "qa-r1-r5"}, {"name": "qa-r2-r5"}, {"name": "dev"}, "junk"]
        )
        fake = unittest.mock.patch.object(
            addon_proof.qa_gates, "_listing", return_value=[names]
        )
        which = unittest.mock.patch.object(
            addon_proof.shutil, "which", return_value="/bin/k3d"
        )
        with which, fake:
            self.assertEqual(addon_proof.other_run_clusters("r1"), ["qa-r2-r5"])
        with unittest.mock.patch.object(addon_proof.shutil, "which", return_value=None):
            self.assertEqual(addon_proof.other_run_clusters("r1"), [])
        with (
            which,
            unittest.mock.patch.object(
                addon_proof.qa_gates, "_listing", return_value=[]
            ),
        ):
            self.assertEqual(addon_proof.other_run_clusters("r1"), [])

    def test_out_of_sync_application_is_not_healthy(self) -> None:
        items = json.loads((RECORDED / "apps-outofsync.json").read_text())["items"]
        found = addon_proof.problems(items)
        self.assertEqual(found, ["Application argocd/cert-manager: Healthy/OutOfSync"])
        self.assertEqual(addon_proof.problems([{"kind": "Service"}]), [])
        bare = addon_proof.problems([{"kind": "Deployment"}])
        self.assertEqual(bare, ["Deployment -/?: 0/1 ready"])
        crd = addon_proof.problems([{"kind": "CustomResourceDefinition"}])
        self.assertEqual(crd, ["CustomResourceDefinition -/?: not established"])


class RequiredRowTests(ProofCase):
    def test_upstream_gate_failed_starts_nothing(self) -> None:
        runner = Replay("good")
        report = addon_proof.report_of(self.prove(runner, upstream=True))
        self.assertEqual(
            report["lines"], ["R5-cert-manager: not run (upstream gate failed)"]
        )
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(runner.calls, [])
        self.assertEqual(self.listed, 0)

    def test_no_container_engine(self) -> None:
        self.engine = False
        runner = Replay("good")
        report = addon_proof.report_of(self.prove(runner))
        self.assertEqual(report["rows"][0]["reason"], "no container engine")
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(runner.calls, [])

    def test_no_selected_addon_passes_without_a_row(self) -> None:
        runner = Replay("good")
        report = addon_proof.report_of(self.prove(runner, addons=[]))
        self.assertEqual((report["status"], report["rows"]), ("PASS", []))
        self.assertIn("not selected", report["degrade_notes"][0])
        self.assertEqual(runner.calls, [])


class CleanupTests(ProofCase):
    def test_leftover_after_the_sweep_fails_the_run(self) -> None:
        self.left = [[], ["cluster qa-r1-r5"]]
        report = addon_proof.report_of(self.prove(Replay("good")))
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(report["cleanup"]["leftovers"], ["cluster qa-r1-r5"])
        self.assertEqual(report["rows"][0]["outcome"], "failed")

    def test_second_cluster_may_not_coexist(self) -> None:
        self.left = [["cluster qa-r1-a"], []]
        runner = Replay("good")
        report = addon_proof.report_of(self.prove(runner))
        self.assertEqual(report["lines"], ["R5-cert-manager: install failed"])
        self.assertNotIn("create", runner.ops()[:1])
        self.assertIn("a run cluster still exists", json.dumps(report["findings"]))

    def test_listing_error_fails_the_run(self) -> None:
        def broken(run: str) -> list[str]:
            if self.listed:
                raise OSError("no docker")
            self.listed += 1
            return []

        proof = addon_proof.Proof(
            "r1",
            addon_proof.Adapters(
                Replay("good"),
                engine=lambda: True,
                leftovers=broken,
                foreign=lambda _run: [],
                clock=self.clock,
                sleep=self.clock.sleep,
            ),
            ["cert-manager"],
            (BASE, HEAD),
        )
        addon_proof.run_proof(proof, False)
        report = addon_proof.report_of(proof)
        self.assertEqual(report["status"], "FAILED")
        self.assertIn("cannot list the resources", json.dumps(report["findings"]))

    def test_failed_delete_fails_the_row_and_the_sweep_still_runs(self) -> None:
        runner = Replay("good")
        original = runner.__call__
        seen: list[str] = []

        def crashing(op: str, env: dict[str, str], timeout: int) -> qa_gates.ExecResult:
            seen.append(op)
            if op == "delete" and env.get("QA_DOWN") == "cluster":
                raise RuntimeError("boom token=abc")
            return original(op, env, timeout)

        runner.script = [e for e in runner.script if e["op"] != "delete"] + [
            {"op": "delete"}
        ]
        proof = addon_proof.Proof(
            "r1",
            addon_proof.Adapters(
                crashing,  # type: ignore[arg-type]
                engine=lambda: True,
                leftovers=self.leftovers,
                foreign=lambda _run: [],
                clock=self.clock,
                sleep=self.clock.sleep,
            ),
            ["cert-manager"],
            (BASE, HEAD),
        )
        addon_proof.run_proof(proof, False)
        report = addon_proof.report_of(proof)
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(seen[-2:], ["delete", "delete"])
        self.assertIn("unexpected error", json.dumps(report["findings"]))

    def test_signal_ends_the_run_and_cleans_up(self) -> None:
        runner = Replay("good")

        def stop(op: str, env: dict[str, str]) -> None:
            if op == "install":
                raise qa_gates.Terminated(15)

        runner.hook = stop
        runner.script = [
            {"op": "create"},
            {"op": "install"},
            {"op": "delete"},
            {"op": "delete"},
        ]
        proof = self.prove(runner, addons=["cert-manager", "other"])
        report = addon_proof.report_of(proof)
        self.assertEqual(
            report["lines"],
            [
                "R5-cert-manager: failed (ended by a termination signal)",
                "R5-other: not run (upstream gate failed)",
            ],
        )
        self.assertIn("termination signal", report["degrade_notes"][-1])
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])

    def test_signal_on_the_last_add_on_adds_no_note(self) -> None:
        runner = Replay("good")

        def stop(op: str, env: dict[str, str]) -> None:
            if op == "install":
                raise qa_gates.Terminated(15)

        runner.hook = stop
        proof = self.prove(runner)
        self.assertEqual(proof.notes, [])
        self.assertEqual(
            proof.lines, ["R5-cert-manager: failed (ended by a termination signal)"]
        )

    def test_terminable_turns_one_signal_into_terminated(self) -> None:
        proof = addon_proof.Proof("r1", self.adapters(Replay("good")), [], ("", ""))
        before = signal.getsignal(signal.SIGTERM)
        with addon_proof._terminable(proof):
            with self.assertRaises(qa_gates.Terminated):
                signal.raise_signal(signal.SIGTERM)
            signal.raise_signal(signal.SIGTERM)
        self.assertIs(signal.getsignal(signal.SIGTERM), before)


class KubectlOutputTests(ProofCase):
    def run_with(self, health: str, apps: dict[str, str] | None = None) -> dict:
        runner = Replay("good")
        original = runner.__call__

        def mixed(op: str, env: dict[str, str], timeout: int) -> qa_gates.ExecResult:
            if op == "health":
                return qa_gates.ExecResult(0, record(stdout=health), "")
            if op == "apps" and apps is not None:
                out = record(
                    apps.get("status", "COMPLETED"), "", apps.get("stderr", "")
                )
                return qa_gates.ExecResult(1, out, "")
            return original(op, env, timeout)

        runner.script = [{"op": "create"}, {"op": "install"}] + [
            {"op": "apps", "file": "apps-synced.json"}
        ] * 3
        runner.script += [{"op": "delete"}, {"op": "delete"}]
        proof = addon_proof.Proof(
            "r1",
            addon_proof.Adapters(
                mixed,  # type: ignore[arg-type]
                engine=lambda: True,
                leftovers=self.leftovers,
                foreign=lambda _run: [],
                clock=self.clock,
                sleep=self.clock.sleep,
            ),
            ["cert-manager"],
            (BASE, HEAD),
        )
        addon_proof.run_proof(proof, False)
        return addon_proof.report_of(proof)

    def test_unreadable_health_output_fails(self) -> None:
        for text in ("not json", "{}", '{"items": 3}', '{"items": [1]}'):
            report = self.run_with(text)
            self.assertEqual(report["lines"], ["R5-cert-manager: install failed"])
            self.assertIn("not a kubectl list", json.dumps(report["findings"]))

    def test_other_application_listing_errors_fail(self) -> None:
        ready = (RECORDED / "health-ready.json").read_text()
        report = self.run_with(ready, {"status": "FAILED", "stderr": "forbidden"})
        self.assertEqual(report["lines"], ["R5-cert-manager: install failed"])
        timed = self.run_with(ready, {"status": "TIMEOUT"})
        self.assertEqual(timed["lines"], ["R5-cert-manager: not run (timeout)"])

    def test_health_call_that_times_out_is_not_run(self) -> None:
        runner = Replay("good")
        runner.script = [
            {"op": "create"},
            {"op": "install"},
            {"op": "health", "status": "TIMEOUT"},
            {"op": "delete"},
            {"op": "delete"},
        ]
        report = addon_proof.report_of(self.prove(runner))
        self.assertEqual(report["lines"], ["R5-cert-manager: not run (timeout)"])


class SelectionTests(unittest.TestCase):
    def component(self, ident: str, proof: list[str], **extra: object) -> dict:
        return {"id": ident, "proof": proof, "pins": [], "addons": [], **extra}

    def test_selection_follows_the_addons_field(self) -> None:
        selection = {
            "components": [
                self.component("C-14", ["G2 R5"], addons=["edge-gateway"]),
                self.component("C-23", ["R5"], addons=["go-feature-flag-relay"]),
                self.component("C-16", ["G2 R5"], pins=["argo-cd"], addons=["argo-cd"]),
                self.component("C-17", ["G8 R5"], pins=[]),
                self.component("C-01", ["G2"], addons=["nothing"]),
                self.component("C-99", []),
            ]
        }
        self.assertEqual(
            addon_proof.selected_addons(selection),
            ["argo-cd", "edge-gateway", "go-feature-flag-relay"],
        )

    def test_docs_change_selects_none_with_the_real_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            changes = Path(tmp) / "changes.txt"
            changes.write_text("docs/readme.md\n", encoding="utf-8")
            for text, expected in (
                ("docs/readme.md\n", []),
                (
                    "platform/addons/edge-gateway/values.yaml\n"
                    "platform/addons/go-feature-flag/values.yaml\n",
                    ["edge-gateway", "go-feature-flag-relay"],
                ),
            ):
                changes.write_text(text, encoding="utf-8")
                out = io.StringIO()
                argv = ["select", "--changes", str(changes)]
                with (
                    contextlib.redirect_stdout(out),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    component_catalog.main(argv)
                selection = json.loads(out.getvalue())
                self.assertEqual(addon_proof.selected_addons(selection), expected)

    def test_bad_selections_are_refused(self) -> None:
        for bad in ([], {"components": 1}, {"nothing": []}):
            with self.assertRaises(ValueError):
                addon_proof.selected_addons(bad)
        odd = {"components": [self.component("C-14", ["R5"], addons=["-bad name"])]}
        with self.assertRaises(ValueError):
            addon_proof.selected_addons(odd)


class CommandLineTests(ProofCase):
    def setUp(self) -> None:
        super().setUp()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        profile = self.root / ".claude" / "devops-sdlc.yml"
        profile.parent.mkdir(parents=True)
        shutil.copy(VALID, profile)
        select = {
            "components": [{"id": "C-16", "proof": ["R5"], "pins": ["cert-manager"]}]
        }
        self.selection = self.write("selection.json", json.dumps(select))
        self.base = self.write("base.yaml", BASE)
        self.head = self.write("head.yaml", HEAD)

    def write(self, name: str, text: str) -> str:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def main(
        self, argv: list[str], runner: Replay | None = None
    ) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        use = self.adapters(runner) if runner else None
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = addon_proof.main(argv, use)
        return code, out.getvalue(), err.getvalue()

    def run_argv(self, *extra: str) -> list[str]:
        argv = ["run", "--selection", self.selection, "--repo", str(self.root)]
        return argv + ["--run", "r1", *extra]

    def test_plan_prints_the_selected_addons(self) -> None:
        code, out, _ = self.main(["plan", "--selection", self.selection])
        self.assertEqual((code, json.loads(out)), (0, {"addons": ["cert-manager"]}))

    def test_run_prints_the_line_and_writes_the_ledger(self) -> None:
        argv = self.run_argv("--base-versions", self.base, "--head-versions", self.head)
        code, out, _ = self.main(argv, Replay("good"))
        self.assertEqual(code, 0)
        self.assertEqual(
            out.splitlines()[0], "R5-cert-manager: install passed, upgrade passed"
        )
        ledger = self.root / qa_gates.LEDGER_DIR / "r5.json"
        self.assertEqual(json.loads(ledger.read_text())["status"], "PASS")

    def test_diff_mode_reads_both_refs(self) -> None:
        reads = {"a": BASE, "b": HEAD}
        with unittest.mock.patch.object(
            component_catalog, "_git_versions", side_effect=lambda root, ref: reads[ref]
        ):
            code, out, _ = self.main(self.run_argv("--diff", "a..b"), Replay("good"))
        self.assertEqual(code, 0, out)

    def test_failed_run_exits_1(self) -> None:
        argv = self.run_argv("--base-versions", self.base, "--head-versions", self.head)
        code, _, _ = self.main(argv, Replay("crashloop"))
        self.assertEqual(code, 1)

    def test_failed_static_ledger_stops_r5(self) -> None:
        rows = [{"name": "G2", "outcome": "failed", "reason": ""}]
        ledger = self.write("static.json", json.dumps({"rows": rows}))
        argv = self.run_argv("--base-versions", self.base, "--head-versions", self.head)
        runner = Replay("good")
        code, out, _ = self.main([*argv, "--static-ledger", ledger], runner)
        self.assertEqual(code, 1)
        self.assertIn("not run (upstream gate failed)", out)
        self.assertEqual(runner.calls, [])
        passed = [{"name": "G2", "outcome": "passed", "reason": ""}]
        ok = self.write("ok.json", json.dumps({"rows": passed}))
        code, _, _ = self.main([*argv, "--static-ledger", ok], Replay("good"))
        self.assertEqual(code, 0)

    def test_usage_errors_exit_2(self) -> None:
        cases = [
            self.run_argv("--base-versions", self.base),
            self.run_argv("--run", "Bad Run", "--diff", "a..b"),
            ["plan", "--selection", self.write("bad.json", "{")],
            ["plan", "--selection", str(self.root / "missing.json")],
            self.run_argv("--diff", "nonsense"),
        ]
        for argv in cases:
            code, _, err = self.main(argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("error:", err)

    def test_unreadable_static_ledger_exits_2(self) -> None:
        bad = self.write("bad-ledger.json", "{}")
        argv = self.run_argv("--base-versions", self.base, "--head-versions", self.head)
        code, _, err = self.main([*argv, "--static-ledger", bad])
        self.assertEqual(code, 2)
        self.assertIn("not a QA ledger", err)

    def test_invalid_profile_exits_2(self) -> None:
        error = validate_profile.ProfileError([("make.x", "bad")])
        with unittest.mock.patch.object(devops, "repository", side_effect=error):
            code, _, err = self.main(self.run_argv("--diff", "a..b"))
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
        self.assertIn("cert-manager", out.getvalue())


class RealRunnerTests(unittest.TestCase):
    def test_runner_builds_exec_and_tool_vectors(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        launched: list[tuple[list[str], dict[str, str], Path, int]] = []

        def launch(argv, env, log, timeout):  # noqa: ANN001
            launched.append((argv, env, log, timeout))
            return qa_gates.ExecResult(0, record(), "")

        runner = addon_proof.make_runner(root, root / "profile.yml", "r1")
        env = {"QA_CLUSTER": "qa-r1-r5", "ADDON": "cert-manager", "QA_RUN": "r1"}
        with unittest.mock.patch.object(qa_gates, "launch_call", launch):
            runner("install", env, 120)
            runner("health", env, 60)
            runner("delete", {**env, "ADDON": ""}, 60)
        exec_argv, exec_env, log, timeout = launched[0]
        self.assertIn("exec", exec_argv)
        self.assertEqual(exec_argv[exec_argv.index("--make-key") + 1], "addon_proof")
        self.assertEqual(exec_env["QA_RUN"], "r1")
        self.assertEqual(timeout, 120 + qa_gates.GRACE_SECONDS)
        self.assertTrue(log.name.startswith("r1-R5-cert-manager-install-"))
        tool_argv = launched[1][0]
        self.assertEqual(tool_argv[tool_argv.index("--context") + 1], "k3d-qa-r1-r5")
        self.assertEqual(tool_argv[-3:], ["-A", "-o", "json"])
        self.assertIn("get", tool_argv)
        self.assertTrue(launched[2][2].name.startswith("r1-R5-sweep-delete-"))


if __name__ == "__main__":
    unittest.main()
