"""Tests of the R6 data-tier proof (Story 8.18): outputs, findings, selection."""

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
import datatier_proof  # noqa: E402
import devops  # noqa: E402
import qa_gates  # noqa: E402
import validate_profile  # noqa: E402

VALID = PLUGIN / "tests" / "fixtures" / "profiles" / "valid.yml"
SCRIPT = PLUGIN / "scripts" / "datatier_proof.py"
ROWS = list(range(1, 6))

GOOD = {
    "pooler": {"instances": 2, "via_pooler": True, "queries_ok": True},
    "failover": {
        "instances": 3,
        "synchronous": True,
        "promoted": True,
        "committed": ROWS,
        "survivors": ROWS,
    },
    "pitr": {"expected": ROWS, "restored": ROWS},
    "kafka": {"min_isr": 2, "acks": "all", "sent": ROWS, "consumed": ROWS},
    "valkey": {
        "targets": [
            {
                "name": "valkey",
                "method": "sentinel",
                "replicas": 1,
                "written": ["a", "b"],
                "on_replica": ["a", "b"],
            },
            {
                "name": "valkey-history",
                "method": "scripted",
                "replicas": 1,
                "written": ["h"],
                "on_replica": ["h"],
            },
        ]
    },
}


def altered(name: str, **changes: object) -> dict:
    return {**GOOD[name], **changes}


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
        status = self.status.get((op, env["DATATIER_PROOF"]), "COMPLETED")
        text = self.outputs.get(env["DATATIER_PROOF"], "") if op == "prove" else ""
        return qa_gates.ExecResult(
            0 if status == "COMPLETED" else 1, record(status, text), ""
        )

    def proved(self) -> list[str]:
        return [env["DATATIER_PROOF"] for op, env in self.calls if op == "prove"]

    def ops(self) -> list[str]:
        return [op for op, _ in self.calls]


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def selection(*ids: str) -> dict:
    return {"components": [{"id": i, "proof": ["R6"]} for i in ids]}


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
        self, runner: Fake, proofs: list[str], upstream: bool = False
    ) -> datatier_proof.DataProof:
        proof = datatier_proof.DataProof("r1", self.adapters(runner), proofs)
        datatier_proof.run_proof(proof, upstream)
        return proof

    def report(self, runner: Fake, proofs: list[str]) -> dict:
        return datatier_proof.report_of(self.prove(runner, proofs))

    def failing(self, name: str, finding: str, **changes: object) -> None:
        report = self.report(Fake({name: altered(name, **changes)}), [name])
        self.assertEqual(report["status"], "FAILED")
        self.assertIn(finding, report["lines"][1])
        self.assertIn(finding, json.dumps(report["findings"]))


class GoodProofTests(ProofCase):
    def test_every_good_record_passes_and_the_cluster_is_deleted(self) -> None:
        runner = Fake()
        names = list(datatier_proof.PROOF_ORDER)
        report = self.report(runner, names)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(
            report["lines"],
            ["R6: passed"] + [f"R6-{name}: passed" for name in names],
        )
        self.assertEqual(runner.ops(), ["create", *["prove"] * 5, "delete", "delete"])
        self.assertEqual(runner.calls[0][1]["QA_CLUSTER"], "qa-r1-r6")
        self.assertEqual(runner.calls[0][1]["QA_LABEL"], "vilna.io/qa-run=r1")
        self.assertEqual(report["cleanup"], {"leftovers": []})
        self.assertIn("Contabo disks", report["scope_note"])
        self.assertIn("Story 8.13", report["scope_note"])

    def test_timings_are_recorded_for_the_row(self) -> None:
        report = self.report(Fake(), ["pitr"])
        self.assertIn("R6", report["timings"]["rows"])
        labels = [e["step"] for e in report["timings"]["steps"]]
        self.assertIn("datatier_proof prove pitr", labels)

    def test_single_instance_record_must_still_be_complete(self) -> None:
        verdict = datatier_proof.judge("failover", json.dumps({"instances": 1}))
        self.assertEqual(verdict.outcome, qa_gates.FAILED)
        self.assertEqual(verdict.findings, [datatier_proof.MALFORMED])

    def test_single_instance_spec_skips_failover_and_pitr_still_runs(self) -> None:
        runner = Fake({"failover": altered("failover", instances=1)})
        report = self.report(runner, ["failover", "pitr"])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(
            report["lines"][1:],
            ["R6-failover: n/a (single instance)", "R6-pitr: passed"],
        )
        self.assertEqual(runner.proved(), ["failover", "pitr"])


