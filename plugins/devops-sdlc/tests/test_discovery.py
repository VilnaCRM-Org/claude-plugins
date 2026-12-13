"""Tests for setup discovery and deterministic profile generation (Story 1.13)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import runpy
import shutil
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
sys.path.insert(0, str(PLUGIN / "tests"))

import component_state  # noqa: E402
import devops_k8s  # noqa: E402
import discovery  # noqa: E402
import migrate_profile  # noqa: E402
import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

REPOS = PLUGIN / "tests" / "fixtures" / "repos"
GOLDEN = REPOS / "golden"
PROFILE_FIXTURES = ("chart-only", "pulumi-hosting", "flag-files", "platform-full")
REPORT_FIXTURES = (*PROFILE_FIXTURES, "empty")


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = devops_k8s.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def write(root: Path, relative: str, text: str = "x\n") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name) / "repo"
        self.root.mkdir()


class GoldenTests(unittest.TestCase):
    def test_profile_equals_golden(self) -> None:
        for name in PROFILE_FIXTURES:
            with self.subTest(name):
                code, out, err = run("generate-profile", "--repo", str(REPOS / name))
                golden = (GOLDEN / f"{name}.profile.yml").read_text(encoding="utf-8")
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out, golden)

    def test_discovery_report_equals_golden(self) -> None:
        for name in REPORT_FIXTURES:
            with self.subTest(name):
                code, out, _ = run(
                    "generate-profile", "--repo", str(REPOS / name), "--report"
                )
                golden = (GOLDEN / f"{name}.discovery.json").read_text(encoding="utf-8")
                self.assertEqual(code, 0)
                self.assertEqual(out, golden)

    def test_golden_profiles_validate_and_round_trip(self) -> None:
        for name in PROFILE_FIXTURES:
            with self.subTest(name):
                text = (GOLDEN / f"{name}.profile.yml").read_text(encoding="utf-8")
                profile = miniyaml.loads(text)
                self.assertEqual(validate_profile.validate(profile), [])
                self.assertEqual(miniyaml.dumps(profile), text)

    def test_chart_only_lists_charts_library_rollouts_and_make(self) -> None:
        report = discovery.discover(REPOS / "chart-only")
        self.assertEqual(report["charts"], ["charts/api", "charts/common"])
        self.assertEqual(report["library_charts"], ["charts/common"])
        self.assertEqual(report["rollouts"], ["charts/api/templates/rollout.yaml"])
        self.assertEqual(
            report["analysis_templates"], ["charts/api/templates/analysis.yaml"]
        )
        self.assertEqual(report["make"]["kube_linter"], "kube_linter")
        self.assertEqual(report["make"]["helm_lint"], "helm-lint")
        self.assertIsNone(report["make"]["trivy_fs"])

    def test_pulumi_fixture_has_engine_and_root(self) -> None:
        report = discovery.discover(REPOS / "pulumi-hosting")
        self.assertEqual(report["pulumi_roots"], ["infra/hosting"])
        self.assertEqual(report["make"]["pulumi_validate"], "pulumi-validate")
        self.assertEqual(report["make"]["stack_test"], "stack-test")
        text = (GOLDEN / "pulumi-hosting.profile.yml").read_text(encoding="utf-8")
        self.assertIn("engines:\n  - pulumi\n", text)

    def test_flag_files_fixture_enables_the_capability(self) -> None:
        profile = miniyaml.loads(
            (GOLDEN / "flag-files.profile.yml").read_text(encoding="utf-8")
        )
        self.assertEqual(
            profile["flags"]["files"],
            {"prod": "deploy/flags/prod.yaml", "test": "deploy/flags/test.yaml"},
        )
        self.assertEqual(profile["capabilities"], {"flags": True})

    def test_platform_full_finds_every_kind(self) -> None:
        report = discovery.discover(REPOS / "platform-full")
        self.assertEqual(report["kustomize_bases"], ["k8s/base"])
        self.assertEqual(report["tiltfiles"], ["Tiltfile"])
        self.assertEqual(report["k3d_configs"], ["k3d.yaml"])
        self.assertEqual(report["platform_roots"], ["."])
        self.assertEqual(report["image_policy_dirs"], ["policies/image"])
        self.assertEqual(report["conftest_policy_dirs"], ["policies/conftest"])
        self.assertEqual(report["rollouts"], ["deploy/rollouts/rollout.yaml"])
        self.assertEqual(report["analysis_templates"], ["deploy/rollouts/rollout.yaml"])
        self.assertEqual(
            report["deploy_dirs"], ["deploy/chart", "deploy/flags", "deploy/routes"]
        )

    def test_empty_repository_has_no_profile(self) -> None:
        code, out, err = run("generate-profile", "--repo", str(REPOS / "empty"))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("VIOLATION: targets", err)
        report = discovery.discover(REPOS / "empty")
        self.assertEqual(report["charts"], [])
        self.assertIsNone(report["makefile"])
        self.assertEqual(set(report["make"].values()), {None})


class DeterminismTests(TempCase):
    def copy(self, name: str) -> Path:
        shutil.copytree(REPOS / name, self.root, dirs_exist_ok=True)
        return self.root

    def test_second_run_is_byte_identical_and_settings_untouched(self) -> None:
        repo = self.copy("platform-full")
        first = run("generate-profile", "--repo", str(repo), "--write")
        profile = repo / ".claude" / "devops-sdlc.yml"
        before = profile.read_bytes()
        second = run("generate-profile", "--repo", str(repo), "--write")
        self.assertEqual(first[0:2], (0, "WROTE: .claude/devops-sdlc.yml\n"))
        self.assertEqual(second[0:2], (0, "UNCHANGED: .claude/devops-sdlc.yml\n"))
        self.assertEqual(profile.read_bytes(), before)
        self.assertEqual(
            sorted(p.name for p in (repo / ".claude").iterdir()), ["devops-sdlc.yml"]
        )
        self.assertFalse((repo / ".claude" / "settings.json").exists())

    def test_stdout_is_stable_between_runs(self) -> None:
        repo = self.copy("chart-only")
        one = run("generate-profile", "--repo", str(repo))
        two = run("generate-profile", "--repo", str(repo))
        self.assertEqual(one, two)

    def test_different_profile_needs_force(self) -> None:
        repo = self.copy("chart-only")
        path = repo / ".claude" / "devops-sdlc.yml"
        write(repo, ".claude/devops-sdlc.yml", "edited: true\n")
        code, out, err = run("generate-profile", "--repo", str(repo), "--write")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("EXISTS", err)
        self.assertEqual(path.read_text(encoding="utf-8"), "edited: true\n")
        code, out, _ = run(
            "generate-profile", "--repo", str(repo), "--write", "--force"
        )
        self.assertEqual((code, out), (0, "WROTE: .claude/devops-sdlc.yml\n"))
        self.assertIn("schema_version: 2", path.read_text(encoding="utf-8"))

    def test_symlinked_profile_is_refused(self) -> None:
        repo = self.copy("chart-only")
        (repo / ".claude").mkdir()
        outside = repo / "elsewhere.yml"
        outside.write_text("x\n", encoding="utf-8")
        (repo / ".claude" / "devops-sdlc.yml").symlink_to(outside)
        code, _, err = run("generate-profile", "--repo", str(repo), "--write")
        self.assertEqual(code, 2)
        self.assertIn("symlink", err)
        self.assertEqual(outside.read_text(encoding="utf-8"), "x\n")

    def test_symlinked_claude_directory_is_refused(self) -> None:
        repo = self.copy("chart-only")
        elsewhere = repo.parent / "elsewhere"
        elsewhere.mkdir()
        (repo / ".claude").symlink_to(elsewhere)
        code, _, err = run("generate-profile", "--repo", str(repo), "--write")
        self.assertEqual(code, 2)
        self.assertIn("symlink", err)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_profile_mode_is_public_and_an_existing_mode_is_kept(self) -> None:
        target = self.root / ".claude" / "devops-sdlc.yml"
        devops_k8s._write_atomic(target, "a\n")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        target.chmod(0o664)
        devops_k8s._write_atomic(target, "b\n")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o664)

    def test_write_failure_removes_the_temporary_file(self) -> None:
        directory = self.root / ".claude"
        with (
            mock.patch.object(os, "replace", side_effect=OSError("boom")),
            self.assertRaises(OSError),
        ):
            devops_k8s._write_atomic(directory / "devops-sdlc.yml", "text\n")
        self.assertEqual(list(directory.iterdir()), [])


class MakeIsNeverRunTests(TempCase):
    def test_make_text_is_read_not_executed(self) -> None:
        marker = self.root / "MARKER"
        write(
            self.root,
            "Makefile",
            f"$(shell touch {marker})\nhelm-lint:\n\ttouch {marker}\n"
            "include other.mk\nVAR := value\nhelm_template: helm-lint\n",
        )
        write(self.root, "charts/a/Chart.yaml", "apiVersion: v2\nname: a\n")
        report = discovery.discover(self.root)
        self.assertFalse(marker.exists())
        self.assertEqual(report["make"]["helm_lint"], "helm-lint")
        self.assertEqual(report["make"]["helm_template"], "helm_template")
        self.assertEqual(report["makefile"], "Makefile")

    def test_rules_inside_define_blocks_are_not_targets(self) -> None:
        write(
            self.root,
            "Makefile",
            "define X\nconftest:\n\techo\ndefine Y\nkustomize:\nendef\nhelm-lint:\n"
            "endef\n\nendef\nhelm-template:\n\npromtool:\n",
        )
        write(self.root, "charts/a/Chart.yaml", "apiVersion: v2\nname: a\n")
        make = discovery.discover(self.root)["make"]
        self.assertIsNone(make["conftest"])
        self.assertIsNone(make["helm_lint"])
        self.assertEqual(make["helm_template"], "helm-template")
        self.assertEqual(make["promtool"], "promtool")

    def test_multi_target_and_spaced_rules_are_found(self) -> None:
        write(
            self.root,
            "Makefile",
            "helm-lint helm-template: x\nkubeconform :\n"
            "%.o: %.c\n.PHONY: kube-linter\nkube-linter := 1\nkube_linter ::= 2\n",
        )
        make = discovery.discover(self.root)["make"]
        self.assertEqual(make["helm_lint"], "helm-lint")
        self.assertEqual(make["helm_template"], "helm-template")
        self.assertEqual(make["kubeconform"], "kubeconform")
        self.assertIsNone(make["kube_linter"])

    def test_rule_lines_with_leading_spaces_are_found_but_recipes_are_not(self) -> None:
        write(
            self.root,
            "Makefile",
            "  k3d-up:\n\thelm-lint:\n  helm-template: x\n",
        )
        make = discovery.discover(self.root)["make"]
        self.assertEqual(make["k3d_up"], "k3d-up")
        self.assertEqual(make["helm_template"], "helm-template")
        self.assertIsNone(make["helm_lint"])

    def test_kind_and_api_are_matched_within_one_document(self) -> None:
        write(
            self.root,
            "k8s/mixed.yaml",
            "apiVersion: argoproj.io/v1alpha1\nkind: Application\n---\n"
            "apiVersion: apps/v1\nkind: Rollout\n",
        )
        write(
            self.root,
            "k8s/same.yaml",
            "apiVersion: v1\nkind: ConfigMap\n---\n"
            "apiVersion: argoproj.io/v1alpha1\nkind: Rollout\n",
        )
        report = discovery.discover(self.root)
        self.assertEqual(report["rollouts"], ["k8s/same.yaml"])

    def test_modules_start_no_process_through_a_shell_or_the_network(self) -> None:
        for name in ("discovery.py", "devops_k8s.py"):
            text = (PLUGIN / "scripts" / name).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?m)^\s*(import|from)\s+(socket|urllib)")
            self.assertNotIn("os.system", text)
            self.assertNotIn("shell=True", text)
        # Story 2.6: only the guarded routes of devops_k8s.py start processes.
        text = (PLUGIN / "scripts" / "discovery.py").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?m)^\s*(import|from)\s+subprocess")

    def test_makefile_name_order_and_limits(self) -> None:
        write(self.root, "makefile", "helm-lint:\n")
        write(self.root, "GNUmakefile", "kubeconform:\n")
        report = discovery.discover(self.root)
        self.assertEqual(report["makefile"], "GNUmakefile")
        self.assertEqual(report["make"]["kubeconform"], "kubeconform")
        with mock.patch.object(discovery, "MAX_FILE_BYTES", 3):
            with self.assertRaises(discovery.DiscoveryError):
                discovery.discover(self.root)

    def test_symlinked_makefile_is_ignored(self) -> None:
        real = write(self.root, "real.mk", "helm-lint:\n")
        (self.root / "Makefile").symlink_to(real)
        report = discovery.discover(self.root)
        self.assertIsNone(report["makefile"])
        self.assertIsNone(report["make"]["helm_lint"])


class RetainedZeroOneZeroTests(unittest.TestCase):
    def test_devops_py_keeps_the_machinery_that_devops_k8s_imports(self) -> None:
        # Story 6.3 edits devops.py once: engine allowlists and the grant are gone.
        sys.path.insert(0, str(PLUGIN / "scripts"))
        import devops

        for name in (
            "contained",
            "integer",
            "canonical_hash",
            "write_plan",
            "terminate_process_tree",
            "Invalid",
            "ARTIFACT_ROOT",
            "build_plan",
            "verify_plan",
            "run_process",
        ):
            self.assertTrue(hasattr(devops, name), name)

    def test_devops_py_imports_none_of_the_new_modules(self) -> None:
        text = (PLUGIN / "scripts" / "devops.py").read_text(encoding="utf-8")
        modules = "|".join(
            path.stem
            for path in (PLUGIN / "scripts").glob("*.py")
            if path.stem != "devops"
        )
        self.assertNotRegex(text, rf"(?m)^\s*(import|from)\s+({modules})\b")

    def test_unchanged_zero_one_zero_components_do_not_call_devops_k8s(self) -> None:
        states = component_state.classify(PLUGIN)
        unchanged = [p for p, state in states.items() if state == "unchanged"]
        self.assertTrue(unchanged)
        for path in unchanged:
            text = (PLUGIN / path).read_text(encoding="utf-8")
            self.assertNotIn("devops_k8s", text, path)

    def test_zero_one_zero_discover_route_still_reports_discovered(self) -> None:
        sys.path.insert(0, str(PLUGIN / "scripts"))
        import devops

        report = devops.discover(REPOS / "pulumi-hosting")
        self.assertEqual(report["status"], "DISCOVERED")
        self.assertEqual(report["schema_version"], 1)


class WalkTests(TempCase):
    def test_root_must_be_a_real_directory(self) -> None:
        link = self.root.parent / "link"
        link.symlink_to(self.root)
        for bad in (link, self.root / "missing"):
            with self.subTest(bad):
                with self.assertRaises(discovery.DiscoveryError):
                    discovery.discover(bad)

    def test_unreadable_directory_error_is_bounded(self) -> None:
        with self.assertRaises(discovery.DiscoveryError):
            discovery._unreadable(OSError("secret path"))

    def test_symlinks_special_files_and_skipped_directories(self) -> None:
        write(self.root, "node_modules/x/Chart.yaml")
        write(self.root, ".git/Chart.yaml")
        real = write(self.root, "real/Chart.yaml", "type: application\n")
        (self.root / "linkdir").symlink_to(self.root / "real", target_is_directory=True)
        (self.root / "Pulumi.yaml").symlink_to(real)
        os.mkfifo(self.root / "Tiltfile")
        report = discovery.discover(self.root)
        self.assertEqual(report["charts"], ["real"])
        self.assertEqual(report["pulumi_roots"], [])
        self.assertEqual(report["tiltfiles"], [])

    def test_file_limit(self) -> None:
        for number in range(3):
            write(self.root, f"f{number}.txt")
        with mock.patch.object(discovery, "MAX_FILES", 2):
            with self.assertRaises(discovery.DiscoveryError):
                discovery.discover(self.root)


class ClassificationTests(TempCase):
    def test_every_kind_and_the_negative_cases(self) -> None:
        argo = "apiVersion: argoproj.io/v1alpha1\n"
        write(self.root, "a/deploy/chart/release.yaml")
        write(self.root, "xdeploy/chart/release.yaml")
        write(self.root, "deploy/flags/test.yaml")
        write(self.root, "deploy/flags/other.yaml")
        write(self.root, "c/Chart.yaml", "type: 'library'  # shared\n")
        write(self.root, "d/Chart.yaml", "type: application\n")
        write(self.root, "k/Kustomization")
        write(self.root, "p/Pulumi.yml")
        write(self.root, "t/Tiltfile")
        write(self.root, "r/a_test.rego")
        write(self.root, "n/notes.txt")
        write(self.root, "y/roll.yml", f"{argo}kind: 'Rollout'\n")
        write(self.root, "y/an.yaml", f"{argo}kind: AnalysisTemplate # t\n")
        write(self.root, "y/other.yaml", f"{argo}kind: Application\n")
        write(self.root, "y/not-argo.yaml", "apiVersion: v1\nkind: Rollout\n")
        write(
            self.root,
            "i/ok.yaml",
            "apiVersion: policy.sigstore.dev/v1beta1\nkind: ClusterImagePolicy\n",
        )
        write(self.root, "i2/bad.yaml", "apiVersion: v1\nkind: ClusterImagePolicy\n")
        write(self.root, "k3/cfg.yaml", "apiVersion: k3d.io/v1alpha5\nkind: Simple\n")
        report = discovery.discover(self.root)
        self.assertEqual(report["platform_roots"], ["a"])
        self.assertEqual(report["flag_files"], {"test": "deploy/flags/test.yaml"})
        self.assertEqual(report["charts"], ["c", "d"])
        self.assertEqual(report["library_charts"], ["c"])
        self.assertEqual(report["kustomize_bases"], ["k"])
        self.assertEqual(report["pulumi_roots"], ["p"])
        self.assertEqual(report["tiltfiles"], ["t/Tiltfile"])
        self.assertEqual(report["conftest_policy_dirs"], ["r"])
        self.assertEqual(report["rollouts"], ["y/roll.yml"])
        self.assertEqual(report["analysis_templates"], ["y/an.yaml"])
        self.assertEqual(report["image_policy_dirs"], ["i"])
        self.assertEqual(report["k3d_configs"], ["k3/cfg.yaml"])

    def test_oversized_yaml_is_not_sniffed(self) -> None:
        write(self.root, "big.yaml", "apiVersion: argoproj.io/v1\nkind: Rollout\n")
        with mock.patch.object(discovery, "MAX_FILE_BYTES", 5):
            report = discovery.discover(self.root)
        self.assertEqual(report["rollouts"], [])

    def test_nested_conftest_directories_collapse(self) -> None:
        write(self.root, "p/a.rego")
        write(self.root, "p/tests/a_test.rego")
        write(self.root, "q/b.rego")
        write(self.root, "p2/c.rego")
        self.assertEqual(
            discovery.discover(self.root)["conftest_policy_dirs"], ["p", "p2", "q"]
        )

    def test_root_conftest_directory_collapses_everything(self) -> None:
        write(self.root, "a.rego")
        write(self.root, "sub/b.rego")
        self.assertEqual(discovery.discover(self.root)["conftest_policy_dirs"], ["."])

    def test_deploy_directory_symlink_is_ignored(self) -> None:
        (self.root / "deploy").mkdir()
        (self.root / "deploy" / "flags").symlink_to(self.root, target_is_directory=True)
        write(self.root, "deploy/routes/r.yaml")
        self.assertEqual(
            discovery.discover(self.root)["deploy_dirs"], ["deploy/routes"]
        )


class IdentityTests(TempCase):
    def git_config(self, text: str) -> None:
        write(self.root, ".git/config", text)

    def test_slug_argument_wins_and_is_checked(self) -> None:
        self.git_config('[remote "origin"]\n\turl = https://github.com/a/b.git\n')
        self.assertEqual(
            discovery.project_identity(self.root, "own/slug"), ("repo", "own/slug")
        )
        with self.assertRaises(discovery.DiscoveryError):
            discovery.project_identity(self.root, "no-slash")

    def test_origin_url_forms(self) -> None:
        for url in (
            "https://github.com/acme/platform.git",
            "git@github.com:acme/platform.git",
            "https://github.com/acme/platform/",
        ):
            with self.subTest(url):
                self.git_config(
                    f'[core]\n\tbare = false\n[remote "upstream"]\n\turl = x/y\n'
                    f'[remote "origin"]\n\tfetch = +refs\n\turl = {url}\n'
                )
                self.assertEqual(
                    discovery.project_identity(self.root), ("repo", "acme/platform")
                )

    def test_fallbacks(self) -> None:
        self.assertEqual(
            discovery.project_identity(self.root), ("repo", "example/repo")
        )
        for text in (
            '[remote "origin"]\n\tfetch = +refs\n',
            '[remote "origin"]\n\turl = https://example.test/a/b.git\n',
            "[core]\n\tbare = false\n",
        ):
            with self.subTest(text):
                self.git_config(text)
                self.assertEqual(
                    discovery.project_identity(self.root), ("repo", "example/repo")
                )

    def test_config_that_is_a_symlink_or_too_large_is_ignored(self) -> None:
        real = write(
            self.root, "real", '[remote "origin"]\n\turl = git@github.com:a/b\n'
        )
        (self.root / ".git").mkdir()
        (self.root / ".git" / "config").symlink_to(real)
        self.assertEqual(discovery.project_identity(self.root)[1], "example/repo")
        (self.root / ".git" / "config").unlink()
        self.git_config('[remote "origin"]\n\turl = git@github.com:a/b\n')
        with mock.patch.object(discovery, "MAX_FILE_BYTES", 5):
            self.assertEqual(discovery.project_identity(self.root)[1], "example/repo")

    def test_odd_directory_names(self) -> None:
        odd = self.root.parent / "!!!"
        odd.mkdir()
        self.assertEqual(discovery.project_identity(odd), ("!!!", "example/repository"))
        self.assertEqual(
            discovery.project_identity("/"), ("repository", "example/repository")
        )


class BuildProfileTests(unittest.TestCase):
    def report(self, **changes: object) -> dict:
        base = {
            "charts": [],
            "kustomize_bases": [],
            "tiltfiles": [],
            "k3d_configs": [],
            "platform_roots": [],
            "pulumi_roots": [],
            "image_policy_dirs": [],
            "conftest_policy_dirs": [],
            "flag_files": {},
            "make": dict.fromkeys(discovery.MAKE_KEYS),
        }
        base.update(changes)
        return base

    def test_defaults_match_the_migration_defaults(self) -> None:
        self.assertEqual(discovery.default_sections(), migrate_profile._defaults())
        self.assertEqual(discovery.MAKE_KEYS, validate_profile.MAKE_KEYS)
        self.assertEqual(discovery.DEFAULT_GATES, validate_profile.DEFAULT_GATES)
        self.assertEqual(discovery.DEFAULT_MODELS, migrate_profile.DEFAULT_MODELS)
        self.assertEqual(
            discovery.TARGET_ORDER,
            tuple(
                kind
                for kind in (
                    "helm",
                    "kustomize",
                    "tilt",
                    "k3d",
                    "platform",
                    "pulumi",
                    "policy",
                )
            ),
        )
        self.assertEqual(set(discovery.TARGET_ORDER), validate_profile.TARGET_KINDS)

    def test_flag_capability_needs_both_files(self) -> None:
        one = discovery.build_profile(
            self.report(flag_files={"test": "deploy/flags/test.yaml"}), "n", "o/n"
        )
        none = discovery.build_profile(self.report(), "n", "o/n")
        self.assertEqual(one["capabilities"], {"flags": False})
        self.assertNotIn("flags", none)
        self.assertNotIn("capabilities", none)
        self.assertEqual(none["engines"], [])

    def test_ids_are_unique_and_valid(self) -> None:
        report = self.report(
            charts=["a/b", "a-b", "a.b", "x" * 200, "x" * 199 + "y"],
            platform_roots=["."],
            tiltfiles=["Tiltfile"],
            pulumi_roots=["infra"],
        )
        profile = discovery.build_profile(report, "n", "o/n")
        ids = [target["id"] for target in profile["targets"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[0:3], ["helm-a-b", "helm-a.b", "helm-a-b-2"])
        self.assertIn("tilt", ids)
        self.assertIn("platform", ids)
        self.assertEqual(profile["engines"], ["pulumi"])
        self.assertEqual(validate_profile.validate(profile), [])

    def test_policy_roots_are_shared_between_both_sources(self) -> None:
        report = self.report(image_policy_dirs=["p"], conftest_policy_dirs=["p", "q"])
        roots = [
            t["root"] for t in discovery.build_profile(report, "n", "o/n")["targets"]
        ]
        self.assertEqual(roots, ["p", "q"])

    def test_too_many_targets(self) -> None:
        with mock.patch.object(discovery, "MAX_TARGETS", 1):
            with self.assertRaises(discovery.DiscoveryError):
                discovery.build_profile(self.report(charts=["a", "b"]), "n", "o/n")


class CliTests(TempCase):
    def test_repository_that_is_not_a_directory(self) -> None:
        code, out, err = run("generate-profile", "--repo", str(self.root / "missing"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("error:", err)

    def test_os_errors_exit_two(self) -> None:
        with mock.patch.object(
            discovery, "discover", side_effect=OSError(13, "denied")
        ):
            code, _, err = run("generate-profile", "--repo", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("denied", err)

    def test_slug_option_and_invalid_slug(self) -> None:
        write(self.root, "charts/a/Chart.yaml", "name: a\n")
        code, out, _ = run(
            "generate-profile", "--repo", str(self.root), "--slug", "o/n"
        )
        self.assertEqual(code, 0)
        self.assertIn("repo: o/n", out)
        code, _, err = run(
            "generate-profile", "--repo", str(self.root), "--slug", "bad"
        )
        self.assertEqual(code, 2)
        self.assertIn("owner/name", err)

    def test_usage_error_has_no_command(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            devops_k8s.main([])
        self.assertEqual(raised.exception.code, 2)

    def test_generated_profile_passes_the_validator_cli(self) -> None:
        write(self.root, "charts/a/Chart.yaml", "name: a\n")
        code, out, _ = run("generate-profile", "--repo", str(self.root), "--write")
        self.assertEqual(code, 0)
        self.assertEqual(out, "WROTE: .claude/devops-sdlc.yml\n")
        with redirect_stdout(io.StringIO()) as printed:
            valid = validate_profile.main(["--repo", str(self.root)])
        self.assertEqual((valid, printed.getvalue()), (0, "VALID\n"))

    def test_report_is_json(self) -> None:
        write(self.root, "charts/a/Chart.yaml", "name: a\n")
        _, out, _ = run("generate-profile", "--repo", str(self.root), "--report")
        self.assertEqual(json.loads(out)["charts"], ["charts/a"])

    def test_script_entrypoint(self) -> None:
        write(self.root, "charts/a/Chart.yaml", "name: a\n")
        argv = ["devops_k8s.py", "generate-profile", "--repo", str(self.root)]
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", argv),
            redirect_stdout(out),
            self.assertRaises(SystemExit) as raised,
        ):
            runpy.run_path(
                str(PLUGIN / "scripts" / "devops_k8s.py"), run_name="__main__"
            )
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("schema_version: 2", out.getvalue())


SAMPLE_NAME = "tok" + "en-value-" + "0" * 12


class PlatformBlocksTests(TempCase):
    def profile(self, text: str) -> None:
        write(self.root, ".claude/devops-sdlc.yml", text)

    def catalog(self, text: str) -> Path:
        return write(self.root, "catalog.yml", text)

    def test_no_profile_or_no_block_prints_nothing(self) -> None:
        self.assertEqual(discovery.platform_blocks(self.root), [])
        self.profile("schema_version: 2\n")
        self.assertEqual(discovery.platform_blocks(self.root), [])

    def test_symlinked_profile_is_ignored(self) -> None:
        real = write(self.root, "real.yml", "components:\n  phase: P1\n")
        link = self.root / ".claude" / "devops-sdlc.yml"
        link.parent.mkdir()
        link.symlink_to(real)
        self.assertEqual(discovery.platform_blocks(self.root), [])

    def test_components_block_prints_phase_hash_and_count(self) -> None:
        self.profile("components:\n  phase: P2\n")
        write(self.root, "a/Chart.yaml")
        write(self.root, "b.txt")
        catalog = self.catalog(
            "components:\n"
            "  - id: C-01\n    globs:\n      - a/**\n      - zz/**\n"
            "  - id: C-02\n    globs:\n      - nothing/**\n"
            "  - id: C-03\n    globs: bad\n"
            "  - id: C-04\n    globs:\n      - ../x\n"
            "  - plain\n"
        )
        lines = discovery.platform_blocks(self.root, catalog)
        digest = hashlib.sha256(catalog.read_bytes()).hexdigest()
        self.assertEqual(
            lines,
            [
                "components: phase P2",
                f"components: catalog sha256 {digest}",
                "components: 1 matching components",
            ],
        )

    def test_unset_or_unknown_phase_and_plugin_catalog(self) -> None:
        self.profile("components: {}\n")
        lines = discovery.platform_blocks(self.root)
        self.assertEqual(lines[0], "components: phase unset")
        self.assertRegex(lines[1], r"^components: catalog sha256 [0-9a-f]{64}$")
        self.assertEqual(lines[2], "components: 0 matching components")
        self.profile("components: text\n")
        self.assertEqual(discovery.platform_blocks(self.root)[0], lines[0])

    def test_shipped_catalog_matches_the_tree(self) -> None:
        self.profile("components:\n  phase: P0\n")
        write(self.root, "platform/addons/cert-manager/values.yaml")
        write(self.root, "README.md")
        lines = discovery.platform_blocks(self.root)
        self.assertEqual(lines[2], "components: 1 matching components")
        write(self.root, "platform/addons/x/values.yaml")
        self.assertEqual(discovery.platform_blocks(self.root)[2], lines[2])

    def test_a_malformed_phase_is_unset(self) -> None:
        for text in ("[]", "{}", "[P1]", "7"):
            self.profile(f"components:\n  phase: {text}\n")
            with self.subTest(text):
                self.assertEqual(
                    discovery.platform_blocks(self.root)[0], "components: phase unset"
                )

    def test_a_symlinked_claude_directory_hides_the_profile(self) -> None:
        elsewhere = self.root.parent / (self.root.name + "-elsewhere")
        write(elsewhere, "devops-sdlc.yml", "components:\n  phase: P1\n")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        shutil.rmtree(self.root / ".claude", ignore_errors=True)
        (self.root / ".claude").symlink_to(elsewhere, target_is_directory=True)
        self.assertEqual(discovery.platform_blocks(self.root), [])

    def test_unreadable_catalog_is_an_error(self) -> None:
        self.profile("components:\n  phase: P1\n")
        for text in ("components: x\n", "- a\n", "components: [\n"):
            with self.subTest(text), self.assertRaises(discovery.DiscoveryError):
                discovery.platform_blocks(self.root, self.catalog(text))
        with self.assertRaises(discovery.DiscoveryError):
            discovery.platform_blocks(self.root, self.root / "missing.yml")

    def test_companions_and_mcp_list_names_without_credentials(self) -> None:
        self.profile(
            "companions:\n"
            "  - name: zeta\n    credential_env: [A_B]\n"
            "  - name: alpha\n"
            f"  - name: {SAMPLE_NAME} with space\n"
            "  - plain\n"
            "mcp:\n"
            "  servers:\n"
            "    - id: kubernetes\n      context: [local]\n"
            f"      credential_env: [{SAMPLE_NAME}]\n"
            "    - id: argocd\n      credential_path: proxy\n"
        )
        lines = discovery.platform_blocks(self.root)
        self.assertEqual(
            lines, ["companions: ?, alpha, zeta", "mcp: argocd, kubernetes"]
        )
        self.assertNotIn(SAMPLE_NAME, "\n".join(lines))
        self.assertNotIn("A_B", "\n".join(lines))

    def test_a_name_shaped_like_a_credential_is_not_printed(self) -> None:
        # built at run time so that no token-shaped literal sits in the source
        shaped = "AKIA" + "ABCDEFGHIJKLMNOP"
        self.profile(
            f"companions:\n  - name: {shaped}\n  - name: k8s-skills\n"
            f"mcp:\n  servers:\n    - id: {shaped}\n"
        )
        lines = discovery.platform_blocks(self.root)
        self.assertEqual(lines, ["companions: ?, k8s-skills", "mcp: ?"])
        self.assertNotIn(shaped, "\n".join(lines))

    def test_empty_or_malformed_lists_print_nothing(self) -> None:
        for text in (
            "companions: []\nmcp: {}\n",
            "companions: text\nmcp: text\n",
            "mcp:\n  servers: text\n",
        ):
            with self.subTest(text):
                self.profile(text)
                self.assertEqual(discovery.platform_blocks(self.root), [])

    def test_bad_profiles_are_errors(self) -> None:
        self.profile("- a\n")
        with self.assertRaises(discovery.DiscoveryError):
            discovery.platform_blocks(self.root)
        self.profile("a: [\n")
        with self.assertRaises(discovery.DiscoveryError):
            discovery.platform_blocks(self.root)
        self.profile("x: " + "y" * discovery.MAX_FILE_BYTES + "\n")
        with self.assertRaises(discovery.DiscoveryError):
            discovery.platform_blocks(self.root)

    def test_main_prints_lines_and_reports_errors(self) -> None:
        self.profile("companions:\n  - name: alpha\n")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = discovery.main(["--repo", str(self.root)])
        self.assertEqual(
            (code, out.getvalue(), err.getvalue()), (0, "companions: alpha\n", "")
        )
        self.profile("- a\n")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = discovery.main(["--repo", str(self.root)])
        self.assertEqual((code, out.getvalue()), (2, ""))
        self.assertIn("error:", err.getvalue())
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = discovery.main(["--repo", str(self.root / "missing")])
        self.assertEqual((code, out.getvalue()), (2, ""))
        self.assertIn("is not a directory", err.getvalue())

    def test_main_notes_a_symlinked_profile(self) -> None:
        real = write(self.root, "real.yml", "companions:\n  - name: alpha\n")
        link = self.root / ".claude" / "devops-sdlc.yml"
        link.parent.mkdir()
        link.symlink_to(real)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = discovery.main(["--repo", str(self.root)])
        self.assertEqual((code, out.getvalue()), (0, ""))
        self.assertIn("is a symlink and is ignored", err.getvalue())

    def test_main_notes_a_symlinked_claude_directory(self) -> None:
        elsewhere = self.root.parent / "elsewhere-claude"
        elsewhere.mkdir(exist_ok=True)
        self.addCleanup(elsewhere.rmdir)
        (self.root / ".claude").symlink_to(elsewhere, target_is_directory=True)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = discovery.main(["--repo", str(self.root)])
        self.assertEqual((code, out.getvalue()), (0, ""))
        self.assertIn("note: .claude is a symlink and is ignored", err.getvalue())

    def test_main_os_error_and_default_argv(self) -> None:
        self.profile("companions:\n  - name: alpha\n")
        err = io.StringIO()
        with (
            mock.patch.object(discovery, "platform_blocks", side_effect=OSError("no")),
            redirect_stderr(err),
        ):
            self.assertEqual(discovery.main(["--repo", str(self.root)]), 2)
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["discovery.py", "--repo", str(self.root)]),
            redirect_stdout(out),
        ):
            self.assertEqual(discovery.main(), 0)
        self.assertEqual(out.getvalue(), "companions: alpha\n")

    def test_script_entrypoint(self) -> None:
        self.profile("companions:\n  - name: alpha\n")
        argv = ["discovery.py", "--repo", str(self.root)]
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", argv),
            redirect_stdout(out),
            self.assertRaises(SystemExit) as raised,
        ):
            runpy.run_path(
                str(PLUGIN / "scripts" / "discovery.py"), run_name="__main__"
            )
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(out.getvalue(), "companions: alpha\n")


if __name__ == "__main__":
    unittest.main()
