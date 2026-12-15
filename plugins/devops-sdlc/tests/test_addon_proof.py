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
HEAD_PLUGIN = "github-verify: 1.0.0\nargo-rollouts: 2.0.0\nvilna-platform: 1.0.0\n"
BASE_X = "argo-cd: 1.0.0\nargo-rollouts: 1.0.0\n"
HEAD_X = "argo-cd: 1.0.0\nargo-rollouts: 1.0.0\n"
NO_TYPE = "the server doesn't have a resource type"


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


class ScopeTests(ProofCase):
    def polling(self, health: str) -> Replay:
        runner = Replay("good")
        polls = addon_proof.WAIT_SECONDS // addon_proof.POLL_SECONDS + 2
        runner.script = [{"op": "create"}, {"op": "install"}]
        for _ in range(polls):
            runner.script += [
                {"op": "health", "file": health},
                {
                    "op": "apps",
                    "status": "FAILED",
                    "stderr": "the server doesn't have a resource type",
                },
            ]
        runner.script += [{"op": "delete"}, {"op": "delete"}]
        return runner

    def test_empty_snapshot_is_not_healthy(self) -> None:
        proof = self.prove(self.polling("health-empty.json"))
        self.assertEqual(proof.lines, ["R5-cert-manager: install failed"])
        self.assertIn(addon_proof.NO_ADDON_RESOURCES, json.dumps(proof.steps))

    def test_only_platform_objects_are_not_healthy(self) -> None:
        runner = self.polling("health-platform.json")
        proof = self.prove(runner, addons=["argo-cd"], base=BASE_X, head=HEAD_X)
        self.assertEqual(proof.lines, ["R5-argo-cd: install failed"])
        self.assertIn(addon_proof.NO_ADDON_RESOURCES, json.dumps(proof.steps))

    def test_plugin_add_on_is_judged_by_its_host_controller(self) -> None:
        runner = Replay("good")
        runner.script = [{"op": "create"}, {"op": "install"}]
        runner.script += [{"op": "health", "file": "health-plugin.json"}]
        runner.script += [{"op": "apps", "status": "FAILED", "stderr": NO_TYPE}]
        runner.script += [{"op": "delete"}, {"op": "delete"}]
        proof = self.prove(
            runner, addons=["github-verify"], base="other: 1.0.0\n", head=HEAD_PLUGIN
        )
        self.assertEqual(
            proof.lines, ["R5-github-verify: install passed, upgrade n/a (new add-on)"]
        )

    def test_crd_of_another_group_is_judged(self) -> None:
        runner = self.polling("health-crd-pending.json")
        proof = self.prove(runner, addons=["argo-rollouts"], base=BASE_X, head=HEAD_X)
        self.assertEqual(proof.lines, ["R5-argo-rollouts: install failed"])
        self.assertIn("rollouts.argoproj.io", json.dumps(proof.steps))

    def test_add_on_without_footprint_passes_on_an_empty_scope(self) -> None:
        runner = Replay("good")
        runner.script = [{"op": "create"}, {"op": "install"}]
        runner.script += [{"op": "health", "file": "health-empty.json"}]
        runner.script += [{"op": "apps", "status": "FAILED", "stderr": NO_TYPE}]
        runner.script += [{"op": "delete"}, {"op": "delete"}]
        proof = self.prove(
            runner, addons=["vilna-platform"], base="other: 1.0.0\n", head=HEAD_PLUGIN
        )
        self.assertNotIn("install failed", proof.lines[0])

    def test_controller_installed_in_kube_system_is_judged(self) -> None:
        runner = self.polling("health-kube-system.json")
        proof = self.prove(runner, addons=["argo-cd"], base=BASE_X, head=HEAD_X)
        self.assertEqual(proof.lines, ["R5-argo-cd: install failed"])
        self.assertIn("sealed-secrets-controller", json.dumps(proof.steps))

    def test_scoped_drops_platform_objects_and_keeps_the_rest(self) -> None:
        keep = [
            {"kind": "Deployment", "metadata": {"namespace": "argocd", "name": "x"}},
            {
                "kind": "CustomResourceDefinition",
                "metadata": {"name": "rollouts.argoproj.io"},
            },
        ]
        drop = [
            {
                "kind": "Pod",
                "metadata": {"namespace": "kube-system", "name": "coredns-1"},
            },
            {
                "kind": "Deployment",
                "metadata": {"namespace": "kube-system", "name": "traefik"},
            },
            {
                "kind": "CustomResourceDefinition",
                "metadata": {"name": "addons.k3s.cattle.io"},
            },
        ]
        keep.append(
            {
                "kind": "Deployment",
                "metadata": {"namespace": "kube-system", "name": "sealed-secrets"},
            }
        )
        self.assertEqual(
            addon_proof.scoped(drop[:2] + keep + drop[2:] + [{}]), keep + [{}]
        )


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
        runner.script = [{"op": "delete"}, {"op": "delete"}]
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
        self.assertEqual(runner.ops(), ["delete", "delete"])
        self.assertEqual(runner.script, [])
        report = addon_proof.report_of(proof)
        self.assertEqual(report["cleanup"], {"leftovers": []})
        self.assertIn("qa-other-r5", json.dumps(report))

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