class FaultInjectionTests(ProofCase):
    def test_asynchronous_standby_that_loses_a_row_fails(self) -> None:
        self.failing(
            "failover",
            "asynchronous-standby",
            synchronous=False,
            survivors=ROWS[:-1],
        )
        self.failing("failover", "committed-row-lost", survivors=ROWS[:-1])

    def test_standby_that_is_not_promoted_and_empty_writes_fail(self) -> None:
        self.failing("failover", "standby-not-promoted", promoted=False)
        self.failing("failover", "no-committed-rows", committed=[], survivors=[])

    def test_pitr_that_restores_a_row_after_the_target_fails(self) -> None:
        self.failing("pitr", "row-after-target", restored=[*ROWS, 6])
        self.failing("pitr", "row-missing", restored=ROWS[:-1])
        self.failing("pitr", "row-duplicated", restored=[*ROWS, ROWS[0]])
        self.failing("pitr", "no-rows-before-target", expected=[], restored=[])

    def test_min_isr_one_that_loses_a_message_fails(self) -> None:
        self.failing("kafka", "min-isr-below-2", min_isr=1, consumed=ROWS[:-1])
        self.failing("kafka", "message-lost", consumed=ROWS[:-1])
        self.failing("kafka", "message-not-sent", consumed=[*ROWS[:-1], 99])
        self.failing("kafka", "acks-not-all", acks="1")
        self.failing("kafka", "message-duplicated", consumed=[*ROWS, 1])
        self.failing("kafka", "no-messages", sent=[], consumed=[])

    def test_kafka_repeated_payloads_are_judged_as_a_multiset(self) -> None:
        both = {"sent": [1, 1, 2], "consumed": [1, 1, 2]}
        self.assertEqual(
            datatier_proof.judge_kafka(altered("kafka", **both)).outcome, "passed"
        )
        self.failing("kafka", "message-duplicated", sent=[1, 2], consumed=[1, 1, 2])

    def test_valkey_without_a_replica_fails(self) -> None:
        for field, finding in (
            ("replicas", "no-replica:valkey"),
            ("method", "method-mismatch:valkey"),
            ("written", "no-keys:valkey"),
            ("on_replica", "key-missing:valkey"),
        ):
            bad = json.loads(json.dumps(GOOD["valkey"]))
            bad["targets"][0][field] = {
                "replicas": 0,
                "method": "scripted",
                "written": [],
                "on_replica": ["a"],
            }[field]
            self.failing("valkey", finding, targets=bad["targets"])

    def test_valkey_missing_a_target_and_junk_targets_fail(self) -> None:
        only = GOOD["valkey"]["targets"][:1]
        self.failing("valkey", "target-missing:valkey-history", targets=only)
        self.failing(
            "valkey",
            "target-missing:valkey",
            targets=[1, *GOOD["valkey"]["targets"][1:]],
        )

    def test_pooler_findings(self) -> None:
        self.failing("pooler", "no-pooler", instances=0)
        self.failing("pooler", "bypassed-pooler", via_pooler=False)
        self.failing("pooler", "query-failed", queries_ok=False)

    def test_malformed_records_fail_closed(self) -> None:
        cases = [
            "not json",
            "[1]",
            json.dumps({}),
            json.dumps(altered("failover", synchronous="yes")),
            json.dumps(altered("failover", committed="rows")),
            json.dumps(altered("kafka", min_isr=True)),
            json.dumps(altered("kafka", min_isr="2")),
            json.dumps(altered("failover", instances=0)),
            "",
        ]
        for text in cases:
            name = "kafka" if "min_isr" in text else "failover"
            report = self.report(Fake({name: text}), [name])
            self.assertEqual(report["status"], "FAILED", text)
            self.assertIn("malformed-output", report["lines"][1])

    def test_record_is_the_last_non_empty_line_of_the_output(self) -> None:
        text = "+ prove pitr\n" + json.dumps(GOOD["pitr"]) + "\n\n"
        report = self.report(Fake({"pitr": text}), ["pitr"])
        self.assertEqual(report["status"], "PASS")

    def test_a_failed_proof_does_not_stop_the_next_one(self) -> None:
        runner = Fake({"pooler": altered("pooler", instances=0)})
        report = self.report(runner, ["pooler", "failover"])
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(runner.proved(), ["pooler", "failover"])
        self.assertEqual(report["lines"][2], "R6-failover: passed")


