"""Check the fixtures workflow text and the runner that compares tool outcomes."""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
import fixtures_runner as subject  # noqa: E402

WORKFLOW = TESTS.parents[2] / ".github/workflows/devops-k8s-fixtures.yml"
RUNTIME = TESTS / "fixtures" / "runtime-platform"


class WorkflowTextTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_actions_are_pinned_by_commit(self):
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", self.text, re.MULTILINE)
        self.assertTrue(uses)
        for ref in uses:
            self.assertRegex(ref, r"@[0-9a-f]{40}$")

    def test_permissions_are_read_only_and_no_secret_is_used(self):
        self.assertRegex(self.text, r"(?m)^permissions:\n  contents: read\n")
        self.assertNotIn("secrets.", self.text)
        self.assertNotIn("pull_request_target", self.text)

    def test_tool_versions_are_pinned_exactly(self):
        for name in re.findall(r"^  ([A-Z0-9_]+_VERSION): (\S+)$", self.text, re.M):
            self.assertRegex(name[1], r"^v?\d+\.\d+\.\d+$")

    def test_each_job_has_a_timeout_and_the_cluster_is_deleted_and_listed(self):
        # The two original jobs and the four runtime jobs of Story 8.52.
        self.assertEqual(self.text.count("timeout-minutes:"), 2 + 4)
        self.assertIn("if: always()", self.text)
        self.assertIn("k3d cluster delete", self.text)
        self.assertIn("k3d cluster list", self.text)
        self.assertIn("analysis_dryrun.py", self.text)

    def test_every_download_is_checked_against_a_pinned_digest(self):
        fetches = re.findall(
            r"^\s*fetch \"https://\S+\" \"\$(\w+_SHA256)\"", self.text, re.M
        )
        self.assertEqual(
            self.text.count("curl -fsSL "), self.text.count("sha256sum -c -")
        )
        self.assertGreaterEqual(len(fetches), 7)
        for name in fetches + ["K3D_SHA256", "KUBECTL_SHA256", "ARGO_ROLLOUTS_SHA256"]:
            self.assertRegex(self.text, rf"(?m)^  {name}: [0-9a-f]{{64}}$")
        self.assertNotIn("| tar", self.text)

    def test_admission_rules_are_applied_before_the_first_dry_run(self):
        first_dry_run = self.text.index("--dry-run=server")
        applied = self.text.index("${adm}/${rules}-rules.yaml")
        self.assertLess(applied, first_dry_run)
        self.assertIn("for rules in pod secret topic", self.text)

    def test_every_admission_binding_is_polled_by_its_own_message(self):
        self.assertIn(
            "condition=Established crd/kafkatopics.kafka.strimzi.io", self.text
        )
        self.assertIn("get serviceaccount default", self.text)
        for case, message in (
            ("fail-pod", "every image must be pinned by digest"),
            ("fail-secret", "a Secret must come from a SealedSecret"),
            ("fail-topic", "a topic name must look like"),
        ):
            self.assertIn(
                f'wait_rejected "${{adm}}/{case}.yaml" "{message}"', self.text
            )
        runner = self.text.index("fixtures_runner.py admission")
        self.assertLess(self.text.index('wait_rejected "${adm}/fail-topic'), runner)

    def test_the_pinned_asset_names_are_the_published_ones(self):
        self.assertIn("/tester-linux-amd64", self.text)
        self.assertNotIn("policy-tester-linux-amd64", self.text)

    def test_the_smoke_job_deploys_the_whole_set_and_waits(self):
        self.assertIn("charts/render/good/local/\n", self.text)
        self.assertNotIn("local/rollout.yaml", self.text)
        self.assertIn("rollout/billing --timeout", self.text)
        self.assertIn("billing:dev", self.text)
        self.assertNotIn("sleep 5", self.text)
        self.assertIn("docker network ls", self.text)
        self.assertIn("docker volume ls", self.text)

    def test_fixture_images_are_pinned_by_digest(self):
        fixtures = TESTS / "fixtures" / "k3d"
        dockerfile = (fixtures / "probe" / "Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(dockerfile, r"(?m)^FROM \S+@sha256:[0-9a-f]{64}$")
        prometheus = (fixtures / "prometheus.yaml").read_text(encoding="utf-8")
        self.assertRegex(prometheus, r"image: \S+@sha256:[0-9a-f]{64}")


class RuntimeSelectionTests(unittest.TestCase):
    """The fixed fixture paths select what each runtime row proves (NFR-27)."""

    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.fixture = RUNTIME

    def default_of(self, name):
        """The fixed path that the workflow sets for ``name`` in its job env."""
        match = re.search(rf"^      {name.upper()}: (\S+)$", self.text, re.M)
        self.assertIsNotNone(match, name)
        return TESTS.parents[2] / match.group(1)

    def test_the_jobs_select_from_the_fixture_change_and_not_from_a_diff(self):
        self.assertNotIn('--diff "${BASE}', self.text)
        self.assertEqual(self.text.count("--changes "), 4)
        self.assertEqual(self.text.count('--root "$PLATFORM"'), 4)
        self.assertNotIn(
            "inputs", self.text.split("jobs:", 1)[0].split("workflow_dispatch:", 1)[1]
        )
        self.assertNotIn("${{ inputs.", self.text)
        base = "plugins/devops-sdlc/tests/fixtures/runtime-platform"
        for key, value in (
            ("CHANGES", f"{base}/changes.txt"),
            ("BASE_VERSIONS", f"{base}/base-versions.yaml"),
            ("HEAD_VERSIONS", f"{base}/head-versions.yaml"),
            ("PROFILE", f"{base}/profile.yml"),
            ("PLATFORM", base),
        ):
            self.assertEqual(self.text.count(f"      {key}: {value}\n"), 4)

    def test_the_dispatch_trigger_takes_no_inputs(self):
        workflow = yaml.safe_load(self.text)
        trigger = workflow.get("on", workflow.get(True))
        self.assertIsNone(trigger["workflow_dispatch"])

    def test_the_concurrency_group_separates_a_dispatch_from_a_push(self):
        self.assertIn("github.workflow }}-${{ github.event_name }}-", self.text)

    def test_the_default_inputs_select_a_component_for_each_runtime_row(self):
        import subprocess

        scripts = TESTS.parent / "scripts"
        sys.path.insert(0, str(scripts))
        import addon_proof
        import datatier_proof
        import pipeline_proof

        done = subprocess.run(
            [
                sys.executable,
                "-I",
                str(scripts / "component_catalog.py"),
                "select",
                "--changes",
                str(self.default_of("changes")),
                "--profile",
                str(self.default_of("profile")),
                "--root",
                str(self.default_of("platform")),
                "--base-versions",
                str(self.default_of("base_versions")),
                "--head-versions",
                str(self.default_of("head_versions")),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        selection = json.loads(done.stdout)
        self.assertEqual(addon_proof.selected_addons(selection), ["cloudflared"])
        self.assertTrue(addon_proof.cluster_selected(selection))
        # R6 and R7 select nothing in the fixture: "not run (not applicable)".
        self.assertEqual(datatier_proof.selected_proofs(selection), [])
        self.assertEqual(pipeline_proof.selected_parts(selection), [])

    def test_the_fixture_chart_has_a_workload_that_follows_the_pin(self):
        script = (self.fixture / "proof.sh").read_text(encoding="utf-8")
        self.assertIn('--set-string "pin=$ADDON_VERSION"', script)
        self.assertIn("etcd_server_is_leader", script)
        self.assertIn("--etcd-expose-metrics=true", script)
        self.assertNotIn("kube-controller-manager", script)
        chart = self.fixture / "platform/addons/cloudflared/templates"
        text = (chart / "deployment.yaml").read_text(encoding="utf-8")
        self.assertIn("kind: Deployment", text)
        self.assertIn(".Values.pin", text)

    def test_the_fixture_platform_implements_the_cluster_steps(self):
        script = (self.fixture / "proof.sh").read_text(encoding="utf-8")
        for step in (
            "create)",
            "snapshot)",
            "restore)",
            "upgrade)",
            "state)",
            "delete)",
        ):
            self.assertIn(step, script)
        self.assertIn("--servers 3", script)
        self.assertTrue(
            (self.fixture / "platform/addons/cloudflared/Chart.yaml").is_file()
        )
        self.assertRegex(
            (self.fixture / "profile.yml").read_text(encoding="utf-8"),
            r"(?m)^  datatier_proof: null$",
        )


class RunnerTests(unittest.TestCase):
    def test_outcome_maps_the_exit_code(self):
        done = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(subject.subprocess, "run", return_value=done):
            self.assertEqual(subject.outcome(["x"]), "passed")
        done = mock.Mock(returncode=1, stdout="o", stderr="e")
        with mock.patch.object(subject.subprocess, "run", return_value=done):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(subject.outcome(["x"]), "failed")
        self.assertEqual(out.getvalue(), "oe")

    def test_a_missing_tool_is_not_run_and_exits_two(self):
        with mock.patch.object(
            subject.subprocess, "run", side_effect=FileNotFoundError("tool")
        ):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(subject.main(["static"]), 2)
        self.assertIn("not run (tool missing):", out.getvalue())

    def test_compare_reports_a_difference(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertTrue(subject.compare("a", "passed", "passed"))
            self.assertFalse(subject.compare("b", "passed", "failed"))
        self.assertIn("DIFF b", out.getvalue())

    def test_tool_vector_and_render_dirs(self):
        self.assertEqual(
            subject.tool_vector("kube_linter", Path("d")),
            ["kube-linter", "lint", "--config", str(subject.KUBE_LINTER_CONFIG), "d"],
        )
        self.assertEqual(
            subject.tool_vector("kubeconform", Path("d"))[-2:],
            [subject.SCHEMA_VERSION, "d"],
        )
        self.assertEqual(
            [p.name for p in subject.render_dirs("good")], ["local", "prod", "test"]
        )

    def test_chart_outcome_fails_when_any_set_fails(self):
        with mock.patch.object(
            subject, "outcome", side_effect=["passed", "failed", "passed"]
        ):
            self.assertEqual(subject.chart_outcome("kube_linter", "good"), "failed")
        with mock.patch.object(subject, "outcome", return_value="passed"):
            self.assertEqual(subject.chart_outcome("kube_linter", "good"), "passed")

    def test_rollouts_are_rewritten_as_deployments_for_kube_linter(self):
        text = (subject.CHARTS / "render/good/test/rollout.yaml").read_text("utf-8")
        out = subject.rollouts_as_deployments(text)
        self.assertIn("apiVersion: apps/v1\nkind: Deployment", out)
        self.assertNotIn("Rollout", out)
        self.assertNotIn("strategy:", out)
        self.assertNotIn("canary", out)
        self.assertIn("  replicas: 2\n  selector:", out)
        self.assertIn("kind: Service", out)

    def test_kube_linter_runs_over_the_rewritten_copy(self):
        seen = {}

        def fake(argv, cwd=None):
            seen["argv"] = argv
            seen["text"] = (Path(argv[-1]) / "rollout.yaml").read_text("utf-8")
            return "passed"

        path = subject.CHARTS / "render/good/test"
        with mock.patch.object(subject, "outcome", side_effect=fake):
            self.assertEqual(subject.chart_tool_outcome("kube_linter", path), "passed")
        self.assertIn("kind: Deployment", seen["text"])
        self.assertNotEqual(Path(seen["argv"][-1]), path)
        with mock.patch.object(subject, "outcome", return_value="passed") as run:
            subject.chart_tool_outcome("kubeconform", path)
        self.assertEqual(run.call_args.args[0][-1], str(path))

    def test_kube_linter_config_names_only_the_checks_of_expected_json(self):
        text = subject.KUBE_LINTER_CONFIG.read_text("utf-8")
        self.assertIn("doNotAutoAddDefaults: true", text)
        self.assertIn("no-readiness-probe", text)
        self.assertIn("minimum-two-replicas", text)
        self.assertNotIn("dangling-service", text)

    def test_images_and_stand_ins_cover_every_render_set(self):
        mapping = json.loads(subject.POLICY_IMAGES.read_text("utf-8"))
        stand = subject.stand_in_images()
        self.assertEqual(set(stand), {"signed", "unsigned"})
        self.assertNotEqual(stand["signed"], stand["unsigned"])
        for case in (subject.CHARTS / "render").glob("*/*"):
            if case.name in {"local", "prod", "test"} and case.parent.name == "good":
                continue
            for path in (
                [case] if case.name in {"local", "prod", "test"} else case.iterdir()
            ):
                for image in subject.images_of(path):
                    self.assertIn(image, mapping)
        self.assertEqual(
            subject.images_of(subject.CHARTS / "render/bad/tag-only-image/test"),
            ["ghcr.io/vilnacrm/billing:1.4.2"],
        )

    def test_policy_outcome_tests_the_stand_in_of_each_image(self):
        stand = subject.stand_in_images()
        calls = []

        def fake(argv, cwd=None):
            calls.append(argv[-1])
            return "failed" if argv[-1] == stand["unsigned"] else "passed"

        with mock.patch.object(subject, "outcome", side_effect=fake):
            self.assertEqual(subject.policy_outcome("good"), "passed")
            self.assertEqual(subject.policy_outcome("bad/unsigned-image"), "failed")
            self.assertEqual(subject.policy_outcome("bad/tag-only-image"), "failed")
        self.assertEqual(set(calls), set(stand.values()))
        calls.clear()
        with mock.patch.object(subject, "outcome", side_effect=fake):
            self.assertEqual(
                subject.policy_outcome("bad/local-image-in-test"), "passed"
            )
        self.assertEqual(calls, [])

    def test_policy_outcome_fails_an_image_without_a_stand_in(self):
        with mock.patch.object(subject, "POLICY_IMAGES", Path("/nonexistent")):
            with self.assertRaises(OSError):
                subject.policy_outcome("good")
        empty = Path(tempfile.mkdtemp()) / "m.json"
        empty.write_text("{}", encoding="utf-8")
        self.addCleanup(shutil.rmtree, empty.parent, True)
        with mock.patch.object(subject, "POLICY_IMAGES", empty):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(subject.policy_outcome("good"), "failed")
        self.assertIn("no stand-in image", out.getvalue())

    def test_helm_outcome_lints_and_templates_each_set(self):
        calls = []

        def fake(argv, cwd=None):
            calls.append(argv[:2])
            return "passed"

        with mock.patch.object(subject, "outcome", side_effect=fake):
            self.assertEqual(subject.helm_outcome("good"), "passed")
        self.assertEqual(calls.count(["helm", "lint"]), 3)
        with mock.patch.object(subject, "outcome", return_value="failed"):
            self.assertEqual(subject.helm_outcome("good"), "failed")

    def test_check_groups_follow_the_expectation_files(self):
        with mock.patch.object(subject, "outcome", return_value="passed"):
            with contextlib.redirect_stdout(io.StringIO()):
                charts = subject.check_charts()
                promtool = subject.check_promtool()
                conftest = subject.check_conftest()
                policies = subject.check_policies()
                admission = subject.check_admission()
        # 8 cases x 5 keys: kubeconform, kube-linter, trivy, policy-tester and helm.
        self.assertEqual(len(charts), 40)
        # Expected failures: kube-linter on two cases and policy-tester on two cases.
        self.assertEqual(charts.count(False), 4)
        self.assertEqual(promtool, [True, False])
        self.assertEqual(conftest, [True, False, True])
        self.assertIn(False, policies)
        self.assertIn(False, admission)

    def test_main_returns_the_verdict(self):
        groups = (
            "check_charts",
            "check_promtool",
            "check_conftest",
            "check_policies",
            "check_crd",
        )
        with contextlib.ExitStack() as stack:
            for name in groups:
                stack.enter_context(
                    mock.patch.object(subject, name, return_value=[True])
                )
            self.assertEqual(subject.main(["static"]), 0)
            stack.enter_context(
                mock.patch.object(subject, "check_policies", return_value=[False])
            )
            self.assertEqual(subject.main(["static"]), 1)
        with mock.patch.object(subject, "check_admission", return_value=[True]):
            self.assertEqual(subject.main(["admission"]), 0)


if __name__ == "__main__":
    unittest.main()