class CliCase(ProofCase):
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
        return argv + ["--run", "r1", "--allow-network", *extra]


class CommandLineTests(CliCase):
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
        self.assertEqual(code, 3)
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


def cluster_script(extra: list[dict] | None = None) -> list[dict]:
    """A good ``R5-cluster`` replay, with ``extra`` entries put before the deletes."""
    base = json.loads((RECORDED / "cluster-good.json").read_text(encoding="utf-8"))
    return base[:-2] + (extra or []) + base[-2:]


class ClusterCase(ProofCase):
    def prove_cluster(
        self,
        runner: Replay,
        selected: bool = True,
        upstream: bool = False,
        mode: str = "suc",
    ) -> addon_proof.ClusterProof:
        proof = addon_proof.ClusterProof("r1", self.adapters(runner), mode)
        addon_proof.run_cluster(proof, selected, upstream)
        return proof

    def cluster_runner(self, entries: list[dict]) -> Replay:
        runner = Replay("good")
        runner.script = entries
        return runner

    def never_ready(self, entries: list[dict], file: str, state: str) -> list[dict]:
        wait = []
        for _ in range(80):
            wait += [{"op": "nodes", "file": file}, {"op": "state", "file": state}]
        return entries + wait


class ClusterProofTests(ClusterCase):
    def test_good_run_snapshots_restores_and_upgrades_one_server_at_a_time(
        self,
    ) -> None:
        runner = Replay("cluster-good")

        def slow(op: str, env: dict[str, str]) -> None:
            if op == "create":
                self.clock.now += 42

        runner.hook = slow
        proof = self.prove_cluster(runner)
        report = addon_proof.cluster_report_of(proof)
        self.assertEqual(
            report["lines"],
            ["R5-cluster: snapshot passed, restore passed, upgrade passed (suc)"],
        )
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(
            report["rows"], [{"name": "R5-cluster", "outcome": "passed", "reason": ""}]
        )
        steps = [op for op in runner.ops() if op not in ("nodes", "state")]
        self.assertEqual(
            steps,
            ["create", "snapshot", "restore", "upgrade", "upgrade", "upgrade"]
            + ["delete", "delete"],
        )
        first = runner.calls[0][1]
        self.assertEqual(first["QA_CLUSTER"], "qa-r1-r5c")
        self.assertEqual(first["ADDON"], "cluster")
        self.assertEqual(first["CLUSTER_MODE"], "suc")
        upgrades = [
            env["CLUSTER_SERVER"] for op, env in runner.calls if op == "upgrade"
        ]
        self.assertEqual(upgrades, ["server-0", "server-1", "server-2"])
        self.assertEqual(
            report["fit"],
            {"peak_memory_gb": 3.6, "ready_seconds": 42.0, "leader_changes": 1},
        )
        self.assertEqual(report["timings"]["rows"]["R5-cluster"], 42.0)
        self.assertEqual(report["timings"]["steps"][0]["step"], "single cluster")
        self.assertEqual(report["cleanup"], {"leftovers": []})

    def test_leader_changes_count_only_at_the_settled_reading(self) -> None:
        proof = addon_proof.ClusterProof("r1", self.adapters(Replay("good")), "suc")
        proof.settle()  # no reading yet: nothing to settle
        self.assertEqual(proof.fit()["leader_changes"], 0)
        proof.note(["server-0"], 1.0)
        proof.settle()
        proof.note(["server-1"], 2.0)  # a transient poll during an upgrade
        proof.note(["server-0"], 2.5)
        proof.settle()
        self.assertEqual(proof.fit()["leader_changes"], 0)
        proof.note(["server-0", "server-1"], 3.0)  # two leaders: no single reading
        proof.note(["server-2"], 3.0)
        proof.settle()
        self.assertEqual(proof.fit()["leader_changes"], 1)
        self.assertEqual(proof.fit()["peak_memory_gb"], 3.0)
        proof.settle()
        self.assertEqual(proof.fit()["leader_changes"], 1)

    def test_image_mode_is_passed_to_every_call(self) -> None:
        runner = Replay("cluster-good")
        proof = self.prove_cluster(runner, mode="image")
        modes = {env["CLUSTER_MODE"] for op, env in runner.calls if op == "snapshot"}
        self.assertEqual(modes, {"image"})
        self.assertIn("(image)", proof.lines[0])

    def test_server_that_goes_not_ready_fails_the_row(self) -> None:
        script = json.loads((RECORDED / "cluster-good.json").read_text())
        head = [e for e in script if e["op"] != "delete"][:12]  # up to upgrade 0
        head += [{"op": "upgrade"}]
        runner = self.cluster_runner(
            self.never_ready(head, "nodes-notready.json", "state-b.json")
            + [{"op": "delete"}, {"op": "delete"}]
        )
        report = addon_proof.cluster_report_of(self.prove_cluster(runner))
        self.assertEqual(
            report["lines"], ["R5-cluster: failed at wait upgrade server-1"]
        )
        self.assertEqual(report["status"], "FAILED")
        self.assertIn("Node -/k3d-qa-r1-r5c-server-1: not ready", json.dumps(report))
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])

    def test_two_leaders_fail_the_step(self) -> None:
        two = json.dumps({"leaders": ["a", "b"], "memory_gb": 1})
        runner = self.cluster_runner([{"op": "create"}])
        original = runner.__call__

        def call(op: str, env: dict[str, str], timeout: int) -> qa_gates.ExecResult:
            if op == "state":
                return qa_gates.ExecResult(0, record(stdout=two), "")
            if op == "nodes":
                text = (RECORDED / "nodes-ready.json").read_text(encoding="utf-8")
                return qa_gates.ExecResult(0, record(stdout=text), "")
            return original(op, env, timeout)

        runner.script = [{"op": "create"}, {"op": "delete"}, {"op": "delete"}]
        proof = addon_proof.ClusterProof("r1", self.adapters(runner), "suc")
        proof.adapters = proof.adapters._replace(runner=call)  # type: ignore[arg-type]
        addon_proof.run_cluster(proof, True, False)
        self.assertEqual(proof.lines, ["R5-cluster: failed at wait create"])
        self.assertIn(
            "2 etcd leaders", json.dumps(addon_proof.cluster_report_of(proof))
        )

    def test_missing_node_fails_the_step(self) -> None:
        runner = Replay("cluster-good")
        original = runner.__call__

        def call(op: str, env: dict[str, str], timeout: int) -> qa_gates.ExecResult:
            if op == "nodes":
                data = json.loads((RECORDED / "nodes-ready.json").read_text())
                data["items"].pop()
                return qa_gates.ExecResult(0, record(stdout=json.dumps(data)), "")
            if op == "state":
                return original("state", env, timeout)
            return original(op, env, timeout)

        runner.script = [{"op": "create"}] + [
            {"op": "state", "file": "state-a.json"} for _ in range(80)
        ]
        runner.script += [{"op": "delete"}, {"op": "delete"}]
        proof = addon_proof.ClusterProof("r1", self.adapters(runner), "suc")
        proof.adapters = proof.adapters._replace(runner=call)  # type: ignore[arg-type]
        addon_proof.run_cluster(proof, True, False)
        self.assertIn("2/3 nodes", json.dumps(addon_proof.cluster_report_of(proof)))

    def test_bad_state_outputs_fail(self) -> None:
        bad = [
            "not json",
            "{}",
            '{"leaders": 3, "memory_gb": 1}',
            '{"leaders": ["a"], "memory_gb": NaN}',
            '{"leaders": ["a"], "memory_gb": Infinity}',
        ]
        for text in bad:
            runner = Replay("cluster-good")
            original = runner.__call__

            def call(op, env, timeout, text=text, original=original):  # noqa: ANN001
                if op == "state":
                    return qa_gates.ExecResult(0, record(stdout=text), "")
                return original(op, env, timeout)

            runner.script = [
                {"op": "create"},
                {"op": "nodes", "file": "nodes-ready.json"},
                {"op": "delete"},
                {"op": "delete"},
            ]
            proof = addon_proof.ClusterProof("r1", self.adapters(runner), "suc")
            proof.adapters = proof.adapters._replace(runner=call)
            addon_proof.run_cluster(proof, True, False)
            self.assertEqual(proof.lines, ["R5-cluster: failed at wait create"], text)
            self.assertIn("state output is not", json.dumps(proof.steps))

    def test_failing_nodes_and_state_calls_are_reported(self) -> None:
        for failing in ("nodes", "state"):
            entries: list[dict] = [{"op": "create"}]
            if failing == "state":
                entries.append({"op": "nodes", "file": "nodes-ready.json"})
            entries += [{"op": failing, "status": "TIMEOUT"}]
            runner = self.cluster_runner(entries + [{"op": "delete"}, {"op": "delete"}])
            report = addon_proof.cluster_report_of(self.prove_cluster(runner))
            self.assertEqual(report["lines"], ["R5-cluster: not run (timeout)"])
            self.assertEqual(report["status"], "ESCALATED")

    def test_create_that_times_out_is_not_run(self) -> None:
        runner = self.cluster_runner(
            [{"op": "create", "status": "TIMEOUT"}, {"op": "delete"}, {"op": "delete"}]
        )
        report = addon_proof.cluster_report_of(self.prove_cluster(runner))
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(report["rows"][0]["reason"], "timeout")

    def test_failed_snapshot_fails_the_row_and_still_deletes(self) -> None:
        entries = [{"op": "create"}]
        entries += [
            {"op": "nodes", "file": "nodes-ready.json"},
            {"op": "state", "file": "state-a.json"},
            {"op": "snapshot", "status": "FAILED"},
            {"op": "delete"},
            {"op": "delete"},
        ]
        runner = self.cluster_runner(entries)
        proof = self.prove_cluster(runner)
        self.assertEqual(proof.lines, ["R5-cluster: failed at addon_proof snapshot"])
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])

    def test_foreign_cluster_stops_the_proof(self) -> None:
        self.left = [["cluster qa-r1-a"], []]
        runner = self.cluster_runner([{"op": "delete"}, {"op": "delete"}])
        report = addon_proof.cluster_report_of(self.prove_cluster(runner))
        self.assertEqual(report["lines"], ["R5-cluster: failed at single cluster"])
        self.assertEqual(runner.ops(), ["delete", "delete"])
        self.assertEqual(report["cleanup"], {"leftovers": []})

    def test_leftover_after_the_sweep_fails_the_run(self) -> None:
        self.left = [[], ["cluster qa-r1-r5c"]]
        report = addon_proof.cluster_report_of(
            self.prove_cluster(Replay("cluster-good"))
        )
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(report["rows"][0]["outcome"], "failed")

    def test_failed_delete_shows_in_the_line(self) -> None:
        script = cluster_script()[:-2] + [{"op": "delete", "status": "FAILED"}]
        runner = self.cluster_runner(script + [{"op": "delete"}])
        proof = self.prove_cluster(runner)
        self.assertTrue(proof.lines[0].endswith(", cleanup failed"))

    def test_signal_ends_the_run_and_cleans_up(self) -> None:
        runner = Replay("cluster-good")

        def stop(op: str, env: dict[str, str]) -> None:
            if op == "snapshot":
                raise qa_gates.Terminated(15)

        runner.hook = stop
        proof = self.prove_cluster(runner)
        self.assertEqual(
            proof.lines, ["R5-cluster: failed (ended by a termination signal)"]
        )
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])

    def test_not_selected_runs_nothing(self) -> None:
        runner = Replay("cluster-good")
        proof = self.prove_cluster(runner, selected=False)
        report = addon_proof.cluster_report_of(proof)
        self.assertEqual((runner.calls, report["rows"]), ([], []))
        self.assertEqual(report["status"], "PASS")
        self.assertIn("not selected", report["degrade_notes"][0])

    def test_upstream_failure_and_missing_engine_are_not_run(self) -> None:
        runner = Replay("cluster-good")
        proof = self.prove_cluster(runner, upstream=True)
        self.assertEqual(proof.lines, ["R5-cluster: not run (upstream gate failed)"])
        self.engine = False
        proof = self.prove_cluster(runner)
        self.assertEqual(proof.lines, ["R5-cluster: not run (no container engine)"])
        report = addon_proof.cluster_report_of(proof)
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(runner.calls, [])

    def test_cluster_selected_follows_the_proof_field(self) -> None:
        yes = {"components": [{"id": "C-05", "proof": ["G7-host", "R5-cluster"]}]}
        no = {"components": [{"id": "C-16", "proof": ["R5"]}]}
        self.assertTrue(addon_proof.cluster_selected(yes))
        self.assertFalse(addon_proof.cluster_selected(no))
        for bad in ({}, [], {"components": 3}):
            with self.assertRaises(ValueError):
                addon_proof.cluster_selected(bad)