class SelectionTests(ProofCase):
    def test_pooler_only_runs_the_pooler_and_failover_proofs(self) -> None:
        names = datatier_proof.selected_proofs(selection("C-30"))
        self.assertEqual(names, ["pooler", "failover"])
        runner = Fake()
        self.report(runner, names)
        self.assertEqual(runner.proved(), ["pooler", "failover"])

    def test_each_component_selects_its_own_proofs(self) -> None:
        expected = {
            "C-29": ["failover", "pitr"],
            "C-31": ["pitr"],
            "C-32": ["kafka"],
            "C-33": ["valkey"],
        }
        for ident, names in expected.items():
            self.assertEqual(datatier_proof.selected_proofs(selection(ident)), names)
        both = selection("C-33", "C-29", "C-30")
        self.assertEqual(
            datatier_proof.selected_proofs(both),
            ["pooler", "failover", "pitr", "valkey"],
        )

    def test_selection_ignores_components_without_r6(self) -> None:
        other = {"components": [{"id": "C-16", "proof": ["G2 R5"]}]}
        self.assertEqual(datatier_proof.selected_proofs(other), [])

    def test_bad_selections_are_refused(self) -> None:
        for bad in ([], {"components": 1}, {"nothing": []}, selection("C-99")):
            with self.assertRaises(ValueError):
                datatier_proof.selected_proofs(bad)

    def test_untouched_data_tier_is_not_run_not_applicable(self) -> None:
        runner = Fake()
        proof = self.prove(runner, [])
        report = datatier_proof.report_of(proof)
        self.assertEqual(report["lines"], ["R6: not run (not applicable)"])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(runner.calls, [])
        self.assertIn("not applicable", report["degrade_notes"][0])

    def test_real_catalog_selects_the_data_tier_components(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            changes = Path(tmp) / "changes.txt"
            for text, expected in (
                ("docs/readme.md\n", []),
                ("platform/addons/cloudnative-pg/values.yaml\n", ["failover", "pitr"]),
            ):
                changes.write_text(text, encoding="utf-8")
                out = io.StringIO()
                with (
                    contextlib.redirect_stdout(out),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    component_catalog.main(["select", "--changes", str(changes)])
                names = datatier_proof.selected_proofs(json.loads(out.getvalue()))
                self.assertEqual(names, expected)


class RequiredRowTests(ProofCase):
    def test_chain_without_proofs_only_creates_the_cluster(self) -> None:
        runner = Fake()
        proof = datatier_proof.DataProof("r1", self.adapters(runner), [])
        steps = datatier_proof._chain(proof, 1000.0)
        self.assertEqual([s.outcome for s in steps], ["passed", "passed"])
        self.assertEqual(runner.ops(), ["create"])

    def test_upstream_gate_failed_starts_nothing(self) -> None:
        runner = Fake()
        proof = self.prove(runner, ["pitr"], upstream=True)
        report = datatier_proof.report_of(proof)
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(report["lines"][0], "R6: not run (upstream gate failed)")
        self.assertEqual(report["lines"][1], "R6-pitr: not run (upstream gate failed)")
        self.assertEqual(runner.calls, [])

    def test_no_container_engine(self) -> None:
        self.engine = False
        runner = Fake()
        report = datatier_proof.report_of(self.prove(runner, ["pitr"]))
        self.assertEqual(
            report["lines"][:2],
            [
                "R6: not run (no container engine)",
                "R6-pitr: not run (no container engine)",
            ],
        )
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(runner.calls, [])

    def test_prove_call_that_times_out_is_not_run_and_the_rest_wait(self) -> None:
        runner = Fake()
        runner.status[("prove", "failover")] = "TIMEOUT"
        report = self.report(runner, ["failover", "pitr"])
        self.assertEqual(report["status"], "ESCALATED")
        self.assertEqual(report["lines"][0], "R6: not run (timeout)")
        self.assertEqual(report["lines"][2], "R6-pitr: not run (timeout)")
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])

    def test_failed_prove_call_is_a_failed_row(self) -> None:
        runner = Fake()
        runner.status[("prove", "pitr")] = "FAILED"
        report = self.report(runner, ["pitr", "kafka"])
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(report["lines"][1], "R6-pitr: failed (prove step)")
        self.assertEqual(report["lines"][2], "R6-kafka: not run (upstream gate failed)")
        self.assertIn(
            {"name": "R6-pitr", "outcome": "failed", "reason": ""}, report["rows"]
        )

    def test_spent_budget_is_not_run_timeout(self) -> None:
        runner = Fake()

        def slow(op: str, env: dict[str, str]) -> None:
            if op == "create":
                self.clock.now += datatier_proof.PROOF_SECONDS + 1

        runner.hook = slow
        report = self.report(runner, ["pitr"])
        self.assertEqual(report["lines"][0], "R6: not run (timeout)")
        self.assertIn("budget is spent", json.dumps(report["findings"]))

    def test_the_budget_is_25_minutes_for_each_proof(self) -> None:
        self.assertEqual(datatier_proof.PROOF_SECONDS, 25 * 60)

    def test_create_that_fails_stops_the_proofs(self) -> None:
        runner = Fake()
        runner.status[("create", "")] = "FAILED"
        report = self.report(runner, ["pitr"])
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(runner.proved(), [])

    def test_foreign_cluster_stops_the_proof(self) -> None:
        self.left = [["cluster qa-r1-a"], []]
        runner = Fake()
        report = self.report(runner, ["pitr"])
        self.assertEqual(report["status"], "FAILED")
        self.assertNotIn("create", runner.ops()[:1])
        self.assertIn("a run cluster still exists", json.dumps(report["findings"]))


