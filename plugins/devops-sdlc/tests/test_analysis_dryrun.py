"""Tests for the rollout analysis dry-run reference engine (Story 3.5)."""

from __future__ import annotations

import io
import json
import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import analysis_dryrun as ad  # noqa: E402

VALID = PLUGIN / "tests" / "fixtures" / "profiles" / "valid.yml"
PROFILE = {"contexts": {"local": ["k3d-*"], "main": ["acme-main"], "rehearsal": []}}
LOCAL = "k3d-dev"
EXPECTED = {"good": "Successful", "bad": "Failed", "nodata": "Inconclusive"}


class FakeCluster:
    """A fake cluster whose AnalysisRun phase follows the probe traffic."""

    def __init__(
        self,
        overrides: dict[str, str] | None = None,
        aborted: bool = True,
        stable: str = "rs-1",
        pending: int = 0,
        abort_lag: int = 0,
    ) -> None:
        self.overrides = overrides or {}
        self.aborted = aborted
        self.stable_after = stable
        self.pending = pending
        self.abort_lag = abort_lag
        self.state_reads = 0
        self.calls: list[str] = []
        self.ratio: float | None = 0.0
        self.case = ""
        self.polls = 0

    def reset_probe(self) -> str:
        self.calls.append("reset")
        return "rs-1"

    def deploy_probe(self, error_ratio):
        self.calls.append(f"deploy:{error_ratio}")
        self.ratio = error_ratio
        self.case = {0.0: "good", 0.5: "bad", None: "nodata"}[error_ratio]

    def await_canary(self) -> None:
        self.calls.append("await-canary")

    def create_analysis_run(self) -> str:
        self.calls.append("run")
        self.polls = 0
        return "run-1"

    def analysis_phase(self, run: str) -> str:
        self.polls += 1
        if self.polls <= self.pending:
            return "Running"
        return self.overrides.get(self.case, EXPECTED[self.case])

    def rollout_state(self) -> ad.RolloutState:
        self.state_reads += 1
        aborted = self.aborted and self.state_reads > self.abort_lag
        return ad.RolloutState(aborted, self.stable_after)

    def cleanup(self) -> None:
        self.calls.append("cleanup")


def run_main(argv, cluster=None):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ad.main(argv, cluster, lambda _s: None)
    return code, out.getvalue(), err.getvalue()


def base_args(*extra: str) -> list[str]:
    return [
        "--context",
        LOCAL,
        "--template-dir",
        "t",
        "--profile",
        str(VALID),
        "--allow-network",
        *extra,
    ]


