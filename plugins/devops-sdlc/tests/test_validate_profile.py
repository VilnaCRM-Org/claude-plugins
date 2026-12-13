"""Tests of the profile v2 validator: core schema (Story 1.5), rollout rules (1.16)."""

from __future__ import annotations

import contextlib
import copy
import datetime
import io
import runpy
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

PROFILES = PLUGIN / "tests" / "fixtures" / "profiles"
SCRIPT = PLUGIN / "scripts" / "validate_profile.py"


def valid() -> dict:
    return miniyaml.loads((PROFILES / "valid.yml").read_text(encoding="utf-8"))


def keys(profile) -> list[str]:
    return [key for key, _ in validate_profile.validate(profile)]


def run_cli(*arguments: str) -> tuple[int, str]:
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = validate_profile.main(list(arguments))
    return code, output.getvalue()


class ValidProfileTests(unittest.TestCase):
    def test_valid_fixture_prints_valid_and_exits_zero(self):
        code, text = run_cli("--profile", str(PROFILES / "valid.yml"))
        self.assertEqual((code, text), (0, "VALID\n"))

    def test_load_profile_returns_the_parsed_object(self):
        self.assertEqual(validate_profile.load_profile(PROFILES / "valid.yml"), valid())

    def test_load_profile_reads_the_default_path_under_repo(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / ".claude" / "devops-sdlc.yml"
            target.parent.mkdir()
            target.write_text((PROFILES / "valid.yml").read_text(encoding="utf-8"))
            self.assertEqual(validate_profile.load_profile(repo=directory), valid())
            self.assertEqual(run_cli("--repo", directory), (0, "VALID\n"))

    def test_null_make_value_is_accepted_and_kept_null(self):
        profile = valid()
        self.assertIsNone(profile["make"]["contract_lint"])
        self.assertEqual(validate_profile.validate(profile), [])
        self.assertIsNone(
            validate_profile.load_profile(PROFILES / "valid.yml")["make"][
                "contract_lint"
            ]
        )

    def test_dict_context_entry_without_writable_is_accepted(self):
        profile = valid()
        profile["contexts"]["main"] = [{"name": "acme-main"}]
        self.assertEqual(validate_profile.validate(profile), [])

    def test_local_context_may_be_writable(self):
        profile = valid()
        profile["contexts"]["local"] = [{"name": "k3d-dev", "writable": True}]
        self.assertEqual(validate_profile.validate(profile), [])

    def test_exact_versions_with_prefix_and_suffix_are_accepted(self):
        profile = valid()
        profile["versions"]["tool"] = {"version": "v1.2.3-rc.1", "date": "2026-12-02"}
        self.assertEqual(validate_profile.validate(profile), [])


class InvalidFixtureTests(unittest.TestCase):
    EXPECTED = {
        "unknown-key": "surprise",
        "missing-required-key": "platform_contract",
        "quality-looser": "quality.max_trivy_high_critical",
        "make-raw-command": "make.helm_lint",
        "make-path-separator": "make.kubeconform",
        "versions-latest": "versions.helm.version",
        "versions-floating-range": "versions.kubectl.version",
        "context-writable": "contexts.main",
        "context-in-two-lists": "contexts.rehearsal",
        "scale-looser": "scale.quick_max_lines",
        "engine-unknown": "engines",
        "target-duplicate-id": "targets[1].id",
        "versions-missing-date": "versions.helm.date",
        "models-review-sonnet": "models.review",
        "models-judge-sonnet": "models.judge",
        "models-implement-opus": "models.implement",
        "models-plan-other": "models.plan",
    }

    def test_every_invalid_fixture_is_covered_and_at_least_twelve(self):
        names = {path.stem for path in (PROFILES / "invalid").glob("*.yml")}
        self.assertEqual(names, set(self.EXPECTED))
        self.assertGreaterEqual(len(names), 12)

    def test_each_invalid_fixture_exits_one_with_one_violation_line(self):
        for name, key in self.EXPECTED.items():
            with self.subTest(fixture=name):
                code, text = run_cli(
                    "--profile", str(PROFILES / "invalid" / f"{name}.yml")
                )
                lines = text.splitlines()
                self.assertEqual(code, 1)
                self.assertEqual(len(lines), 1)
                self.assertTrue(lines[0].startswith(f"VIOLATION: {key}: "), lines[0])

    def test_model_routing_accepts_the_right_families(self):
        profile = valid()
        profile["models"].update(
            review="claude-opus-9", judge="claude-opus-x", plan="claude-sonnet-1"
        )
        self.assertEqual(validate_profile.validate(profile), [])


class RuleTests(unittest.TestCase):
    def mutated(self, section: str, value) -> list[str]:
        profile = valid()
        profile[section] = value
        return keys(profile)

    def test_root_must_be_a_mapping_and_empty_input_is_refused(self):
        self.assertEqual(keys([]), ["profile"])
        self.assertEqual(keys(None), ["profile"])

    def test_schema_version_must_be_the_integer_two(self):
        for value in (1, True, "2", None):
            with self.subTest(value=value):
                self.assertEqual(
                    self.mutated("schema_version", value), ["schema_version"]
                )

    def test_project_rules(self):
        self.assertEqual(self.mutated("project", []), ["project"])
        self.assertEqual(
            sorted(keys({**valid(), "project": {"name": "", "repo": "nope"}})),
            ["project.name", "project.repo"],
        )
        long_name = {"name": "x" * 161, "repo": "a/b"}
        self.assertEqual(self.mutated("project", long_name), ["project.name"])
        self.assertEqual(
            sorted(self.mutated("project", {})), ["project.name", "project.repo"]
        )

    def test_target_rules(self):
        self.assertEqual(self.mutated("targets", []), ["targets"])
        self.assertEqual(self.mutated("targets", "x"), ["targets"])
        self.assertEqual(self.mutated("targets", ["x"]), ["targets[0]"])
        bad = {"id": "-bad", "kind": "terraform", "root": "../out"}
        self.assertEqual(
            self.mutated("targets", [bad]),
            ["targets[0].id", "targets[0].kind", "targets[0].root"],
        )
        self.assertEqual(
            self.mutated("targets", [{"id": 4, "kind": "helm", "root": "/abs"}]),
            ["targets[0].id", "targets[0].root"],
        )
        self.assertEqual(
            self.mutated("targets", [{"id": "a", "kind": "helm", "root": "."}]), []
        )
        self.assertEqual(
            self.mutated("targets", [{}]),
            ["targets[0].id", "targets[0].kind", "targets[0].root"],
        )
        too_many = [{"id": f"t{n}", "kind": "helm", "root": "."} for n in range(101)]
        self.assertEqual(self.mutated("targets", too_many), ["targets"])

    def test_make_rules(self):
        self.assertEqual(self.mutated("make", []), ["make"])
        profile = valid()
        profile["make"].update(helm_lint=7, promtool="a;b", conftest="a\\b")
        profile["make"]["extra"] = "x"
        del profile["make"]["k3d_up"]
        self.assertEqual(
            sorted(keys(profile)),
            [
                "make.conftest",
                "make.extra",
                "make.helm_lint",
                "make.k3d_up",
                "make.promtool",
            ],
        )

    def test_make_value_forms(self):
        for value in ("a b", "a&&b", "a|b", "$X", "a;b", "", "-x"):
            with self.subTest(value=value):
                profile = valid()
                profile["make"]["helm_lint"] = value
                self.assertEqual(keys(profile), ["make.helm_lint"])
        for value in ("a/b", "./a", "a\\b"):
            with self.subTest(value=value):
                profile = valid()
                profile["make"]["helm_lint"] = value
                self.assertEqual(keys(profile), ["make.helm_lint"])

    def test_quality_rules(self):
        self.assertEqual(self.mutated("quality", []), ["quality"])
        profile = valid()
        profile["quality"]["max_kube_linter_findings"] = -1
        profile["quality"]["max_policy_failures"] = True
        profile["quality"]["max_trivy_high_critical"] = 1
        profile["quality"]["required_gates"] = ["G1"]
        self.assertEqual(
            sorted(set(keys(profile))),
            [
                "quality.max_kube_linter_findings",
                "quality.max_policy_failures",
                "quality.max_trivy_high_critical",
                "quality.required_gates",
            ],
        )
        profile["quality"]["required_gates"] = "G1"
        self.assertIn("quality.required_gates", keys(profile))
        profile = valid()
        profile["quality"]["required_gates"].append("X9")
        self.assertEqual(keys(profile), [])
        self.assertEqual(
            sorted(self.mutated("quality", {})),
            [
                "quality.max_kube_linter_findings",
                "quality.max_policy_failures",
                "quality.max_trivy_high_critical",
                "quality.required_gates",
            ],
        )

    def test_scale_rules(self):
        self.assertEqual(self.mutated("scale", []), ["scale"])
        profile = valid()
        profile["scale"]["enterprise_min_services"] = 4
        profile["scale"]["quick_max_lines"] = "many"
        profile["scale"]["service_roots"] = "charts/"
        profile["scale"]["shared_globs"] = [""]
        self.assertEqual(
            keys(profile),
            [
                "scale.quick_max_lines",
                "scale.enterprise_min_services",
                "scale.service_roots",
                "scale.shared_globs",
            ],
        )
        profile = valid()
        profile["scale"]["quick_max_lines"] = 100
        profile["scale"]["enterprise_min_services"] = 2
        self.assertEqual(keys(profile), [])
        self.assertEqual(
            sorted(self.mutated("scale", {})),
            ["scale.enterprise_min_services", "scale.quick_max_lines"],
        )

    def test_platform_contract_rules(self):
        for value in ("", "/abs/x.yml", "../x.yml", 3, "a\\b", "C:/x", "d:y"):
            with self.subTest(value=value):
                self.assertEqual(
                    self.mutated("platform_contract", value), ["platform_contract"]
                )

    def test_context_rules(self):
        self.assertEqual(self.mutated("contexts", []), ["contexts"])
        self.assertEqual(
            self.mutated("contexts", {"local": "k3d-*", "main": [], "rehearsal": []}),
            ["contexts.local"],
        )
        bad = {"local": [3], "main": [{"name": ""}], "rehearsal": [{"x": "y"}]}
        self.assertEqual(
            self.mutated("contexts", bad),
            ["contexts.local", "contexts.main", "contexts.rehearsal"],
        )
        mixed = {
            "local": ["a"],
            "main": ["a", {"name": "b", "writable": True}],
            "rehearsal": [{"name": "c", "writable": "yes"}],
        }
        self.assertEqual(
            self.mutated("contexts", mixed),
            ["contexts.main", "contexts.main", "contexts.rehearsal"],
        )
        self.assertEqual(
            self.mutated("contexts", {"local": [], "main": []}),
            ["contexts.rehearsal"],
        )
        star = {"local": ["*"], "main": ["prod"], "rehearsal": ["reh"]}
        self.assertEqual(
            self.mutated("contexts", star), ["contexts.local", "contexts.local"]
        )
        self.assertEqual(
            self.mutated(
                "contexts", {"local": ["k3d-*"], "main": ["prod"], "rehearsal": []}
            ),
            [],
        )
        dup = {"local": ["a", "a"], "main": [], "rehearsal": []}
        self.assertEqual(self.mutated("contexts", dup), ["contexts.local"])
        extra = {"local": [], "main": [], "rehearsal": [], "prod": []}
        self.assertEqual(self.mutated("contexts", extra), ["contexts.prod"])

    def test_engine_rules(self):
        self.assertEqual(self.mutated("engines", "pulumi"), ["engines"])
        self.assertEqual(self.mutated("engines", ["pulumi", "terraspace"]), ["engines"])
        self.assertEqual(self.mutated("engines", ["pulumi", "pulumi"]), ["engines"])
        self.assertEqual(self.mutated("engines", []), [])

    def test_model_rules(self):
        self.assertEqual(self.mutated("models", []), ["models"])
        self.assertEqual(
            sorted(self.mutated("models", {"review": 5, "judge": "claude-opus-1"})),
            ["models.implement", "models.plan", "models.review"],
        )

    def test_version_rules(self):
        self.assertEqual(self.mutated("versions", []), ["versions"])
        self.assertEqual(self.mutated("versions", {}), [])
        self.assertEqual(self.mutated("versions", {"a": 3}), ["versions.a"])
        for value in ("*", "~1.2", ">=1", "1.x", "LATEST", 1.5, ""):
            with self.subTest(value=value):
                entry = {"version": value, "date": "2026-12-01"}
                self.assertEqual(
                    self.mutated("versions", {"a": entry}), ["versions.a.version"]
                )
        self.assertEqual(
            self.mutated("versions", {"a": {"date": "2026-12-01"}}),
            ["versions.a.version"],
        )
        for date_value in ("2026-13-45", "yesterday", 20261201, None):
            with self.subTest(date=date_value):
                entry = {"version": "1.0.0", "date": date_value}
                self.assertEqual(
                    self.mutated("versions", {"a": entry}), ["versions.a.date"]
                )
        entry = {"version": "1.0.0", "date": "2026-12-01", "source": ""}
        self.assertEqual(self.mutated("versions", {"a": entry}), ["versions.a.source"])
        entry = {"version": "1.0.0", "date": "2026-12-01", "extra": 1}
        self.assertEqual(self.mutated("versions", {"a": entry}), ["versions.a.extra"])

    def test_every_optional_key_may_be_absent(self):
        profile = valid()
        for key in validate_profile.OPTIONAL_KEYS:
            profile.pop(key, None)
        self.assertEqual(validate_profile.validate(profile), [])

    def test_versions_unverified_is_a_list_of_unique_names(self):
        self.assertEqual(self.mutated("versions_unverified", ["vector"]), [])
        for bad in ("vector", [1], [""]):
            with self.subTest(bad=bad):
                self.assertEqual(
                    self.mutated("versions_unverified", bad), ["versions_unverified"]
                )
        self.assertEqual(
            self.mutated("versions_unverified", ["vector", "vector"]),
            ["versions_unverified"],
        )

    def test_observability_and_verification_have_no_value_rules(self):
        profile = valid()
        profile["observability"] = {"anything": True}
        profile["verification"] = 3
        self.assertEqual(validate_profile.validate(profile), [])

    def test_profile_error_message_lists_findings(self):
        error = validate_profile.ProfileError([("a", "b"), ("c", "d")])
        self.assertEqual(str(error), "a: b; c: d")
        self.assertEqual(error.findings, [("a", "b"), ("c", "d")])


def reasons(profile, **kwargs) -> list[str]:
    return [
        f"{key}: {reason}"
        for key, reason in validate_profile.validate(profile, **kwargs)
    ]


class RolloutTests(unittest.TestCase):
    def rollout(self, **values) -> list[str]:
        profile = valid()
        profile["rollout"].update(values)
        return keys(profile)

    def test_defaults_and_tighter_values_pass(self):
        self.assertEqual(self.rollout(), [])
        self.assertEqual(
            self.rollout(
                soak_seconds=3600,
                min_requests=9000,
                max_error_ratio=0,
                max_p95_seconds=0.1,
            ),
            [],
        )
        profile = valid()
        profile["rollout"] = {}
        self.assertEqual(keys(profile), [])

    def test_looser_values_name_their_key(self):
        for key, value in (
            ("soak_seconds", 1799),
            ("min_requests", 4999),
            ("max_error_ratio", 0.002),
            ("max_p95_seconds", 0.31),
            ("max_p95_seconds", 1),
        ):
            with self.subTest(key=key, value=value):
                self.assertEqual(self.rollout(**{key: value}), [f"rollout.{key}"])

    def test_wrong_types_are_refused(self):
        for key, value in (
            ("soak_seconds", "1800"),
            ("soak_seconds", True),
            ("soak_seconds", -1),
            ("min_requests", 5000.5),
            ("max_error_ratio", "x"),
            ("max_p95_seconds", -0.1),
            ("max_error_ratio", False),
        ):
            with self.subTest(key=key, value=value):
                self.assertEqual(self.rollout(**{key: value}), [f"rollout.{key}"])

    def test_shape_and_unknown_key(self):
        profile = valid()
        profile["rollout"] = []
        self.assertEqual(keys(profile), ["rollout"])
        self.assertEqual(self.rollout(extra=1), ["rollout.extra"])

    def test_rollout_fixtures(self):
        for name, key in (
            ("loose-soak", "rollout.soak_seconds"),
            ("bad-guardrail", "rollout.business_guardrails"),
        ):
            with self.subTest(fixture=name):
                code, text = run_cli(
                    "--profile", str(PROFILES / "rollout" / f"{name}.yml")
                )
                self.assertEqual(code, 1)
                self.assertTrue(text.startswith(f"VIOLATION: {key}: "), text)


class GuardrailTests(unittest.TestCase):
    ENTRY = {
        "name": "checkout",
        "query": 'rate(x{service="{service}",env="{env}"}[5m])',
        "comparator": "min",
        "threshold": 0.5,
    }

    def guardrails(self, value) -> list[str]:
        profile = valid()
        profile["rollout"]["business_guardrails"] = value
        return keys(profile)

    def test_empty_and_sound_lists_pass(self):
        self.assertEqual(self.guardrails([]), [])
        second = {**self.ENTRY, "name": "signup", "comparator": "max", "threshold": 3}
        self.assertEqual(self.guardrails([self.ENTRY, second]), [])

    def test_each_defect_is_a_guardrail_violation(self):
        missing = {k: v for k, v in self.ENTRY.items() if k != "threshold"}
        cases = {
            "not a list": "x",
            "not a mapping": ["x"],
            "missing field": [missing],
            "extra field": [{**self.ENTRY, "extra": 1}],
            "empty name": [{**self.ENTRY, "name": " "}],
            "unknown comparator": [{**self.ENTRY, "comparator": "avg"}],
            "string threshold": [{**self.ENTRY, "threshold": "1"}],
            "boolean threshold": [{**self.ENTRY, "threshold": True}],
            "no service": [{**self.ENTRY, "query": "up{env='{env}'}"}],
            "no env": [{**self.ENTRY, "query": "up{service='{service}'}"}],
            "query not text": [{**self.ENTRY, "query": 3}],
            "duplicate name": [self.ENTRY, dict(self.ENTRY)],
        }
        for label, value in cases.items():
            with self.subTest(case=label):
                self.assertEqual(
                    self.guardrails(value), ["rollout.business_guardrails"]
                )


class WaitAndRepoTests(unittest.TestCase):
    def test_wait_bounds(self):
        for interval, polls, expected in (
            (60, 1, []),
            (600, 6, []),
            (59, 1, ["wait.interval_seconds"]),
            (601, 6, ["wait.interval_seconds"]),
            (60, 0, ["wait.polls"]),
            (60, 7, ["wait.polls"]),
            ("60", True, ["wait.interval_seconds", "wait.polls"]),
        ):
            with self.subTest(interval=interval, polls=polls):
                profile = valid()
                profile["wait"] = {"interval_seconds": interval, "polls": polls}
                self.assertEqual(keys(profile), expected)

    def test_wait_shape(self):
        profile = valid()
        profile["wait"] = {"extra": 1}
        self.assertEqual(keys(profile), ["wait.extra"])
        profile["wait"] = 3
        self.assertEqual(keys(profile), ["wait"])

    def test_platform_repo_needs_org_app(self):
        profile = valid()
        del profile["org_app"]
        self.assertEqual(keys(profile), ["org_app"])
        del profile["platform_repo"]
        self.assertEqual(keys(profile), [])
        profile["org_app"] = " "
        self.assertEqual(keys(profile), ["org_app"])
        profile = valid()
        profile["platform_repo"] = "not a repo"
        self.assertEqual(keys(profile), ["platform_repo"])

    def test_contexts_naming_another_context_are_unknown_keys(self):
        profile = valid()
        profile["contexts"]["prod"] = ["acme-prod"]
        self.assertEqual(keys(profile), ["contexts.prod"])

    def test_flags_capability_needs_both_flag_files(self):
        profile = valid()
        del profile["flags"]["files"]["prod"]
        self.assertEqual(keys(profile), ["capabilities.flags"])
        profile["flags"] = {}
        self.assertEqual(keys(profile), ["capabilities.flags"])
        profile["flags"] = {"files": "x"}
        self.assertEqual(keys(profile), ["flags.files", "capabilities.flags"])
        profile["flags"] = 3
        self.assertEqual(keys(profile), ["flags", "capabilities.flags"])
        profile["capabilities"]["flags"] = False
        self.assertEqual(keys(profile), ["flags"])

    def test_flag_file_paths_and_capability_values(self):
        profile = valid()
        profile["flags"]["files"]["test"] = "../x"
        profile["flags"]["files"]["extra"] = "y"
        self.assertEqual(keys(profile), ["flags.files.extra", "flags.files.test"])
        profile = valid()
        profile["capabilities"] = {"run_in_container": "no"}
        self.assertEqual(keys(profile), ["capabilities.run_in_container"])
        profile["capabilities"] = []
        self.assertEqual(keys(profile), ["capabilities"])


class ImagesTests(unittest.TestCase):
    def pattern(self, value) -> list[str]:
        profile = valid()
        profile["images"] = {"local_registry_pattern": value}
        return keys(profile)

    def test_local_patterns_pass(self):
        for value in (
            "k3d-registry.localhost:*/*",
            "k3d-registry:5000/*",
            "localhost:5000/*",
            "localhost/*",
            "*.localhost:*/*",
        ):
            with self.subTest(value=value):
                self.assertEqual(self.pattern(value), [])

    def test_other_registries_are_refused(self):
        for value in (
            "ghcr.io/*",
            "docker.io/*",
            "k3d-evil.example.com/*",
            "localhost.evil.com/*",
            "*/*",
            "",
            3,
        ):
            with self.subTest(value=value):
                self.assertEqual(self.pattern(value), ["images.local_registry_pattern"])

    def test_shape_and_unknown_key(self):
        profile = valid()
        profile["images"] = {"extra": 1}
        self.assertEqual(keys(profile), ["images.extra"])
        profile["images"] = {}
        self.assertEqual(keys(profile), [])
        profile["images"] = "k3d-registry"
        self.assertEqual(keys(profile), ["images"])


class HostingScopeTests(unittest.TestCase):
    APPROVED = {
        "prefix": "digitalocean:",
        "approved_by": "maintainer",
        "approval_ref": "acme/platform#14",
    }

    def extra(self, value) -> list[str]:
        profile = valid()
        profile["hosting_scope"]["extra_allow"] = value
        return keys(profile)

    def test_approved_entry_passes(self):
        self.assertEqual(self.extra([self.APPROVED]), [])

    def test_each_defect_exits_with_its_key(self):
        no_ref = {k: v for k, v in self.APPROVED.items() if k != "approval_ref"}
        base = "hosting_scope.extra_allow[0]"
        cases = {
            "missing approval_ref": (no_ref, f"{base}.approval_ref"),
            "empty prefix": ({**self.APPROVED, "prefix": ""}, f"{base}.prefix"),
            "wildcard prefix": ({**self.APPROVED, "prefix": "*"}, f"{base}.prefix"),
            "partial wildcard": ({**self.APPROVED, "prefix": "do*"}, f"{base}.prefix"),
            "non-text prefix": ({**self.APPROVED, "prefix": 4}, f"{base}.prefix"),
            "blank approver": (
                {**self.APPROVED, "approved_by": " "},
                f"{base}.approved_by",
            ),
        }
        for label, (entry, key) in cases.items():
            with self.subTest(case=label):
                self.assertEqual(self.extra([entry]), [key])
        self.assertEqual(self.extra(["x"]), [base])
        self.assertEqual(self.extra("x"), ["hosting_scope.extra_allow"])

    def test_preview_artifact_with_pulumi(self):
        for value in ("pulumi-preview", "a.b_c-1"):
            with self.subTest(value=value):
                profile = valid()
                profile["hosting_scope"]["preview_artifact"] = value
                self.assertEqual(keys(profile), [])
        for value in ("a/b", "a b", "..", "a..b", "a;b", "$X", "", "a\nb", 3):
            with self.subTest(value=value):
                profile = valid()
                profile["hosting_scope"]["preview_artifact"] = value
                self.assertEqual(keys(profile), ["hosting_scope.preview_artifact"])

    def test_preview_artifact_is_not_checked_without_pulumi(self):
        profile = valid()
        profile["engines"] = []
        profile["hosting_scope"]["preview_artifact"] = "a/b"
        self.assertEqual(keys(profile), [])
        profile["engines"] = "pulumi"
        self.assertEqual(keys(profile), ["engines"])

    def test_shape_and_unknown_key(self):
        profile = valid()
        profile["hosting_scope"] = {"extra": 1}
        self.assertEqual(keys(profile), ["hosting_scope.extra"])
        profile["hosting_scope"] = []
        self.assertEqual(keys(profile), ["hosting_scope"])


class BootstrapTests(unittest.TestCase):
    REPO = PROFILES / "bootstrap"
    TODAY = datetime.date(2027, 1, 15)

    def boot(self) -> dict:
        return miniyaml.loads((self.REPO / "valid.yml").read_text(encoding="utf-8"))

    def found(self, profile, repo=None) -> list[str]:
        findings = validate_profile.validate(
            profile, repo=repo or self.REPO, today=self.TODAY
        )
        return [key for key, _ in findings]

    def test_r3_waiver_with_approval_exits_zero(self):
        code, text = run_cli(
            "--profile", str(self.REPO / "valid.yml"), "--repo", str(self.REPO)
        )
        self.assertEqual((code, text), (0, "VALID\n"))
        self.assertEqual(self.found(self.boot()), [])

    def test_until_may_be_today_but_not_earlier(self):
        profile = self.boot()
        profile["bootstrap"]["until"] = "2027-01-15"
        self.assertEqual(self.found(profile), [])
        profile["bootstrap"]["until"] = "2027-01-14"
        self.assertEqual(self.found(profile), ["bootstrap.until"])

    def test_default_today_is_the_clock(self):
        profile = self.boot()
        findings = validate_profile.validate(profile, repo=self.REPO)
        self.assertEqual(findings, [])
        profile["bootstrap"]["until"] = "2000-01-01"
        findings = validate_profile.validate(profile, repo=self.REPO)
        self.assertEqual([key for key, _ in findings], ["bootstrap.until"])

    def test_forbidden_cases_exit_one(self):
        def mutate(change):
            profile = self.boot()
            change(profile)
            return sorted(set(self.found(profile)))

        cases = {
            "other gate": (
                lambda p: p["bootstrap"].update(waive=["R3", "G1"]),
                "bootstrap.waive",
            ),
            "waive not a list": (
                lambda p: p["bootstrap"].update(waive="R3"),
                "bootstrap.waive",
            ),
            "empty waive": (
                lambda p: p["bootstrap"].update(waive=[]),
                "bootstrap.waive",
            ),
            "no approver": (
                lambda p: p["bootstrap"].pop("approved_by"),
                "bootstrap.approved_by",
            ),
            "no ref": (
                lambda p: p["bootstrap"].pop("approval_ref"),
                "bootstrap.approval_ref",
            ),
            "blank ref": (
                lambda p: p["bootstrap"].update(approval_ref=""),
                "bootstrap.approval_ref",
            ),
            "no until": (lambda p: p["bootstrap"].pop("until"), "bootstrap.until"),
            "bad until": (
                lambda p: p["bootstrap"].update(until="soon"),
                "bootstrap.until",
            ),
            "no repositories": (
                lambda p: p["bootstrap"].pop("repositories"),
                "bootstrap.repositories",
            ),
            "empty repositories": (
                lambda p: p["bootstrap"].update(repositories=[]),
                "bootstrap.repositories",
            ),
            "other repository": (
                lambda p: p["bootstrap"].update(repositories=["acme/other"]),
                "bootstrap.repositories",
            ),
            "stack_test set": (
                lambda p: p["make"].update(stack_test="stack-test"),
                "bootstrap",
            ),
            "unknown key": (
                lambda p: p["bootstrap"].update(extra=1),
                "bootstrap.extra",
            ),
            "ceiling zero": (
                lambda p: p["bootstrap"].update(contract_version_ceiling=0),
                "bootstrap.contract_version_ceiling",
            ),
        }
        for label, (change, key) in cases.items():
            with self.subTest(case=label):
                self.assertEqual(mutate(change), [key])

    def test_non_mapping_bootstrap_and_null(self):
        profile = self.boot()
        profile["bootstrap"] = "yes"
        self.assertEqual(self.found(profile), ["bootstrap"])
        profile["bootstrap"] = None
        self.assertEqual(self.found(profile), [])

    def test_available_stack_forbids_bootstrap(self):
        lines = reasons(self.boot(), repo=self.REPO / "available", today=self.TODAY)
        self.assertEqual(lines, ["bootstrap: forbidden: stack.status is available"])

    def test_contract_version_above_the_ceiling_is_refused(self):
        profile = self.boot()
        profile["bootstrap"]["contract_version_ceiling"] = 1
        self.assertEqual(self.found(profile), [])
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "contract" / "platform-contract.yml"
            target.parent.mkdir()
            target.write_text("contract_version: 2\nstack:\n  status: planned\n")
            self.assertEqual(
                self.found(profile, repo=directory),
                ["bootstrap.contract_version_ceiling"],
            )

    def test_unreadable_contract_is_a_finding(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.found(self.boot(), repo=directory), ["bootstrap"])
            contract = Path(directory) / "contract" / "platform-contract.yml"
            contract.parent.mkdir()
            contract.write_text("- just\n- a list\n")
            self.assertEqual(self.found(self.boot(), repo=directory), ["bootstrap"])
            contract.write_text("a: 1\na: 2\n")
            self.assertEqual(self.found(self.boot(), repo=directory), ["bootstrap"])
        profile = self.boot()
        profile["platform_contract"] = "../escape.yml"
        self.assertEqual(self.found(profile), ["platform_contract", "bootstrap"])

    def test_contract_without_stack_block_is_not_available(self):
        with tempfile.TemporaryDirectory() as directory:
            contract = Path(directory) / "contract" / "platform-contract.yml"
            contract.parent.mkdir()
            contract.write_text("contract_version: 1\nstack: planned\n")
            self.assertEqual(self.found(self.boot(), repo=directory), [])

    def test_missing_project_still_reports_the_repository(self):
        profile = self.boot()
        profile["project"] = []
        self.assertEqual(
            sorted(self.found(profile)), ["bootstrap.repositories", "project"]
        )

    def test_load_profile_takes_the_date_for_the_expiry(self):
        profile = self.REPO / "valid.yml"
        with tempfile.TemporaryDirectory() as directory:
            text = profile.read_text(encoding="utf-8").replace(
                "2999-12-31", "2027-01-01"
            )
            expired = Path(directory) / "expired.yml"
            expired.write_text(text, encoding="utf-8")
            with self.assertRaises(validate_profile.ProfileError):
                validate_profile.load_profile(expired, repo=self.REPO, today=self.TODAY)
            loaded = validate_profile.load_profile(
                expired, repo=self.REPO, today=datetime.date(2026, 12, 1)
            )
            self.assertEqual(loaded["bootstrap"]["until"], "2027-01-01")

    def test_load_profile_reads_the_contract_under_repo(self):
        loaded = validate_profile.load_profile(self.REPO / "valid.yml", repo=self.REPO)
        self.assertEqual(loaded["bootstrap"]["waive"], ["R3"])
        with self.assertRaises(validate_profile.ProfileError):
            validate_profile.load_profile(
                self.REPO / "valid.yml", repo=self.REPO / "available"
            )


class LoadFailureTests(unittest.TestCase):
    def test_missing_file_and_bad_yaml_and_bad_bytes_are_violations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            missing = root / "missing.yml"
            broken = root / "broken.yml"
            broken.write_text("a: 1\na: 2\n")
            binary = root / "binary.yml"
            binary.write_bytes(b"\xff\xfe\x00")
            empty = root / "empty.yml"
            empty.write_text("")
            for path in (missing, broken, binary, empty):
                with self.subTest(path=path.name):
                    code, text = run_cli("--profile", str(path))
                    self.assertEqual(code, 1)
                    self.assertTrue(text.startswith("VIOLATION: profile: "), text)
            self.assertIn("cannot read", run_cli("--profile", str(missing))[1])
            with self.assertRaises(validate_profile.ProfileError):
                validate_profile.load_profile(missing)


class EntrypointTests(unittest.TestCase):
    def test_isolated_script_run_prints_valid(self):
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                str(SCRIPT),
                "--profile",
                str(PROFILES / "valid.yml"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (0, "VALID\n"))

    def test_main_guard_exits_with_the_status(self):
        output = io.StringIO()
        argv = ["validate_profile.py", "--profile", str(PROFILES / "valid.yml")]
        with (
            unittest.mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(output),
            self.assertRaises(SystemExit) as stopped,
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(stopped.exception.code, 0)
        self.assertEqual(output.getvalue(), "VALID\n")


def epic8() -> dict:
    """A valid profile that carries every Epic 8 key (built at test time)."""
    profile = valid()
    families = [
        {
            "name": name,
            "group": f"{name}.example.io",
            "kinds": ["Thing"],
            "schema_dir": f"tests/fixtures/crd/{name}",
            "date": "2026-12-12",
        }
        for name in validate_profile.DEFAULT_CRD_FAMILIES
    ]
    profile["quality"].update(
        crd_families=families,
        conditional_gates=list(validate_profile.DEFAULT_CONDITIONAL_GATES),
        max_qa_minutes=150,
    )
    profile["components"] = {
        "phase": "P1",
        "decisions": ["docs/decisions/relay.md"],
        "org_ids_file": "tests/fixtures/org-plan-ids.txt",
        "non_component_globs": ["docs/**", "tests/[a-z]*", "{a,b}/*.md"],
    }
    profile["drills"] = {
        "pitr-restore": {
            "components": ["C-31"],
            "records": [
                {"artifact": "pitr-manual", "max_age_days": 30, "required_from": "P1"},
                {"artifact": "pitr-weekly", "max_age_days": 7, "required_from": "P3"},
            ],
        },
        "node-loss": {
            "components": ["C-05"],
            "records": [
                {"artifact": "node.loss", "max_age_days": 90, "required_from": "P2"}
            ],
        },
    }
    profile["cost"] = {
        "cap_usd_incl_vat": 125,
        "vat_percent": 20,
        "scenario": "worst",
        "price_table": {
            "server_price_eur": 15.5,
            "second_region_fee_eur": 5,
            "usd_per_eur": 1.3,
        },
    }
    profile["runner"] = {"vcpu": 4, "memory_gb": 16}
    for key in validate_profile.EXTRA_MAKE_KEYS:
        profile["make"][key] = key.replace("_", "-")
    return profile


class Epic8Tests(unittest.TestCase):
    def mutate(self, edit) -> list[str]:
        profile = epic8()
        edit(profile)
        return keys(profile)

    def test_full_epic8_profile_and_a_profile_without_it_pass(self):
        self.assertEqual(validate_profile.validate(epic8()), [])
        self.assertEqual(validate_profile.validate(valid()), [])

    def test_crd_families(self):
        def drop(p):
            del p["quality"]["crd_families"][0]

        def bad_dir(p):
            p["quality"]["crd_families"][0]["schema_dir"] = "../x"

        def absolute(p):
            p["quality"]["crd_families"][0]["schema_dir"] = "/etc"

        def no_date(p):
            del p["quality"]["crd_families"][0]["date"]

        def bad_kinds(p):
            p["quality"]["crd_families"][1]["kinds"] = []

        def extra(p):
            p["quality"]["crd_families"].append(
                {**p["quality"]["crd_families"][0], "name": "edge-gateway"}
            )

        for edit in (drop,):
            self.assertEqual(self.mutate(edit), ["quality.crd_families"])
        # A malformed entry does not count as its family, so the default is missing.
        both = ["quality.crd_families[0]", "quality.crd_families"]
        for edit in (bad_dir, absolute, no_date):
            self.assertEqual(self.mutate(edit), both)
        self.assertEqual(
            self.mutate(bad_kinds), ["quality.crd_families[1]", "quality.crd_families"]
        )
        self.assertEqual(self.mutate(extra), [])

        def twice(p):
            p["quality"]["crd_families"].append(dict(p["quality"]["crd_families"][0]))

        self.assertEqual(self.mutate(twice), ["quality.crd_families[12]"])
        out = self.mutate(lambda p: p["quality"].update(crd_families="x"))
        self.assertEqual(out, ["quality.crd_families"])
        self.assertEqual(
            self.mutate(lambda p: p["quality"].update(crd_families=[1])),
            ["quality.crd_families[0]"] + ["quality.crd_families"] * 12,
        )

    def test_conditional_gates_and_qa_minutes(self):
        self.assertEqual(
            self.mutate(lambda p: p["quality"]["conditional_gates"].remove("DE")),
            ["quality.conditional_gates"],
        )
        self.assertEqual(
            self.mutate(lambda p: p["quality"]["conditional_gates"].append("X1")), []
        )
        self.assertEqual(
            self.mutate(lambda p: p["quality"]["conditional_gates"].append("DE")),
            ["quality.conditional_gates"],
        )
        self.assertEqual(
            self.mutate(lambda p: p["quality"].update(conditional_gates="DE")),
            ["quality.conditional_gates"],
        )
        for value in (151, 0, -1, True, "150"):
            with self.subTest(value=value):
                out = self.mutate(lambda p: p["quality"].update(max_qa_minutes=value))
                self.assertEqual(out[:1], ["quality.max_qa_minutes"])
        self.assertEqual(
            self.mutate(lambda p: p["quality"].update(max_qa_minutes=60)), []
        )

    def test_components_block(self):
        cases = {
            "phase": ["P5", "p1", 1],
            "decisions": [["../x.md"], ["/abs.md"], "x", [""], [3]],
            "org_ids_file": ["../ids.txt", "/ids.txt", "C:/ids.txt", "", 5],
            "non_component_globs": [
                "x",
                [""],
                ["a[b"],
                ["{a"],
                ["/abs/*"],
                ["a\x00b"],
                [4],
            ],
        }
        for key, values in cases.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    out = self.mutate(lambda p: p["components"].update({key: value}))
                    self.assertEqual(out, [f"components.{key}"])
        self.assertEqual(self.mutate(lambda p: p.update(components=[])), ["components"])
        self.assertEqual(
            self.mutate(lambda p: p["components"].update(other=1)),
            ["components.other"],
        )
        self.assertEqual(self.mutate(lambda p: p.update(components={})), [])

    def test_globs_follow_fnmatch_classes(self):
        for glob in ("a[]]b", "a[!]]b", "a[]x]b", "[]", "a}b", "}"):
            with self.subTest(glob=glob):
                out = self.mutate(
                    lambda p: p["components"].update(non_component_globs=[glob])
                )
                self.assertEqual(out, [])

    def test_drills_need_the_weekly_pitr_restore(self):
        self.assertEqual(
            self.mutate(lambda p: p["drills"].pop("pitr-restore")),
            ["drills.pitr-restore"],
        )
        self.assertEqual(
            self.mutate(
                lambda p: p["drills"]["pitr-restore"].update(
                    records=[p["drills"]["pitr-restore"]["records"][0]]
                )
            ),
            ["drills.pitr-restore.records"],
        )

    def test_drills(self):
        def record(p, **change):
            p["drills"]["pitr-restore"]["records"][1].update(change)

        for change in (
            {"artifact": "a/b"},
            {"artifact": ".."},
            {"artifact": 3},
            {"max_age_days": 0},
            {"max_age_days": True},
            {"max_age_days": 8},
            {"required_from": "P9"},
        ):
            with self.subTest(change=change):
                out = self.mutate(lambda p: record(p, **change))
                self.assertEqual(out, ["drills.pitr-restore.records[1]"])
        self.assertEqual(self.mutate(lambda p: record(p, required_from="P4")), [])
        self.assertEqual(
            self.mutate(
                lambda p: p["drills"]["pitr-restore"]["records"][0].update(
                    max_age_days=400
                )
            ),
            [],
        )
        self.assertEqual(
            self.mutate(
                lambda p: p["drills"]["node-loss"]["records"][0].update(
                    max_age_days=400, required_from="P3"
                )
            ),
            [],
        )
        self.assertEqual(
            self.mutate(
                lambda p: p["drills"]["pitr-restore"]["records"].__setitem__(1, [])
            ),
            ["drills.pitr-restore.records[1]"],
        )
        self.assertEqual(
            self.mutate(lambda p: p["drills"].update(unknown={})), ["drills.unknown"]
        )
        self.assertEqual(self.mutate(lambda p: p.update(drills=[])), ["drills"])
        self.assertEqual(self.mutate(lambda p: p.update(drills={})), [])
        for value in ([], ["C-38"], ["C-00"], ["x"], "C-05", [5]):
            with self.subTest(value=value):
                out = self.mutate(
                    lambda p: p["drills"]["node-loss"].update(components=value)
                )
                self.assertEqual(out, ["drills.node-loss.components"])
        for value in ([], "x"):
            out = self.mutate(lambda p: p["drills"]["node-loss"].update(records=value))
            self.assertEqual(out, ["drills.node-loss.records"])
        self.assertEqual(
            self.mutate(lambda p: p["drills"].update({"node-loss": 5})),
            ["drills.node-loss"],
        )
        self.assertEqual(
            self.mutate(lambda p: p["drills"]["node-loss"].pop("records")),
            ["drills.node-loss.records"],
        )

    def test_cost_block(self):
        for value in (125.01, 126, 0, -1, True, "125"):
            with self.subTest(value=value):
                out = self.mutate(lambda p: p["cost"].update(cap_usd_incl_vat=value))
                self.assertEqual(out, ["cost.cap_usd_incl_vat"])
        self.assertEqual(
            self.mutate(lambda p: p["cost"].update(cap_usd_incl_vat=100)), []
        )
        for value in ("displayed", "list", None):
            out = self.mutate(lambda p: p["cost"].update(scenario=value))
            self.assertEqual(out, ["cost.scenario"])
        for value in (-1, 0, 19, 19.99, 101, "x", True):
            out = self.mutate(lambda p: p["cost"].update(vat_percent=value))
            self.assertEqual(out, ["cost.vat_percent"])
        for field in validate_profile.PRICE_FIELDS:
            out = self.mutate(lambda p: p["cost"]["price_table"].pop(field))
            self.assertEqual(out, [f"cost.price_table.{field}"])
            out = self.mutate(lambda p: p["cost"]["price_table"].update({field: 0}))
            self.assertEqual(out, [f"cost.price_table.{field}"])
        self.assertEqual(
            self.mutate(lambda p: p["cost"].update(price_table=[])),
            ["cost.price_table"],
        )
        self.assertEqual(
            self.mutate(lambda p: p["cost"].pop("scenario")), ["cost.scenario"]
        )
        self.assertEqual(self.mutate(lambda p: p.update(cost=[])), ["cost"])
        for key in ("cap_usd_incl_vat", "price_table"):
            self.assertEqual(self.mutate(lambda p: p["cost"].pop(key)), [f"cost.{key}"])

    def test_runner_block(self):
        for key in ("vcpu", "memory_gb"):
            for value in (0, -2, True, "4"):
                with self.subTest(key=key, value=value):
                    out = self.mutate(lambda p: p["runner"].update({key: value}))
                    self.assertEqual(out, [f"runner.{key}"])
            out = self.mutate(lambda p: p["runner"].pop(key))
            self.assertEqual(out, [f"runner.{key}"])
        self.assertEqual(self.mutate(lambda p: p["runner"].update(vcpu=2.5)), [])
        for key in ("vcpu", "memory_gb"):
            for value in (float("inf"), float("-inf"), float("nan")):
                with self.subTest(key=key, value=value):
                    out = self.mutate(lambda p: p["runner"].update({key: value}))
                    self.assertEqual(out, [f"runner.{key}"])
        self.assertEqual(self.mutate(lambda p: p.update(runner=3)), ["runner"])

    def test_new_make_keys(self):
        for key in validate_profile.EXTRA_MAKE_KEYS:
            for value in ("make drill", "a;b", "a&&b", "a|b", "$x", "scripts/x", 3):
                with self.subTest(key=key, value=value):
                    out = self.mutate(lambda p: p["make"].update({key: value}))
                    self.assertEqual(out, [f"make.{key}"])
            self.assertEqual(self.mutate(lambda p: p["make"].update({key: None})), [])
        self.assertEqual(
            self.mutate(lambda p: [p["make"].pop(k) for k in ("host_static",)]), []
        )
        self.assertEqual(
            self.mutate(lambda p: p["make"].update(other="x")), ["make.other"]
        )
        self.assertEqual(epic8()["schema_version"], 2)

    def test_doc_names_every_new_key(self):
        text = (PLUGIN / "docs" / "profile-schema-v2.md").read_text(encoding="utf-8")
        for key in validate_profile.EXTRA_MAKE_KEYS:
            self.assertIn(f"`{key}`", text)
        for name in (
            "quality.crd_families",
            "quality.conditional_gates",
            "quality.max_qa_minutes",
            "components.phase",
            "components.decisions",
            "components.org_ids_file",
            "components.non_component_globs",
            "drills.<name>",
            "cost.cap_usd_incl_vat",
            "cost.price_table",
            "runner.vcpu",
            "runner.memory_gb",
        ):
            self.assertIn(f"`{name}`", text)
        for name in (*validate_profile.DRILL_NAMES, *validate_profile.PRICE_FIELDS):
            self.assertIn(f"`{name}`", text)


class ProfileSchemaDocTests(unittest.TestCase):
    def test_v2_schema_is_a_new_file_and_names_every_make_key(self):
        text = (PLUGIN / "docs" / "profile-schema-v2.md").read_text(encoding="utf-8")
        for key in validate_profile.MAKE_KEYS:
            self.assertIn(f"`{key}`", text)
        for key in validate_profile.REQUIRED_KEYS | validate_profile.OPTIONAL_KEYS:
            self.assertIn(f"`{key}`", text)

    def test_copy_isolation_of_fixture_loader(self):
        first = valid()
        second = copy.deepcopy(first)
        first["project"]["name"] = "changed"
        self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()