class CleanupTests(ProofCase):
    def test_leftover_after_the_sweep_fails_the_run(self) -> None:
        self.left = [[], ["volume qa-r1-x"]]
        report = self.report(Fake(), ["pitr"])
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(report["lines"][0], "R6: failed")
        self.assertEqual(report["cleanup"], {"leftovers": ["volume qa-r1-x"]})

    def test_signal_ends_the_run_and_cleans_up(self) -> None:
        runner = Fake()

        def stop(op: str, env: dict[str, str]) -> None:
            if op == "prove":
                raise qa_gates.Terminated(15)

        runner.hook = stop
        report = self.report(runner, ["pitr", "kafka"])
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(runner.ops()[-2:], ["delete", "delete"])
        self.assertIn("termination signal", json.dumps(report["findings"]))
        self.assertIn("R6-pitr: not run (timeout)", report["lines"])
        self.assertIn("R6-kafka: not run (timeout)", report["lines"])
        self.assertIn("termination signal ended R6", " ".join(report["degrade_notes"]))

    def test_terminable_turns_one_signal_into_terminated(self) -> None:
        proof = datatier_proof.DataProof("r1", self.adapters(Fake()), [])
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
        self.selection = self.write("selection.json", json.dumps(selection("C-30")))

    def write(self, name: str, text: str) -> str:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def main(self, argv: list[str], runner: Fake | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        use = self.adapters(runner) if runner else None
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = datatier_proof.main(argv, use)
        return code, out.getvalue(), err.getvalue()

    def run_argv(self, *extra: str) -> list[str]:
        argv = ["run", "--selection", self.selection, "--repo", str(self.root)]
        return argv + ["--run", "r1", "--allow-network", *extra]


class CommandLineTests(CliCase):
    def test_unreadable_file_exits_2_with_the_os_error(self) -> None:
        with unittest.mock.patch.object(
            datatier_proof, "_load_selection", side_effect=OSError("denied")
        ):
            code, _, err = self.main(["plan", "--selection", "x"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_plan_prints_the_proofs(self) -> None:
        code, out, _ = self.main(["plan", "--selection", self.selection])
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out), {"proofs": ["pooler", "failover"], "applicable": True}
        )

    def test_run_prints_lines_scope_note_and_writes_the_ledger(self) -> None:
        code, out, _ = self.main(self.run_argv(), Fake())
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith("R6: passed\nR6-pooler: passed\n"))
        self.assertIn("does not prove the Contabo disks or the real R2", out)
        self.assertIn("Story 8.13", out)
        ledger = json.loads(
            (self.root / qa_gates.LEDGER_DIR / "r6.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger["scope"], "R6")

    def test_failed_proof_exits_1(self) -> None:
        runner = Fake({"pooler": altered("pooler", instances=0)})
        code, out, _ = self.main(self.run_argv(), runner)
        self.assertEqual(code, 1)
        self.assertIn("R6-pooler: failed (no-pooler)", out)

    def test_not_run_exits_3_and_names_the_reason_first(self) -> None:
        self.engine = False
        code, out, _ = self.main(self.run_argv(), Fake())
        self.assertEqual(code, 3)
        self.assertEqual(out.splitlines()[0], "R6: not run (no container engine)")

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
        self.assertEqual(out.splitlines()[0], "R6: not run (not applicable)")

    def test_failed_static_ledger_stops_r6(self) -> None:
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
        self.assertIn("failover", out.getvalue())


class RealRunnerTests(unittest.TestCase):
    def test_runner_builds_the_exec_vector_with_the_datatier_key(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        launched: list[tuple[list[str], dict[str, str], Path, int]] = []

        def launch(argv, env, log, timeout):  # noqa: ANN001
            launched.append((argv, env, log, timeout))
            return qa_gates.ExecResult(0, record(), "")

        runner = datatier_proof.make_runner(root, root / "profile.yml", "r1")
        env = {"QA_RUN": "r1", "DATATIER_STEP": "prove", "DATATIER_PROOF": "pitr"}
        gone = {**env, "DATATIER_STEP": "delete", "DATATIER_PROOF": ""}
        with unittest.mock.patch.object(qa_gates, "launch_call", launch):
            runner("prove", env, 120)
            runner("delete", gone, 60)
        self.assertEqual(launched[0][1]["DATATIER_STEP"], "prove")
        self.assertEqual(launched[1][1]["DATATIER_STEP"], "delete")
        argv, full, log, timeout = launched[0]
        self.assertIn("exec", argv)
        self.assertEqual(argv[argv.index("--make-key") + 1], "datatier_proof")
        self.assertEqual(full["DATATIER_PROOF"], "pitr")
        self.assertEqual(timeout, 120 + qa_gates.GRACE_SECONDS)
        self.assertTrue(log.name.startswith("r1-R6-pitr-prove-"))
        self.assertTrue(launched[1][2].name.startswith("r1-R6-cluster-delete-"))


if __name__ == "__main__":
    unittest.main()