class EngineTests(unittest.TestCase):
    def test_all_cases_as_expected(self):
        cluster = FakeCluster()
        results, problems = ad.run_cases(cluster, list(EXPECTED), lambda _s: None)
        self.assertEqual(results, EXPECTED)
        self.assertEqual(problems, [])
        self.assertIn("deploy:0.5", cluster.calls)
        self.assertIn("deploy:None", cluster.calls)
        self.assertEqual(cluster.calls[-1], "cleanup")

    def test_the_canary_is_awaited_before_the_analysis_run_is_created(self):
        cluster = FakeCluster()
        ad.run_cases(cluster, ["good"], lambda _s: None)
        calls = cluster.calls
        self.assertLess(calls.index("deploy:0.0"), calls.index("await-canary"))
        self.assertLess(calls.index("await-canary"), calls.index("run"))

    def test_polls_until_terminal_and_sleeps_between(self):
        sleeps: list[float] = []
        cluster = FakeCluster(pending=2)
        results, _ = ad.run_cases(cluster, ["good"], sleeps.append, 7, 5)
        self.assertEqual(results, {"good": "Successful"})
        self.assertEqual(sleeps, [7, 7])

    def test_timeout_when_never_terminal(self):
        sleeps: list[float] = []
        cluster = FakeCluster(pending=99)
        results, problems = ad.run_cases(cluster, ["good"], sleeps.append, 3, 3)
        self.assertEqual(results, {"good": "Timeout"})
        self.assertEqual(sleeps, [3, 3])
        self.assertEqual(problems, ["good: expected Successful, got Timeout"])

    def test_bad_case_that_succeeds_is_named(self):
        cluster = FakeCluster(overrides={"bad": "Successful"})
        results, problems = ad.run_cases(cluster, ["bad"], lambda _s: None)
        self.assertEqual(results, {"bad": "Successful"})
        self.assertEqual(problems, ["bad: expected Failed, got Successful"])

    def test_nodata_case_that_succeeds_is_named(self):
        cluster = FakeCluster(overrides={"nodata": "Successful"})
        _, problems = ad.run_cases(cluster, ["nodata"], lambda _s: None)
        self.assertEqual(problems, ["nodata: expected Inconclusive, got Successful"])

    def test_bad_case_needs_abort(self):
        cluster = FakeCluster(aborted=False)
        _, problems = ad.run_cases(cluster, ["bad"], lambda _s: None)
        self.assertEqual(problems, ["bad: the probe Rollout does not show an abort"])

    def test_bad_case_needs_unchanged_stable_revision(self):
        cluster = FakeCluster(stable="rs-2")
        _, problems = ad.run_cases(cluster, ["bad"], lambda _s: None)
        self.assertEqual(problems, ["bad: the stable revision changed after the abort"])

    def test_cleanup_runs_when_a_call_raises(self):
        cluster = FakeCluster()
        cluster.create_analysis_run = mock.Mock(side_effect=ad.ClusterError("boom"))
        with self.assertRaises(ad.ClusterError):
            ad.run_cases(cluster, ["good"], lambda _s: None)
        self.assertEqual(cluster.calls[-1], "cleanup")

    def test_cleanup_runs_when_an_unexpected_error_or_interrupt_escapes(self):
        for error in (KeyError("shape"), KeyboardInterrupt()):
            cluster = FakeCluster()
            cluster.create_analysis_run = mock.Mock(side_effect=error)
            with self.assertRaises(type(error)):
                ad.run_cases(cluster, ["good"], lambda _s: None)
            self.assertEqual(cluster.calls[-1], "cleanup")


class CleanupMaskingTests(unittest.TestCase):
    def test_a_cleanup_error_does_not_mask_the_first_error(self):
        cluster = FakeCluster()
        cluster.create_analysis_run = mock.Mock(side_effect=ad.ClusterError("first"))
        cluster.cleanup = mock.Mock(side_effect=ad.ClusterError("second"))
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(ad.ClusterError) as raised:
            ad.run_cases(cluster, ["good"], lambda _s: None)
        self.assertEqual(str(raised.exception), "first")
        self.assertIn("cleanup also failed: second", err.getvalue())

    def test_a_cleanup_error_after_success_is_raised(self):
        cluster = FakeCluster()
        cluster.cleanup = mock.Mock(side_effect=ad.ClusterError("only"))
        with self.assertRaises(ad.ClusterError):
            ad.run_cases(cluster, ["good"], lambda _s: None)


class AbortLagTests(unittest.TestCase):
    def test_a_late_abort_is_waited_for(self):
        cluster = FakeCluster(abort_lag=3)
        waits: list[float] = []
        results, problems = ad.run_cases(cluster, ["bad"], waits.append, 2.0, 10)
        self.assertEqual((results, problems), ({"bad": "Failed"}, []))
        self.assertEqual(waits, [2.0, 2.0, 2.0])

    def test_an_abort_that_never_comes_is_a_problem_after_the_bound(self):
        cluster = FakeCluster(aborted=False)
        waits: list[float] = []
        _, problems = ad.run_cases(cluster, ["bad"], waits.append, 1.0, 4)
        self.assertEqual(problems, ["bad: the probe Rollout does not show an abort"])
        self.assertEqual(len(waits), 3)