class ClusterCommandTests(CliCase):
    def select(self, proof: list[str]) -> None:
        select = {"components": [{"id": "C-05", "proof": proof}]}
        Path(self.selection).write_text(json.dumps(select), encoding="utf-8")

    def cluster_argv(self, *extra: str) -> list[str]:
        base = ["cluster", "--selection", self.selection, "--repo", str(self.root)]
        return base + ["--run", "r1", "--allow-network", *extra]

    def test_cluster_prints_the_line_and_writes_the_ledger(self) -> None:
        self.select(["R5-cluster"])
        code, out, _ = self.main(
            self.cluster_argv("--mode", "image"), Replay("cluster-good")
        )
        self.assertEqual(code, 0, out)
        self.assertIn("R5-cluster: snapshot passed", out.splitlines()[0])
        ledger = self.root / qa_gates.LEDGER_DIR / "r5-cluster.json"
        self.assertEqual(json.loads(ledger.read_text())["mode"], "image")

    def test_cluster_not_selected_exits_0(self) -> None:
        self.select(["R5"])
        runner = Replay("cluster-good")
        code, out, _ = self.main(self.cluster_argv(), runner)
        self.assertEqual((code, runner.calls), (0, []))
        self.assertIn("not selected", out)
        self.assertEqual(out.splitlines()[0], "R5-cluster: not run (not applicable)")

    def test_unrun_cluster_ledgers_measure_without_a_fit(self) -> None:
        ledger = self.root / qa_gates.LEDGER_DIR / "r5-cluster.json"
        self.select(["R5"])
        code, _, _ = self.main(self.cluster_argv(), Replay("cluster-good"))
        self.assertEqual(code, 0)
        self.assertIsNone(json.loads(ledger.read_text())["fit"])
        code, out, _ = self.main(["measure", "--ledger", str(ledger)])
        self.assertEqual(code, 0, out)
        self.assertNotIn("OVER", out)
        self.select(["R5-cluster"])
        self.engine = False
        code, _, _ = self.main(self.cluster_argv(), Replay("cluster-good"))
        self.assertEqual(code, 3)
        self.assertIsNone(json.loads(ledger.read_text())["fit"])
        code, out, _ = self.main(["measure", "--ledger", str(ledger)])
        self.assertEqual(code, 0, out)
        self.assertNotIn("None", out)

    def test_failed_static_ledger_stops_the_cluster_proof(self) -> None:
        self.select(["R5-cluster"])
        rows = [{"name": "G2", "outcome": "failed", "reason": ""}]
        ledger = self.write("static.json", json.dumps({"rows": rows}))
        code, out, _ = self.main(
            self.cluster_argv("--static-ledger", ledger), Replay("cluster-good")
        )
        self.assertEqual(code, 3)
        self.assertIn("not run (upstream gate failed)", out)

    def test_a_failed_cluster_proof_exits_1(self) -> None:
        self.select(["R5-cluster"])
        runner = Replay("cluster-good")

        def stop(op: str, env: dict[str, str]) -> None:
            if op == "snapshot":
                raise qa_gates.Terminated(15)

        runner.hook = stop
        code, _, _ = self.main(self.cluster_argv(), runner)
        self.assertEqual(code, 1)

    def test_exit_code_maps_the_status(self) -> None:
        self.assertEqual(
            [addon_proof.exit_code(s) for s in ("PASS", "FAILED", "ESCALATED")],
            [0, 1, 3],
        )

    def test_cluster_and_run_refuse_without_the_network_flag(self) -> None:
        self.select(["R5-cluster"])
        for argv in (self.cluster_argv(), self.run_argv()):
            bare = [a for a in argv if a != "--allow-network"]
            code, out, err = self.main(bare, Replay("cluster-good"))
            self.assertEqual((code, out), (2, ""), bare[0])
            self.assertIn("--allow-network", err)

    def test_cluster_usage_errors_exit_2(self) -> None:
        self.select(["R5-cluster"])
        bad = self.write("bad.json", "{")
        for argv in (
            self.cluster_argv("--run", "Bad Run"),
            [
                "cluster",
                "--selection",
                bad,
                "--repo",
                str(self.root),
                "--allow-network",
            ],
        ):
            code, _, err = self.main(argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("error:", err)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            addon_proof.main(self.cluster_argv("--mode", "other"))


class MeasureTests(CliCase):
    def ledger(self, name: str, rows: dict, steps: list | None = None, **extra) -> str:  # noqa: ANN003
        timings = {"steps": steps if steps is not None else [], "rows": rows}
        return self.write(name, json.dumps({"timings": timings, **extra}))

    def good_fit(self) -> dict:
        return {"peak_memory_gb": 3.6, "ready_seconds": 120.0, "leader_changes": 1}

    def test_measure_prints_every_step_and_row_and_exits_0_within_budgets(self) -> None:
        step = {"row": "R5-cluster", "step": "restore", "seconds": 61.5}
        first = self.ledger(
            "a.json", {"R5-cluster": 300.0}, [step], fit=self.good_fit()
        )
        second = self.ledger("b.json", {"R7": 600})
        code, out, _ = self.main(["measure", "--ledger", first, "--ledger", second])
        self.assertEqual(code, 0, out)
        self.assertIn("R5-cluster / restore: 61.5 s", out)
        self.assertIn("row R7: 600.0 s", out)
        self.assertIn("total: 900.0 s of 9000 s", out)
        self.assertIn("R7: 600.0 s of 720 s", out)
        self.assertIn("runner fit:", out)
        self.assertEqual(json.loads(out[out.index("\n{\n") :])["over"], [])

    def test_a_row_in_several_ledgers_is_added_up(self) -> None:
        first = self.ledger("a.json", {"R5-argo": 5000, "R4": 2000})
        second = self.ledger("b.json", {"R6": 2000, "R4": 2000})
        code, out, _ = self.main(["measure", "--ledger", first, "--ledger", second])
        self.assertEqual(code, 1, out)
        self.assertIn("row R4: 4000.0 s", out)
        self.assertIn("total: 11000.0 s of 9000 s", out)
        self.assertIn("OVER: total 11000.0 s is above max_qa_minutes 150", out)

    def test_the_same_ledger_twice_is_refused(self) -> None:
        one = self.ledger("a.json", {"R5-argo": 5000})
        code, _, err = self.main(["measure", "--ledger", one, "--ledger", one])
        self.assertEqual(code, 2)
        self.assertIn("given twice", err)

    def test_total_above_max_qa_minutes_exits_1(self) -> None:
        big = self.ledger("a.json", {"R5-cluster": 9001})
        code, out, _ = self.main(["measure", "--ledger", big])
        self.assertEqual(code, 1)
        self.assertIn("OVER: total 9001.0 s is above max_qa_minutes 150", out)
        self.assertIn("R7: not measured", out)

    def test_profile_limit_is_read(self) -> None:
        profile = self.write("p.yml", "quality:\n  max_qa_minutes: 1\n")
        small = self.ledger("a.json", {"R1": 61})
        code, out, _ = self.main(["measure", "--ledger", small, "--profile", profile])
        self.assertEqual(code, 1)
        self.assertIn("max_qa_minutes 1", out)

    def fit_run(self, profile_text: str | None, samples: str, host: tuple) -> tuple:
        ledger = self.ledger("fit.json", {"R5": 10})
        mem = self.write("mem.txt", samples)
        args = ["measure", "--ledger", ledger, "--mem-file", mem]
        if profile_text is not None:
            args += ["--profile", self.write("rp.yml", profile_text)]
        with unittest.mock.patch.object(
            addon_proof, "host_resources", return_value=host
        ):
            return self.main(args)

    def test_runner_fit_passes_when_the_host_and_the_peak_fit(self) -> None:
        text = "runner:\n  vcpu: 4\n  memory_gb: 16\n"
        code, out, _ = self.fit_run(text, "1048576\n2097152\n", (4, 15.6))
        self.assertEqual(code, 0, out)
        self.assertIn("runner: 4 vCPU, 15.6 GB; declared 4 vCPU, 16 GB", out)
        self.assertIn("peak memory of the job: 2.0 GB", out)

    def test_runner_fit_is_over_for_a_small_host_or_a_high_peak(self) -> None:
        text = "runner:\n  vcpu: 4\n  memory_gb: 16\n"
        for host, samples in (
            ((2, 16.0), "1\n"),
            ((4, 8.0), "1\n"),
            ((4, 16.0), "20971520\n"),
        ):
            code, out, _ = self.fit_run(text, samples, host)
            self.assertEqual(code, 1, out)
            self.assertIn("OVER: the hosted runner does not fit", out)

    def test_runner_fit_judges_the_twelve_gb_peak_of_the_rule(self) -> None:
        text = "runner:\n  vcpu: 4\n  memory_gb: 16\n"
        code, out, _ = self.fit_run(text, "12582912\n", (4, 16.0))
        self.assertEqual(code, 0, out)
        code, out, _ = self.fit_run(text, "12713984\n", (4, 16.0))
        self.assertEqual(code, 1, out)
        self.assertIn("rule: at most 12 GB", out)

    def test_runner_fit_rejects_a_boolean_runner_value(self) -> None:
        for text in (
            "runner:\n  vcpu: true\n  memory_gb: 16\n",
            "runner:\n  vcpu: 4\n  memory_gb: false\n",
        ):
            code, out, _ = self.fit_run(text, "1\n", (4, 16.0))
            self.assertEqual(code, 1, out)
            self.assertIn("are not declared", out)

    def test_runner_fit_needs_a_declared_runner(self) -> None:
        for text in (None, "quality:\n  max_qa_minutes: 150\n", "runner:\n  vcpu: 4\n"):
            code, out, _ = self.fit_run(text, "", (4, 16.0))
            self.assertEqual(code, 1, out)
            self.assertIn(
                "OVER: runner.vcpu and runner.memory_gb are not declared", out
            )

    def test_host_resources_reads_the_cpu_count_and_the_total_memory(self) -> None:
        meminfo = "MemTotal:  16777216 kB\nMemFree: 1 kB\n"
        opener = unittest.mock.mock_open(read_data=meminfo)
        with unittest.mock.patch("builtins.open", opener):
            with unittest.mock.patch.object(
                addon_proof.os, "cpu_count", return_value=None
            ):
                self.assertEqual(addon_proof.host_resources(), (0, 16.0))

    def test_r7_above_twelve_minutes_exits_1(self) -> None:
        slow = self.ledger("a.json", {"R7": 721})
        code, out, _ = self.main(["measure", "--ledger", slow])
        self.assertEqual(code, 1)
        self.assertIn("OVER: R7 721.0 s is above its 12 minute budget", out)

    def test_a_nan_or_infinite_number_is_refused(self) -> None:
        for token in ("NaN", "Infinity"):
            path = self.write(
                "nan.json",
                '{"timings": {"steps": [], "rows": {"R5": %s}}}' % token,
            )
            code, _, err = self.main(["measure", "--ledger", path])
            self.assertEqual(code, 2, token)
            self.assertIn("number of seconds", err)

    def test_a_non_finite_fit_value_is_over(self) -> None:
        nan = float("nan")
        over = addon_proof._fit_over(
            {"peak_memory_gb": nan, "ready_seconds": nan, "leader_changes": 0}
        )
        self.assertEqual(len(over), 2)

    def test_runner_fit_rule_is_judged(self) -> None:
        bad = {"peak_memory_gb": 12.5, "ready_seconds": 301, "leader_changes": 2}
        path = self.ledger("a.json", {"R5-cluster": 1}, fit=bad)
        code, out, _ = self.main(["measure", "--ledger", path])
        self.assertEqual(code, 1)
        for text in ("peak memory 12.5 GB", "Ready time 301 s", "2 etcd leader"):
            self.assertIn(text, out)
        empty = {"peak_memory_gb": None, "ready_seconds": None, "leader_changes": None}
        path = self.ledger("b.json", {"R5-cluster": 1}, fit=empty)
        code, out, _ = self.main(["measure", "--ledger", path])
        self.assertEqual(code, 1)
        self.assertIn("Ready time is not a number", out)
        self.assertNotIn("None s", out)

    def test_unreadable_ledgers_exit_2(self) -> None:
        cases = {
            "list": "[]",
            "notimings": "{}",
            "norows": json.dumps({"timings": {"steps": []}}),
            "badstep": json.dumps({"timings": {"steps": [3], "rows": {}}}),
            "badseconds": json.dumps(
                {"timings": {"steps": [{"seconds": "x"}], "rows": {}}}
            ),
            "badrow": json.dumps({"timings": {"steps": [], "rows": {"R1": -1}}}),
            "booleanrow": json.dumps({"timings": {"steps": [], "rows": {"R1": True}}}),
            "broken": "{",
        }
        for name, text in cases.items():
            code, _, err = self.main(["measure", "--ledger", self.write(name, text)])
            self.assertEqual(code, 2, name)
            self.assertIn("error:", err)

    def test_run_ledgers_carry_timings_that_measure_reads(self) -> None:
        argv = self.run_argv("--base-versions", self.base, "--head-versions", self.head)
        self.main(argv, Replay("good"))
        ledger = str(self.root / qa_gates.LEDGER_DIR / "r5.json")
        code, out, _ = self.main(["measure", "--ledger", ledger])
        self.assertEqual(code, 0, out)
        self.assertIn("row R5-cert-manager:", out)
        self.assertIn("R5-cert-manager / wait upgrade:", out)

    def test_timings_of_sums_the_steps_of_a_row(self) -> None:
        timings = [("R1", "a", 1.04), ("R1", "b", 2.0), ("R2", "c", 3.0)]
        result = addon_proof.timings_of(timings)
        self.assertEqual(result["rows"], {"R1": 3.0, "R2": 3.0})
        self.assertEqual(result["steps"][0], {"row": "R1", "step": "a", "seconds": 1.0})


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
        with unittest.mock.patch.object(qa_gates, "launch_call", launch):
            runner("snapshot", {**env, "ADDON": "cluster"}, 60)
            runner("nodes", {**env, "QA_CLUSTER": "qa-r1-r5c"}, 60)
        self.assertIn("exec", launched[3][0])
        self.assertIn("get", launched[4][0])
        self.assertEqual(launched[4][0][-3:], ["nodes", "-o", "json"])


if __name__ == "__main__":
    unittest.main()