class MainTests(unittest.TestCase):
    def test_ok_last_line_json(self):
        code, out, _ = run_main(base_args("--cases", "good,bad,nodata"), FakeCluster())
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out.strip().splitlines()[-1]),
            {"command": "rollout-dryrun", "status": "ok", "cases": EXPECTED},
        )

    def test_default_cases_are_all_three(self):
        code, out, _ = run_main(base_args(), FakeCluster())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["cases"], EXPECTED)

    def test_failed_case_exits_one_and_names_it(self):
        cluster = FakeCluster(overrides={"bad": "Successful"})
        code, out, err = run_main(base_args(), cluster)
        self.assertEqual(code, 1)
        last = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(last["status"], "failed")
        self.assertEqual(last["cases"]["bad"], "Successful")
        self.assertEqual(last["failed"], ["bad: expected Failed, got Successful"])
        self.assertIn("FAILED: bad", err)

    def test_cluster_error_exits_one(self):
        cluster = FakeCluster()
        cluster.reset_probe = mock.Mock(side_effect=ad.ClusterError("no cluster"))
        code, out, err = run_main(base_args(), cluster)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["status"], "failed")
        self.assertEqual(json.loads(out)["error"], "no cluster")
        self.assertIn("no cluster", err)

    def test_missing_kubectl_exits_two_as_not_run(self):
        cluster = FakeCluster()
        cluster.reset_probe = mock.Mock(side_effect=ad.ToolMissingError("no kubectl"))
        code, out, err = run_main(base_args(), cluster)
        self.assertEqual(code, 2)
        last = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(last["status"], "not run (tool missing)")
        self.assertEqual(last["cases"], {})
        self.assertIn("not run (tool missing)", err)

    def test_non_local_context_is_refused(self):
        for context in ("acme-main", "unknown-ctx"):
            args = [
                "--context",
                context,
                "--template-dir",
                "t",
                "--profile",
                str(VALID),
                "--allow-network",
            ]
            cluster = FakeCluster()
            code, out, err = run_main(args, cluster)
            self.assertEqual(code, 2)
            last = json.loads(out)
            self.assertEqual((last["status"], last["cases"]), ("failed", {}))
            self.assertIn("not a local context", last["error"])
            self.assertEqual(cluster.calls, [])
            self.assertIn("not a local context", err)

    def test_usage_errors(self):
        for extra in (
            ["--cases", "good,weird"],
            ["--cases", ""],
            ["--cases", "good,"],
            ["--cases", ",good"],
            ["--interval", "0"],
            ["--interval", "31"],
            ["--polls", "0"],
        ):
            code, out, err = run_main(base_args(*extra), FakeCluster())
            self.assertEqual(code, 2, extra)
            self.assertTrue(err)
            self.assertEqual(json.loads(out)["status"], "failed")

    def test_refuses_without_the_network_flag(self):
        args = [a for a in base_args() if a != "--allow-network"]
        cluster = FakeCluster()
        code, out, err = run_main(args, cluster)
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err)
        self.assertEqual(json.loads(out)["status"], "failed")

    def test_missing_required_option_exits_two(self):
        err, out = io.StringIO(), io.StringIO()
        with redirect_stderr(err), redirect_stdout(out):
            self.assertEqual(ad.main(["--cases", "good"]), 2)
        self.assertEqual(json.loads(out.getvalue())["error"], "usage error")

    def test_invalid_profile_exits_one(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = ad.main(
                [
                    "--context",
                    LOCAL,
                    "--template-dir",
                    "t",
                    "--profile",
                    "/nonexistent",
                    "--allow-network",
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: profile", out.getvalue())
        self.assertEqual(
            json.loads(out.getvalue().splitlines()[-1])["status"], "failed"
        )

    def test_default_cluster_is_kubectl_guarded(self):
        seen: list[list[str]] = []

        def runner(argv, stdin):
            seen.append(argv)
            return 0, ""

        with mock.patch.object(ad, "subprocess_runner", runner):
            # a runner default is bound at definition time, so patch the class
            with mock.patch.object(
                ad.KubectlCluster.__init__,
                "__defaults__",
                (runner, ad.TEMPLATE, ad.PROBE_IMAGE),
            ):
                code, _, _ = run_main(base_args("--cases", "good"))
        self.assertEqual(code, 1)  # the empty phase never ends: Timeout
        self.assertTrue(seen)
        self.assertTrue(
            all(argv[:3] == ["kubectl", "--context", LOCAL] for argv in seen)
        )

    def test_script_entrypoint(self):
        with mock.patch.object(sys, "argv", ["analysis_dryrun.py"]):
            with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    runpy.run_path(
                        str(PLUGIN / "scripts" / "analysis_dryrun.py"),
                        run_name="__main__",
                    )
        self.assertEqual(raised.exception.code, 2)


class Recorder:
    """A kubectl runner that records vectors and answers from a table."""

    def __init__(self, answers=None, code: int = 0) -> None:
        self.answers = answers or {}
        self.code = code
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin):
        self.calls.append((argv, stdin))
        for key, value in self.answers.items():
            if key in argv:
                return self.code, value
        return self.code, ""


def kubectl(runner, context: str = LOCAL, profile=PROFILE) -> ad.KubectlCluster:
    if isinstance(runner, Recorder):
        runner.answers = {
            "--dry-run=client": DIR_JSON,
            **runner.answers,
        }
    return ad.KubectlCluster(context, profile, "tmpl", runner)


TEMPLATE_SPEC = {
    "metrics": [
        {
            "name": "error-rate",
            "successCondition": "result[0] < 0.01",
            "provider": {"prometheus": {"query": 'q{service="{{args.service}}"}'}},
        }
    ],
    "args": [
        {"name": "service"},
        {"name": "window", "value": "5m"},
        {"name": "env", "value": "prod"},
    ],
}
TEMPLATE_JSON = json.dumps({"kind": "AnalysisTemplate", "spec": TEMPLATE_SPEC})
DIR_JSON = json.dumps(
    {
        "apiVersion": "v1",
        "kind": "List",
        "items": [
            {
                "apiVersion": "argoproj.io/v1alpha1",
                "kind": "AnalysisTemplate",
                "metadata": {"name": "error-rate", "namespace": "other"},
                "spec": TEMPLATE_SPEC,
            },
            {"kind": "ConfigMap", "metadata": {"name": "ignored"}},
        ],
    }
)


class KubectlClusterTests(unittest.TestCase):
    def test_reset_probe_applies_templates_once_and_returns_stable(self):
        state = json.dumps({"status": {"stableRS": "abc", "abort": False}})
        runner = Recorder({"json": state})
        cluster = kubectl(runner)
        self.assertEqual(cluster.reset_probe(), "abc")
        self.assertEqual(cluster.reset_probe(), "abc")
        verbs = [call[0][3] for call in runner.calls]
        self.assertEqual(verbs.count("delete"), 2)
        reads = [c for c in runner.calls if "--dry-run=client" in c[0]]
        self.assertEqual(len(reads), 1)
        self.assertEqual(
            reads[0][0][3:], ["apply", "--dry-run=client", "-f", "tmpl", "-o", "json"]
        )
        deleted = [c[0][5] for c in runner.calls if c[0][3] == "delete"]
        self.assertEqual(deleted, [f"analysis-probe-{cluster.run_id}"] * 2)
        self.assertTrue(
            all(call[0][:3] == ["kubectl", "--context", LOCAL] for call in runner.calls)
        )

    def test_deploy_probe_sends_a_manifest_with_the_error_ratio(self):
        runner = Recorder()
        kubectl(runner).deploy_probe(0.5)
        argv, stdin = runner.calls[0]
        self.assertEqual(argv[3:], ["apply", "-f", "-"])
        document = json.loads(stdin)
        self.assertRegex(document["metadata"]["name"], r"^analysis-probe-[0-9a-f]{8}$")
        self.assertEqual(
            document["metadata"]["labels"][ad.RUN_LABEL],
            document["metadata"]["name"][15:],
        )
        self.assertEqual(
            document["spec"]["selector"]["matchLabels"][ad.RUN_LABEL],
            document["metadata"]["name"][15:],
        )
        env = document["spec"]["template"]["spec"]["containers"][0]["env"]
        self.assertIn({"name": "ERROR_RATIO", "value": "0.5"}, env)
        self.assertIn({"name": "TRAFFIC", "value": "on"}, env)
        self.assertEqual(
            document["spec"]["strategy"]["canary"]["analysis"]["templates"],
            [{"templateName": f"error-rate-{document['metadata']['name'][15:]}"}],
        )

    def test_deploy_probe_without_traffic(self):
        runner = Recorder()
        kubectl(runner).deploy_probe(None)
        env = json.loads(runner.calls[0][1])["spec"]["template"]["spec"]["containers"][
            0
        ]["env"]
        self.assertIn({"name": "TRAFFIC", "value": "off"}, env)

    def test_create_analysis_run_returns_the_name(self):
        runner = Recorder(
            {
                "analysistemplate": TEMPLATE_JSON,
                "name": "analysisrun.argoproj.io/analysis-probe-x7\n",
            }
        )
        cluster = kubectl(runner)
        self.assertEqual(cluster.create_analysis_run(), "analysis-probe-x7")
        self.assertEqual(
            runner.calls[0][0][3:],
            ["get", "analysistemplate", f"error-rate-{cluster.run_id}", "-o", "json"],
        )
        manifest = json.loads(runner.calls[1][1])
        self.assertEqual(manifest["kind"], "AnalysisRun")

    def test_analysis_run_carries_the_template_metrics_and_filled_args(self):
        runner = Recorder({"analysistemplate": TEMPLATE_JSON})
        cluster = kubectl(runner)
        cluster.create_analysis_run()
        spec = json.loads(runner.calls[1][1])["spec"]
        self.assertNotIn("templates", spec)
        self.assertEqual(spec["metrics"], TEMPLATE_SPEC["metrics"])
        self.assertEqual(
            spec["args"],
            [
                {"name": "service", "value": f"analysis-probe-{cluster.run_id}"},
                {"name": "window", "value": "5m"},
                {"name": "env", "value": "local"},
            ],
        )

    def test_a_template_without_usable_metrics_is_refused(self):
        for text in (
            "not json",
            "[]",
            "{}",
            json.dumps({"spec": {"metrics": []}}),
            json.dumps({"spec": {"metrics": "x"}}),
            json.dumps({"spec": {"metrics": [{}], "args": "x"}}),
            json.dumps({"spec": {"metrics": [{}], "args": ["x"]}}),
        ):
            with self.assertRaises(ad.ClusterError, msg=text):
                kubectl(Recorder({"analysistemplate": text})).create_analysis_run()

    def test_a_template_arg_without_value_or_known_name_is_refused(self):
        spec = {"metrics": [{"name": "m"}], "args": [{"name": "cohort"}]}
        runner = Recorder({"analysistemplate": json.dumps({"spec": spec})})
        with self.assertRaises(ad.ClusterError) as raised:
            kubectl(runner).create_analysis_run()
        self.assertIn("arg cohort", str(raised.exception))

    def test_a_template_arg_with_a_value_source_is_kept(self):
        arg = {"name": "token", "valueFrom": {"secretKeyRef": {"name": "s"}}}
        spec = {"metrics": [{"name": "m"}], "args": [arg]}
        runner = Recorder({"analysistemplate": json.dumps({"spec": spec})})
        kubectl(runner).create_analysis_run()
        self.assertEqual(json.loads(runner.calls[1][1])["spec"]["args"], [arg])

    def test_a_template_without_args_gives_a_run_without_args(self):
        text = json.dumps({"spec": {"metrics": [{"name": "m"}]}})
        runner = Recorder({"analysistemplate": text})
        kubectl(runner).create_analysis_run()
        self.assertEqual(json.loads(runner.calls[1][1])["spec"]["args"], [])

    def test_await_canary_waits_for_the_pause_step(self):
        runner = Recorder()
        kubectl(runner).await_canary()
        argv = runner.calls[0][0]
        self.assertIn("wait", argv)
        self.assertIn("--for=jsonpath={.status.currentStepIndex}=1", argv)

    def test_analysis_phase_and_empty_phase(self):
        self.assertEqual(
            kubectl(Recorder({"analysisrun": "Failed"})).analysis_phase("r"), "Failed"
        )
        self.assertEqual(kubectl(Recorder()).analysis_phase("r"), "Pending")

    def test_rollout_state_reads_abort_and_stable(self):
        text = json.dumps({"status": {"abort": True, "stableRS": "h1"}})
        state = kubectl(Recorder({"json": text})).rollout_state()
        self.assertEqual(state, ad.RolloutState(True, "h1"))
        empty = kubectl(Recorder({"json": "{}"})).rollout_state()
        self.assertEqual(empty, ad.RolloutState(False, ""))

    def test_rollout_state_rejects_non_json(self):
        for text in ("not json", "[1]"):
            with self.assertRaises(ad.ClusterError):
                kubectl(Recorder({"json": text})).rollout_state()

    def test_cleanup_deletes_what_it_created(self):
        runner = Recorder({"json": json.dumps({"status": {}})})
        cluster = kubectl(runner)
        selector = f"{ad.RUN_LABEL}={cluster.run_id}"
        cluster.cleanup()
        deleted = [call[0][4] for call in runner.calls]
        self.assertEqual(deleted, ["analysisrun", "rollout", "service"])
        cluster.reset_probe()
        runner.calls.clear()
        cluster.cleanup()
        self.assertEqual(
            runner.calls[-1][0][4:],
            ["analysistemplate", "-l", selector, "--ignore-not-found=true"],
        )
        # nothing is ever deleted by the shared app label or by the input directory
        self.assertTrue(all(selector in call[0] for call in runner.calls))
        self.assertTrue(all("tmpl" not in call[0] for call in runner.calls))
        runner.calls.clear()
        cluster.cleanup()
        self.assertEqual(len(runner.calls), 3)

    def test_templates_are_applied_under_a_run_name_with_the_run_label(self):
        runner = Recorder({"json": json.dumps({"status": {}})})
        cluster = kubectl(runner)
        cluster.reset_probe()
        applied = [
            json.loads(c[1])
            for c in runner.calls
            if c[1] and json.loads(c[1]).get("kind") == "List"
        ]
        items = applied[0]["items"]
        self.assertEqual([i["kind"] for i in items], ["AnalysisTemplate"])
        self.assertEqual(items[0]["metadata"]["name"], f"error-rate-{cluster.run_id}")
        self.assertEqual(items[0]["metadata"]["labels"][ad.RUN_LABEL], cluster.run_id)
        self.assertNotEqual(ad.KubectlCluster("c", PROFILE, "d").run_id, cluster.run_id)

    def test_a_single_template_document_is_accepted(self):
        single = json.dumps(
            {"kind": "AnalysisTemplate", "metadata": {"name": "t"}, "spec": {}}
        )
        runner = Recorder(
            {"--dry-run=client": single, "json": json.dumps({"status": {}})}
        )
        cluster = ad.KubectlCluster(LOCAL, PROFILE, "tmpl", runner)
        cluster.reset_probe()
        items = json.loads(runner.calls[1][1])["items"]
        self.assertEqual(items[0]["metadata"]["name"], f"t-{cluster.run_id}")

    def test_unreadable_or_empty_template_directories_are_refused(self):
        for text in (
            "not json",
            "[]",
            json.dumps({"kind": "AnalysisTemplate"}),
            json.dumps({"kind": "ConfigMap", "metadata": {"name": "x"}}),
            json.dumps({"kind": "List", "items": [{"kind": "ConfigMap"}]}),
        ):
            runner = Recorder({"--dry-run=client": text})
            cluster = ad.KubectlCluster(LOCAL, PROFILE, "tmpl", runner)
            with self.subTest(text=text), self.assertRaises(ad.ClusterError):
                cluster.reset_probe()

    def test_each_deploy_has_its_own_service_label_that_the_run_queries(self):
        runner = Recorder(
            {"analysistemplate": TEMPLATE_JSON, "create": "analysisrun/x"}
        )
        cluster = kubectl(runner)
        cluster.deploy_probe(0.0)
        cluster.deploy_probe(None)
        manifest = json.loads(runner.calls[1][1])
        self.assertEqual(
            manifest["spec"]["template"]["metadata"]["labels"]["service"],
            f"analysis-probe-{cluster.run_id}-2",
        )
        self.assertIn(
            {"name": "SERVICE", "value": f"analysis-probe-{cluster.run_id}-2"},
            manifest["spec"]["template"]["spec"]["containers"][0]["env"],
        )
        self.assertEqual(
            manifest["spec"]["strategy"]["canary"]["analysis"]["args"],
            [
                {"name": "service", "value": f"analysis-probe-{cluster.run_id}-2"},
                {"name": "env", "value": "local"},
            ],
        )
        cluster.create_analysis_run()
        run = json.loads(runner.calls[-1][1])
        values = {a["name"]: a.get("value") for a in run["spec"]["args"]}
        self.assertEqual(values["service"], f"analysis-probe-{cluster.run_id}-2")

    def test_the_probe_service_is_applied_once(self):
        runner = Recorder({"json": json.dumps({"status": {}})})
        cluster = kubectl(runner)
        cluster.reset_probe()
        cluster.reset_probe()
        services = [
            c
            for c in runner.calls
            if c[1] and json.loads(c[1]).get("kind") == "Service"
        ]
        self.assertEqual(len(services), 1)
        self.assertEqual(
            json.loads(services[0][1])["spec"]["selector"],
            {"app": "analysis-probe", ad.RUN_LABEL: cluster.run_id},
        )

    def test_failed_call_raises(self):
        with self.assertRaises(ad.ClusterError) as raised:
            kubectl(Recorder({"apply": "bad"}, code=1)).deploy_probe(0.0)
        self.assertIn("kubectl apply failed", str(raised.exception))

    def test_non_local_context_is_refused_by_the_allowlist(self):
        runner = Recorder()
        for context in ("acme-main", "unknown-ctx"):
            with self.assertRaises(ad.ClusterError) as raised:
                kubectl(runner, context).deploy_probe(0.0)
            self.assertIn("refused", str(raised.exception))
        self.assertEqual(runner.calls, [])


class SubprocessRunnerTests(unittest.TestCase):
    def test_success_returns_stdout(self):
        done = subprocess.CompletedProcess([], 0, stdout="out", stderr="err")
        with mock.patch.object(ad.subprocess, "run", return_value=done) as run:
            self.assertEqual(ad.subprocess_runner(["kubectl"], "in"), (0, "out"))
        self.assertEqual(run.call_args.kwargs["input"], "in")
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_failure_returns_stderr(self):
        done = subprocess.CompletedProcess([], 1, stdout="out", stderr="err")
        with mock.patch.object(ad.subprocess, "run", return_value=done):
            self.assertEqual(ad.subprocess_runner(["kubectl"], None), (1, "err"))

    def test_os_error_raises_tool_missing_and_timeout_a_plain_cluster_error(self):
        with mock.patch.object(ad.subprocess, "run", side_effect=OSError("missing")):
            with self.assertRaises(ad.ToolMissingError):
                ad.subprocess_runner(["kubectl"], None)
        timeout = subprocess.TimeoutExpired("kubectl", 1)
        with mock.patch.object(ad.subprocess, "run", side_effect=timeout):
            with self.assertRaises(ad.ClusterError) as caught:
                ad.subprocess_runner(["kubectl"], None)
        self.assertNotIsInstance(caught.exception, ad.ToolMissingError)


if __name__ == "__main__":
    unittest.main()
