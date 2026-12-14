"""Runtime boundary checks of the devops.py machinery and its allowlist route."""

import contextlib
import copy
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ENTRYPOINT = Path(__file__).resolve().parents[1] / "scripts" / "devops.py"
PROFILE = ".claude/profile.json"
SPEC = importlib.util.spec_from_file_location("devops_runtime", ENTRYPOINT)
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.put("README.md", "fixture\n")
        subprocess.run(["git", "-C", str(self.root), "add", "README.md"], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(self.root),
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "commit",
                "-qm",
                "fixture",
            ],
            check=True,
        )
        self.profile = {
            "schema_version": 1,
            "project": {"name": "Fixture", "repo": "example/fixture"},
            "targets": [
                {
                    "id": "infra",
                    "stack_type": "pulumi",
                    "root": ".",
                    "environments": {
                        "test": {
                            "stack": "org/project/test",
                            "account_id": "123456789012",
                            "region": "eu-west-1",
                            "backend": "s3://example-state",
                        }
                    },
                    "commands": {
                        "validate": {
                            "argv": ["make", "test-pulumi"],
                            "requires_credentials": False,
                        },
                        "test": {
                            "argv": ["uv", "run", "pytest", "-q", "tests"],
                            "requires_credentials": False,
                        },
                        "check": None,
                        "security": None,
                        "preview": None,
                    },
                }
            ],
        }
        self.save_profile()

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path

    def save_profile(self):
        self.put(PROFILE, json.dumps(self.profile))

    def plan(self, stage="validate", environment=None, now=1000):
        return runtime.build_plan(
            self.root, PROFILE, "infra", stage, environment, now=now
        )

    def test_discovery_is_text_only_and_multi_engine(self):
        self.put("Makefile", "$(shell touch SHOULD_NOT_EXIST)\ntest: ; echo fixture\n")
        self.put("pulumi/Pulumi.yaml", "name: fixture\n")
        self.put("pulumi/Pulumi.test.yaml", "secure: never-read\n")
        self.put("terraform/Gemfile", "source 'example'\n")
        self.put("terraform/app/stacks/website/main.tf", "resource {}\n")
        self.put("terraform/app/stacks/website/tfvars/test.tfvars", "fixture\n")
        self.put("raw/main.tf", "resource {}\n")
        with mock.patch.object(
            runtime.subprocess,
            "run",
            side_effect=AssertionError("No commands during discovery"),
        ):
            result = runtime.discover(self.root)
        self.assertEqual(
            {row["stack_type"] for row in result["candidates"]}, runtime.ENGINES
        )
        self.assertFalse((self.root / "SHOULD_NOT_EXIST").exists())
        self.assertIn("test", result["candidates"][0]["make_targets"])
        self.assertFalse(result["executed"])

    def test_cli_discovery_includes_pulumi_yaml_and_yml_stack_configs(self):
        self.put("pulumi/Pulumi.yml", "name: fixture\n")
        self.put("pulumi/Pulumi.test.yml", "secure: SECRET_SENTINEL_YML\n")
        self.put("pulumi/Pulumi.test.yaml", "secure: SECRET_SENTINEL_YAML\n")
        external = tempfile.TemporaryDirectory()
        self.addCleanup(external.cleanup)
        symlink_target = Path(external.name) / "Pulumi.link.yaml"
        symlink_target.write_text("secure: SECRET_SENTINEL_SYMLINK\n")
        (self.root / "pulumi" / "Pulumi.link.yaml").symlink_to(symlink_target)

        completed = subprocess.run(
            [
                sys.executable,
                str(ENTRYPOINT),
                "discover",
                "--repo",
                str(self.root),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        result = json.loads(completed.stdout)
        [candidate] = result["candidates"]

        self.assertEqual(candidate["root"], "pulumi")
        self.assertEqual(
            candidate["configuration_filenames"],
            ["pulumi/Pulumi.test.yaml", "pulumi/Pulumi.test.yml"],
        )
        self.assertEqual(
            candidate["configuration_filenames"],
            sorted(candidate["configuration_filenames"]),
        )
        self.assertNotIn(
            "pulumi/Pulumi.link.yaml", candidate["configuration_filenames"]
        )
        self.assertNotIn("SECRET_SENTINEL", completed.stdout)
        self.assertNotIn("SECRET_SENTINEL", completed.stderr)

    def test_discovery_skips_symlinked_external_tree(self):
        (self.root / "elsewhere").symlink_to("/tmp", target_is_directory=True)
        self.assertEqual(runtime.discover(self.root)["candidates"], [])

    def test_valid_profile_and_exact_stack_selector(self):
        self.assertEqual(
            runtime.validate_profile(self.root, PROFILE)["schema_version"], 1
        )
        self.profile["targets"][0]["commands"]["validate"]["argv"] = [
            "make",
            "pulumi-validate",
            "stack=org/project/test",
        ]
        self.save_profile()
        result = self.plan("validate", "test")
        self.assertEqual(result["argv"][2], "stack=org/project/test")
        self.assertEqual(result["environment"], "test")
        self.assertEqual(result["kind"], "command-intention")
        self.assertFalse(result["executed"])
        self.assertFalse(result["requires_credentials"])

    def test_invalid_types_keys_and_selectors(self):
        mutations = [
            lambda p: p.update(schema_version=True),
            lambda p: p.update(extra="no"),
            lambda p: p["project"].update(repo=""),
            lambda p: p["targets"].append(copy.deepcopy(p["targets"][0])),
            lambda p: p["targets"][0].update(root="../escape"),
            lambda p: p["targets"][0].update(root="/tmp"),
            lambda p: p["targets"][0].update(environments=[]),
            lambda p: p["targets"][0]["commands"]["validate"].update(
                requires_credentials=0
            ),
            lambda p: p["targets"][0]["commands"]["validate"].update(
                requires_credentials=True
            ),
            lambda p: p["targets"][0]["environments"]["test"].update(
                account_id="wrong"
            ),
            lambda p: p["targets"][0]["environments"]["test"].update(
                backend="https://token@example.com"
            ),
            lambda p: p["targets"][0]["environments"]["test"].update(stack="../prod"),
        ]
        baseline = copy.deepcopy(self.profile)
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                self.profile = copy.deepcopy(baseline)
                mutation(self.profile)
                self.save_profile()
                with self.assertRaises(runtime.Invalid):
                    runtime.validate_profile(self.root, PROFILE)

    def test_json_duplicate_nonfinite_and_malformed_are_rejected(self):
        for contents in (
            '{"schema_version":1,"schema_version":1}',
            '{"x":NaN}',
            "not json",
        ):
            self.put(PROFILE, contents)
            with self.assertRaises(runtime.Invalid):
                runtime.validate_profile(self.root, PROFILE)

    def test_deep_profile_and_plan_json_return_bounded_cli_error(self):
        nested = "[" * 2000 + "0" + "]" * 2000
        for command, name in (
            ("validate-profile", PROFILE),
            ("verify-plan", ".artifacts/devops-sdlc/deep.json"),
        ):
            self.put(name, nested)
            argv = [sys.executable, str(ENTRYPOINT), command, "--repo", str(self.root)]
            if command == "verify-plan":
                argv += ["--plan", name]
            else:
                argv += ["--profile", PROFILE]
            result = subprocess.run(argv, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            row = json.loads(result.stderr)
            self.assertEqual(row["status"], "BLOCKED")
            self.assertFalse(row["executed"])
            self.assertNotIn("Traceback", result.stderr)

    def test_unreadable_discovery_directory_fails_instead_of_partial_inventory(self):
        real_scandir = os.scandir
        self.put("hidden/main.tf", "fixture")

        def unreadable(path):
            if Path(path).name == "hidden":
                raise PermissionError("private directory content")
            return real_scandir(path)

        with mock.patch.object(runtime.os, "scandir", side_effect=unreadable):
            with self.assertRaisesRegex(
                runtime.Invalid, "could not read a directory"
            ) as failure:
                runtime.discover(self.root)
        self.assertNotIn("private directory content", str(failure.exception))

    def test_terraspace_stack_grammar_and_multi_stack_fail_profile_validation(self):
        self.profile["targets"][0]["stack_type"] = "terraspace"
        for selector in ("group/stack", "s" * 81):
            self.profile["targets"][0]["environments"]["test"]["stack"] = selector
            self.save_profile()
            with self.assertRaises(runtime.Invalid):
                runtime.validate_profile(self.root, PROFILE)
        self.profile["targets"][0]["environments"]["test"]["stack"] = "valid-stack"
        self.profile["targets"][0]["commands"]["validate"]["argv"] = [
            "make",
            "terraspace-validate",
            "stacks=one",
        ]
        self.save_profile()
        with self.assertRaisesRegex(runtime.Invalid, "Unsupported Make argument"):
            runtime.validate_profile(self.root, PROFILE)
        self.profile["targets"][0]["commands"]["validate"]["argv"] = [
            "make",
            "terraspace-validate",
        ]
        self.save_profile()
        self.assertEqual(
            runtime.validate_profile(self.root, PROFILE)["targets"][0]["environments"][
                "test"
            ]["stack"],
            "valid-stack",
        )

    def test_rejects_bad_argv(self):
        vectors = [
            ["sh", "-c", "echo bad"],
            ["make", "pulumi-up"],
            ["make", "test-pulumi", "SHELL=bash"],
            ["make", "test-pulumi", "-f", "evil.mk"],
            ["make", "test-pulumi", "x=$(touch bad)"],
            ["make", "test-pulumi", "stack={stack}"],
            ["make", "test-pulumi;touch"],
            ["python3", "scripts/arbitrary.py"],
            ["uv", "run", "pytest", "-p", "evil"],
            ["terraform", "apply"],
            ["terraform", "validate"],
            ["terraspace", "validate", "dev"],
            ["pulumi", "preview", "--show-secrets"],
            ["make", "test-pulumi", "stack=../../prod"],
        ]
        for vector in vectors:
            with self.subTest(vector=vector):
                self.profile["targets"][0]["commands"]["validate"]["argv"] = vector
                self.save_profile()
                with self.assertRaises(runtime.Invalid):
                    runtime.validate_profile(self.root, PROFILE)

    def test_missing_environment_unknown_target_and_null_command(self):
        with self.assertRaises(runtime.Invalid):
            self.plan("validate", "prod")
        with self.assertRaises(runtime.Invalid):
            runtime.build_plan(self.root, PROFILE, "missing", "validate", None)
        result = self.plan("check")
        self.assertEqual(result["status"], "SKIPPED")
        self.assertIsNone(result["argv"])
        self.assertEqual(
            runtime.execute_plan(self.root, result, trust_repo=False)["status"],
            "SKIPPED",
        )
        preview = self.plan("preview")
        self.assertEqual((preview["status"], preview["argv"]), ("SKIPPED", None))

    def test_symlink_target_profile_and_source_rejected(self):
        (self.root / "link").symlink_to(self.root, target_is_directory=True)
        self.profile["targets"][0]["root"] = "link"
        self.save_profile()
        with self.assertRaises(runtime.Invalid):
            runtime.validate_profile(self.root, PROFILE)
        self.profile["targets"][0]["root"] = "."
        self.save_profile()
        (self.root / "source-link").symlink_to(self.root / "README.md")
        with self.assertRaises(runtime.Invalid):
            self.plan()

    def test_evidence_write_verify_and_no_overwrite(self):
        plan = self.plan()
        filename = runtime.ARTIFACT_ROOT + "/intent.json"
        runtime.write_plan(self.root, filename, plan)
        self.assertEqual(
            runtime.verify_plan(self.root, filename, now=1001)["status"], "VERIFIED"
        )
        with self.assertRaises(runtime.Invalid):
            runtime.write_plan(self.root, filename, plan)
        with self.assertRaises(runtime.Invalid):
            runtime.write_plan(self.root, "outside.json", plan)

    def test_intention_schema_upgrade_requires_regeneration(self):
        plan = self.plan()
        self.assertEqual(plan["schema_version"], 2)
        self.assertEqual(self.profile["schema_version"], 1)
        filename = runtime.ARTIFACT_ROOT + "/legacy.json"
        for version in (1, True, None, 3, "2"):
            for operation_present in (False, True):
                legacy = copy.deepcopy(plan)
                legacy["schema_version"] = version
                if not operation_present:
                    legacy.pop("operation_sha256")
                self.put(filename, json.dumps(legacy))
                with (
                    self.subTest(version=version, operation=operation_present),
                    mock.patch.object(runtime, "build_plan") as rebuild,
                ):
                    with self.assertRaisesRegex(
                        runtime.Invalid, "schema 2.*regenerate"
                    ):
                        runtime.verify_plan(self.root, filename, now=1001)
                    rebuild.assert_not_called()
        missing_operation = copy.deepcopy(plan)
        missing_operation.pop("operation_sha256")
        self.put(filename, json.dumps(missing_operation))
        with self.assertRaises(runtime.Invalid):
            runtime.verify_plan(self.root, filename, now=1001)
        self.put(filename, json.dumps(plan))
        self.assertEqual(
            runtime.verify_plan(self.root, filename, now=1001)["status"], "VERIFIED"
        )

    def test_evidence_detects_source_profile_sha_and_argv_changes(self):
        plan = self.plan()
        filename = runtime.ARTIFACT_ROOT + "/intent.json"
        runtime.write_plan(self.root, filename, plan)
        self.put("README.md", "changed")
        with self.assertRaises(runtime.Invalid):
            runtime.verify_plan(self.root, filename, now=1001)
        self.put("README.md", "fixture\n")
        for key, value in (
            ("argv", ["make", "test-unit"]),
            ("executed", 0),
            ("schema_version", True),
            ("requires_credentials", 0),
        ):
            altered = copy.deepcopy(plan)
            altered[key] = value
            self.put(filename, json.dumps(altered))
            with self.subTest(key=key), self.assertRaises(runtime.Invalid):
                runtime.verify_plan(self.root, filename, now=1001)
        self.put(filename, json.dumps(plan))
        self.profile["project"]["name"] = "Changed"
        self.save_profile()
        with self.assertRaises(runtime.Invalid):
            runtime.verify_plan(self.root, filename, now=1001)

    def test_evidence_rejects_future_stale_and_bool_age(self):
        filename = runtime.ARTIFACT_ROOT + "/intent.json"
        runtime.write_plan(self.root, filename, self.plan())
        for now, age in (
            (999, 3600),
            (5000, 3600),
            (1001, True),
            (1001, 0),
            (1001, 86401),
        ):
            with self.subTest(now=now, age=age), self.assertRaises(runtime.Invalid):
                runtime.verify_plan(self.root, filename, age, now=now)

    def test_snapshot_never_reads_sensitive_files(self):
        secret = self.put("pulumi/Pulumi.test.yaml", "secure: secret-value")
        env = self.put(".env", "TOKEN=secret-value")
        original = Path.read_bytes

        def reject_sensitive(path):
            if path in (secret, env):
                raise AssertionError("Sensitive file read")
            return original(path)

        with mock.patch.object(Path, "read_bytes", reject_sensitive):
            result = self.plan()
        self.assertIn(
            "pulumi/Pulumi.test.yaml", result["source"]["excluded_sensitive_paths"]
        )
        self.assertNotIn("secret-value", json.dumps(result))

    def test_sensitive_metadata_changes_invalidate_without_content_reads(self):
        secret = self.put("pulumi/Pulumi.test.yaml", "secure: original")
        filename = runtime.ARTIFACT_ROOT + "/intent.json"
        runtime.write_plan(self.root, filename, self.plan())
        secret.write_text("secure: changed value")
        original = Path.read_bytes

        def reject_sensitive(path):
            if path == secret:
                raise AssertionError("Sensitive content read")
            return original(path)

        with mock.patch.object(Path, "read_bytes", reject_sensitive):
            with self.assertRaises(runtime.Invalid):
                runtime.verify_plan(self.root, filename, now=1001)

    def test_stack_and_make_environment_mismatch_rejected(self):
        argv = self.profile["targets"][0]["commands"]["validate"]
        for item in ("stack=prod", "PULUMI_STACK=prod", "env=prod"):
            argv["argv"] = ["make", "pulumi-validate", item]
            self.save_profile()
            with self.subTest(item=item), self.assertRaises(runtime.Invalid):
                self.plan("validate", "test")

    def test_ruff_write_flags_and_pytest_symlink_rejected(self):
        for argv in (
            ["uv", "run", "ruff", "check", "--output-file", "README.md"],
            ["uv", "run", "ruff", "check", "--fix"],
            ["uv", "run", "ruff", "format", "."],
        ):
            with self.assertRaises(runtime.Invalid):
                runtime.allowed_argv(argv, "check", "pulumi")
        (self.root / "tests").symlink_to("/tmp", target_is_directory=True)
        with self.assertRaises(runtime.Invalid):
            self.plan("test")

    def test_execution_requires_review(self):
        with self.assertRaises(runtime.Invalid):
            runtime.execute_plan(self.root, self.plan(), trust_repo=False)

    def fixture_tool(self, body):
        # Tool fixture lives outside the repository to leave source identity stable.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "make"
        path.write_text("#!" + sys.executable + "\n" + body)
        path.chmod(0o755)
        return directory.name + os.pathsep + os.environ.get("PATH", "")

    def test_subprocess_execution_suppresses_output_and_classifies_exit(self):
        for code in (0, 3):
            path = self.fixture_tool(
                "import sys\nprint('SECRET_SENTINEL')\n"
                f"print('SECRET_SENTINEL', file=sys.stderr)\nsys.exit({code})\n"
            )
            with mock.patch.dict(os.environ, {"PATH": path}):
                result = runtime.execute_plan(self.root, self.plan(), trust_repo=True)
            self.assertEqual(result["status"], "COMPLETED" if code == 0 else "FAILED")
            self.assertEqual(result["semantic_result"], "UNVERIFIED")
            self.assertNotIn("SECRET_SENTINEL", json.dumps(result))

    @unittest.skipUnless(
        os.name == "posix", "Process-group guarantee is POSIX-specific"
    )
    def test_timeout_kills_child_process_group(self):
        marker = Path(tempfile.gettempdir()) / ("devops-child-" + str(os.getpid()))
        self.addCleanup(lambda: marker.unlink(missing_ok=True))
        child = (
            "import time,pathlib; time.sleep(2); pathlib.Path("
            + repr(str(marker))
            + ").write_text('alive')"
        )
        body = (
            "import subprocess,sys,time\nsubprocess.Popen([sys.executable,'-c',"
            + repr(child)
            + "])\ntime.sleep(20)\n"
        )
        path = self.fixture_tool(body)
        with mock.patch.dict(os.environ, {"PATH": path}):
            result = runtime.execute_plan(
                self.root,
                self.plan(),
                trust_repo=True,
                timeout=1,
            )
        self.assertEqual(result["status"], "TIMEOUT")
        time.sleep(1.2)
        self.assertFalse(marker.exists())

    def test_cli_skip_and_errors_are_nonzero_and_json(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = runtime.main(
                [
                    "plan",
                    "--repo",
                    str(self.root),
                    "--profile",
                    PROFILE,
                    "--target",
                    "infra",
                    "--stage",
                    "check",
                ]
            )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.getvalue())["intention"]["status"], "SKIPPED")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = runtime.main(
                [
                    "plan",
                    "--repo",
                    str(self.root),
                    "--profile",
                    PROFILE,
                    "--target",
                    "unknown",
                    "--stage",
                    "validate",
                ]
            )
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err.getvalue())["status"], "BLOCKED")

    def test_tracked_build_source_invalidates_intention(self):
        self.put("build/rules.mk", "test: ; echo first")
        subprocess.run(
            ["git", "-C", str(self.root), "add", "build/rules.mk"], check=True
        )
        before = self.plan()
        self.put("build/rules.mk", "test: ; echo changed")
        self.assertNotEqual(before["source"], self.plan()["source"])

    def test_make_engine_mismatch_and_every_preview_target_rejected(self):
        for argv, stage, engine in (
            (["make", "terraspace-validate"], "validate", "pulumi"),
            (["make", "pulumi-validate"], "validate", "terraspace"),
            (["make", "pulumi-preview"], "preview", "pulumi"),
            (["make", "terraspace-plan"], "preview", "terraspace"),
            (["make", "terraspace-all-plan"], "preview", "terraspace"),
            (["make", "pulumi-preview"], "validate", "pulumi"),
        ):
            with self.subTest(argv=argv), self.assertRaises(runtime.Invalid):
                runtime.allowed_argv(argv, stage, engine)

    def test_absolute_engine_plan_output_rejected(self):
        with self.assertRaises(runtime.Invalid):
            runtime.bind_output_path(
                self.root,
                {"root": "."},
                ["make", "terraspace-plan-file", "out=/tmp/escape.plan"],
            )

    def test_symlinked_terraspace_stack_directory_is_rejected(self):
        self.put("Gemfile", "fixture")
        (self.root / "app").mkdir()
        (self.root / "app" / "stacks").symlink_to("/tmp", target_is_directory=True)
        with self.assertRaises(runtime.Invalid):
            runtime.discover(self.root)

    @unittest.skipUnless(os.name == "posix", "Descriptor traversal is POSIX-specific")
    def test_artifact_parent_symlink_swap_cannot_escape(self):
        destination = tempfile.TemporaryDirectory()
        self.addCleanup(destination.cleanup)
        artifact_parent = self.root / runtime.ARTIFACT_ROOT
        artifact_parent.mkdir(parents=True)
        original = runtime.secure_directory

        def swapped(path, **kwargs):
            descriptor = original(path, **kwargs)
            artifact_parent.rename(artifact_parent.with_name("moved"))
            artifact_parent.symlink_to(destination.name, target_is_directory=True)
            return descriptor

        with mock.patch.object(runtime, "secure_directory", swapped):
            runtime.write_plan(
                self.root, runtime.ARTIFACT_ROOT + "/intent.json", {"fixture": True}
            )
        self.assertFalse((Path(destination.name) / "intent.json").exists())
        self.assertTrue((artifact_parent.with_name("moved") / "intent.json").exists())


class RuntimeEdgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.put("README.md", "fixture\n")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(self.root),
                "-c",
                "user.name=x",
                "-c",
                "user.email=x@y.z",
                "commit",
                "-qm",
                "x",
            ],
            check=True,
        )
        self.profile = self.make_profile()
        self.save_profile()

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path

    def make_profile(self):
        commands = {stage: None for stage in runtime.STAGES}
        commands["validate"] = {
            "argv": ["make", "test-pulumi"],
            "requires_credentials": False,
        }
        return {
            "schema_version": 1,
            "project": {"name": "x", "repo": "o/r"},
            "targets": [
                {
                    "id": "target",
                    "stack_type": "pulumi",
                    "root": ".",
                    "environments": {
                        "dev": {
                            "stack": "org/project/dev",
                            "account_id": "123456789012",
                            "region": "eu-west-1",
                            "backend": "s3://safe-state",
                        }
                    },
                    "commands": commands,
                }
            ],
        }

    def save_profile(self):
        self.put(PROFILE, json.dumps(self.profile))

    def plan(self, stage="validate", environment=None):
        return runtime.build_plan(
            self.root, PROFILE, "target", stage, environment, now=1000
        )

    def test_strict_json_and_path_tables(self):
        for contents in ('{"x":NaN}', '{"x":1,"x":2}', "[1]", "null", "not-json", ""):
            path = self.put("bad.json", contents)
            with self.subTest(contents=contents), self.assertRaises(runtime.Invalid):
                runtime.load_json(path)
        for value in ("../x", "/tmp", "a//b", "a/./b", "a\\b"):
            with self.subTest(path=value), self.assertRaises(runtime.Invalid):
                runtime.contained(self.root, value, must_exist=False)

    def test_discovery_bounds_mixed_and_secret_metadata(self):
        self.put("terraform/main.tf", "resource {}")
        self.put("pulumi/Pulumi.yaml", "name: x")
        self.put("terraspace/Gemfile", "source 'x'")
        (self.root / "terraspace/app/stacks").mkdir(parents=True)
        result = runtime.discover(self.root)
        self.assertEqual(
            {item["stack_type"] for item in result["candidates"]}, runtime.ENGINES
        )
        self.put("pulumi/Pulumi.dev.yaml", "secret-value")
        source = self.plan()["source"]
        self.assertIn("pulumi/Pulumi.dev.yaml", source["excluded_sensitive_paths"])
        self.assertNotIn("secret-value", json.dumps(source))
        with (
            mock.patch.object(runtime, "MAX_FILES", 0),
            self.assertRaises(runtime.Invalid),
        ):
            list(runtime.bounded_files(self.root))

    def test_argv_engine_selector_and_output_confinement(self):
        cases = [
            (["terraform", "validate"], "validate", "pulumi"),
            (["make", "pulumi-preview", "out=../../x"], "preview", "pulumi"),
        ]
        for argv, stage, engine in cases:
            with self.subTest(argv=argv), self.assertRaises(runtime.Invalid):
                runtime.allowed_argv(argv, stage, engine)
        target = self.profile["targets"][0]
        with self.assertRaises(runtime.Invalid):
            runtime.bind_selectors(
                ["make", "pulumi-validate", "stack=prod"],
                target,
                "dev",
                target["environments"]["dev"],
            )
        runtime.bind_selectors(
            ["pulumi", "up", "prod"], target, "dev", target["environments"]["dev"]
        )

    def test_source_evidence_and_execution_guards(self):
        plan = self.plan()
        name = runtime.ARTIFACT_ROOT + "/plan.json"
        runtime.write_plan(self.root, name, plan)
        self.put("README.md", "changed")
        with self.assertRaises(runtime.Invalid):
            runtime.verify_plan(self.root, name, now=1001)
        with self.assertRaises(runtime.Invalid):
            runtime.execute_plan(self.root, plan, trust_repo=False)
        with self.assertRaises(runtime.Invalid):
            runtime.execute_plan(self.root, plan, trust_repo=True)

    def test_git_subprocess_timeout_and_secret_output_suppression(self):
        with mock.patch.object(
            runtime.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 1)
        ):
            with self.assertRaises(runtime.Invalid):
                runtime.git_output(self.root, ["rev-parse", "HEAD"])
        plan = self.plan()
        process = mock.Mock()
        process.wait.return_value = 7
        process.pid = 1
        with mock.patch.object(runtime.subprocess, "Popen", return_value=process):
            result = runtime.run_process(plan, self.root, {}, 1)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["semantic_result"], "UNVERIFIED")
        self.assertEqual(result["output"], "suppressed")

    def test_environment_carries_no_credential_and_stale_plans_are_refused(self):
        plan = self.plan("validate", "dev")
        names = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")
        ambient = {
            **dict.fromkeys(names, "ambient"),
            "PULUMI_ACCESS_TOKEN": "ambient",
            "AWS_PROFILE": "ambient",
        }
        with mock.patch.dict(os.environ, ambient):
            env = runtime.execution_environment(plan)
        self.assertEqual(env["PULUMI_STACK"], "org/project/dev")
        for name in (*names, "PULUMI_ACCESS_TOKEN", "AWS_PROFILE"):
            self.assertNotIn(name, env)
        self.assertEqual(env["AWS_SHARED_CREDENTIALS_FILE"], os.devnull)
        self.assertEqual(env["AWS_EC2_METADATA_DISABLED"], "true")
        changed = copy.deepcopy(plan)
        changed["source"]["git_sha"] = "0" * 40
        with self.assertRaises(runtime.Invalid):
            runtime.execute_plan(self.root, changed, trust_repo=True)

    def test_engine_and_uv_allowlist_table(self):
        allowed = [
            (["uv", "run", "pytest", "-q", "tests"], "test", "pulumi"),
            (["uv", "run", "ruff", "format", "--check", "scripts"], "check", "pulumi"),
            (["make", "pulumi-validate"], "validate", "pulumi"),
            (["make", "test-pulumi"], "validate", "pulumi"),
        ]
        for argv, stage, engine in allowed:
            with self.subTest(argv=argv):
                runtime.allowed_argv(argv, stage, engine)
        for argv in (
            ["uv", "run", "ruff", "format", "scripts"],
            ["uv", "run", "pytest", "-p", "x"],
        ):
            with self.subTest(argv=argv), self.assertRaises(runtime.Invalid):
                runtime.allowed_argv(
                    argv, "check" if "ruff" in argv else "test", "pulumi"
                )

    def test_every_pulumi_verb_is_refused_for_every_stage(self):
        verbs = (
            "up",
            "destroy",
            "import",
            "refresh",
            "preview",
            "login",
            "logout",
            "state",
            "stack",
            "config",
            "cancel",
            "new",
            "version",
            "whoami",
        )
        for verb in verbs:
            for stage in sorted(runtime.STAGES):
                argv = ["pulumi", verb, "--stack", "org/project/dev"]
                with self.subTest(verb=verb, stage=stage):
                    with self.assertRaises(runtime.Invalid):
                        runtime.allowed_argv(argv, stage, "pulumi")
                    command = {"argv": argv, "requires_credentials": False}
                    with self.assertRaises(runtime.Invalid):
                        runtime.validate_command(command, stage, "pulumi")
        for engine in ("terraform", "terraspace"):
            for argv in (
                [engine, "validate"],
                [engine, "plan", "dev"],
                [engine, "apply"],
            ):
                with self.subTest(argv=argv), self.assertRaises(runtime.Invalid):
                    runtime.allowed_argv(argv, "validate", engine)

    def test_credentialed_or_preview_commands_cannot_be_configured(self):
        make_validate = {"argv": ["make", "pulumi-validate"]}
        with self.assertRaisesRegex(runtime.Invalid, "credentials"):
            runtime.validate_command(
                {**make_validate, "requires_credentials": True}, "validate", "pulumi"
            )
        with self.assertRaisesRegex(runtime.Invalid, "preview"):
            runtime.validate_command(
                {**make_validate, "requires_credentials": False}, "preview", "pulumi"
            )
        runtime.validate_command(None, "preview", "pulumi")

    def test_environment_and_source_helpers(self):
        values = {
            "stack": "org/project/dev",
            "account_id": "123456789012",
            "region": "eu-west-1",
            "backend": "file:///tmp/state",
        }
        self.assertEqual(runtime.environment_config(values), values)
        for invalid in ("secret.pem", ".env", "terraform.tfstate", "plain.txt"):
            with self.subTest(name=invalid):
                self.assertEqual(runtime.secret_path(invalid), invalid != "plain.txt")
        self.assertEqual(runtime.source_metadata(self.root / "missing"), None)
        with self.assertRaises(runtime.Invalid):
            runtime.source_filename(b"\xff")

    def test_process_start_error_timeout_and_termination_paths(self):
        plan = self.plan()
        with mock.patch.object(
            runtime.subprocess, "Popen", side_effect=OSError("missing")
        ):
            with self.assertRaises(runtime.Invalid):
                runtime.run_process(plan, self.root, {}, 1)
        process = mock.Mock(pid=999)
        process.wait.side_effect = [subprocess.TimeoutExpired("make", 1), 9]
        with (
            mock.patch.object(runtime.subprocess, "Popen", return_value=process),
            mock.patch.object(runtime, "terminate_process_tree") as terminated,
        ):
            result = runtime.run_process(plan, self.root, {}, 1)
        self.assertEqual(result["status"], "TIMEOUT")
        terminated.assert_called_once_with(process)

    def test_scalar_profile_and_engine_prefix_rejections(self):
        invalid_scalars = [
            lambda: runtime.string("bad\n"),
            lambda: runtime.integer(True, 1, 2),
            lambda: runtime.identifier("bad space"),
            lambda: runtime.environment_config(
                {
                    "stack": "dev",
                    "account_id": "123456789012",
                    "region": "bad",
                    "backend": "s3://state",
                }
            ),
        ]
        for check in invalid_scalars:
            with self.subTest(check=check), self.assertRaises(runtime.Invalid):
                check()
        for argv, engine in (
            (["make", "pulumi-validate"], "terraform"),
            (["make", "terraspace-validate"], "pulumi"),
        ):
            with self.subTest(argv=argv), self.assertRaises(runtime.Invalid):
                runtime.allowed_argv(argv, "validate", engine)

    def test_secure_evidence_write_and_platform_failures(self):
        plan = self.plan()
        name = runtime.ARTIFACT_ROOT + "/nested/intent.json"
        runtime.write_plan(self.root, name, plan)
        evidence = self.root / name
        self.assertEqual(evidence.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(runtime.Invalid):
            runtime.write_plan(self.root, name, plan)
        with mock.patch.object(runtime.os, "name", "nt"):
            with self.assertRaises(runtime.Invalid):
                runtime.secure_directory(self.root)
        blocked = runtime.ARTIFACT_ROOT + "/blocked.json"
        with mock.patch.object(
            runtime, "secure_directory", side_effect=OSError("race")
        ):
            with self.assertRaises(OSError):
                runtime.write_plan(self.root, blocked, plan)
        self.assertFalse((self.root / blocked).exists())

    def test_snapshot_cli_and_termination_error_paths(self):
        responses = [
            b"README.md\0.claude/profile.json\0dist/a\0",
            b".cache/x\0new.txt\0",
        ]
        with mock.patch.object(runtime, "git_output", side_effect=responses):
            self.assertEqual(
                runtime.snapshot_paths(self.root, PROFILE),
                [b"README.md", b"dist/a", b"new.txt"],
            )
        with (
            mock.patch.object(runtime, "MAX_FILES", 0),
            self.assertRaises(runtime.Invalid),
        ):
            runtime.snapshot_paths(self.root, PROFILE)
        with (
            mock.patch.object(runtime.os, "name", "posix"),
            mock.patch.object(runtime.os, "killpg", side_effect=ProcessLookupError),
        ):
            runtime.terminate_process_tree(mock.Mock(pid=1))
        process = mock.Mock()
        with mock.patch.object(runtime.os, "name", "nt"):
            runtime.terminate_process_tree(process)
        process.kill.assert_called_once()
        for command in ("discover", "validate-profile"):
            flags = ["--profile", PROFILE] if command == "validate-profile" else []
            with (
                self.subTest(command=command),
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                code = runtime.main([command, "--repo", str(self.root), *flags])
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(output.getvalue()))

    def test_basic_input_missing_path_and_discovery_make_boundaries(self):
        for check in (
            lambda: runtime.exact_keys([], {"x"}),
            lambda: runtime.repository(str(self.root / "missing")),
            lambda: runtime.contained(self.root, "missing"),
            lambda: runtime.lexical_argv("make"),
        ):
            with self.subTest(check=check), self.assertRaises(runtime.Invalid):
                check()
        link = self.root / "repo-link"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(runtime.Invalid):
            runtime.repository(str(link))
        self.put("Makefile", "target: ; true\n")
        with (
            mock.patch.object(runtime, "MAX_FILE_BYTES", 1),
            self.assertRaises(runtime.Invalid),
        ):
            runtime.discover_make(self.root, self.root)

    def test_profile_snapshot_and_command_placeholder_boundaries(self):
        invalid = copy.deepcopy(self.profile)
        invalid["targets"] = []
        self.put(PROFILE, json.dumps(invalid))
        with self.assertRaises(runtime.Invalid):
            runtime.validate_profile(self.root, PROFILE)
        self.save_profile()
        target = self.profile["targets"][0]
        command = {
            "argv": ["make", "pulumi-validate", "stack={stack}"],
            "requires_credentials": False,
        }
        with self.assertRaises(runtime.Invalid):
            runtime.command_argv(self.root, target, command, "validate", None, None)
        placeholder = {
            "argv": ["make", "pulumi-validate"],
            "requires_credentials": False,
        }
        self.assertEqual(
            runtime.command_argv(
                self.root, target, placeholder, "validate", None, None
            ),
            ["make", "pulumi-validate"],
        )
        responses = [b"a\0b\0", b""]
        with (
            mock.patch.object(runtime, "git_output", side_effect=responses),
            mock.patch.object(runtime, "MAX_FILES", 0),
        ):
            with self.assertRaises(runtime.Invalid):
                runtime.snapshot_paths(self.root, PROFILE)
        with self.assertRaises(runtime.Invalid):
            runtime.build_plan(self.root, PROFILE, "target", "unknown", None)

    def test_verify_cli_output_and_ambient_credentials_are_dropped(self):
        plan = self.plan()
        name = runtime.ARTIFACT_ROOT + "/verify.json"
        runtime.write_plan(self.root, name, plan)
        with (
            mock.patch.object(runtime.time, "time", return_value=1001),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            code = runtime.main(
                ["verify-plan", "--repo", str(self.root), "--plan", name]
            )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "VERIFIED")
        with mock.patch.dict(os.environ, {"AWS_PROFILE": "fixture"}, clear=False):
            env = runtime.execution_environment(self.plan("validate", "dev"))
        self.assertNotIn("AWS_PROFILE", env)
        self.assertNotIn("PULUMI_ACCESS_TOKEN", env)

    def test_source_selector_and_confined_output_fail_closed(self):
        valid_sha = b"a" * 40 + b"\n"
        with mock.patch.object(runtime, "git_output", side_effect=[b"not-a-sha\n"]):
            with self.assertRaises(runtime.Invalid):
                runtime.source_identity(self.root, PROFILE)
        (self.root / "submodule").mkdir()
        with mock.patch.object(
            runtime, "git_output", side_effect=[valid_sha, b"submodule\0", b""]
        ):
            with self.assertRaises(runtime.Invalid):
                runtime.source_identity(self.root, PROFILE)
        with (
            mock.patch.object(
                runtime, "git_output", side_effect=[valid_sha, b"README.md\0", b""]
            ),
            mock.patch.object(runtime, "MAX_SOURCE_BYTES", 0),
            self.assertRaises(runtime.Invalid),
        ):
            runtime.source_identity(self.root, PROFILE)
        target = self.profile["targets"][0]
        env = target["environments"]["dev"]
        for argv in (
            ["make", "test-pulumi", "stack=other"],
            ["make", "test-pulumi", "stacks=all"],
        ):
            with self.subTest(argv=argv), self.assertRaises(runtime.Invalid):
                runtime.bind_selectors(argv, target, "dev", env)
        with self.assertRaises(runtime.Invalid):
            runtime.bind_output_path(
                self.root,
                target,
                ["make", "test", "out=.artifacts/devops-sdlc/engine-plans"],
            )
        command = {
            "argv": ["uv", "run", "pytest", "missing"],
            "requires_credentials": False,
        }
        with self.assertRaises(runtime.Invalid):
            runtime.command_argv(self.root, target, command, "test", None, None)

    def test_safe_write_profile_and_execution_edge_paths(self):
        with (
            mock.patch.object(runtime.os, "open", side_effect=[10, OSError("race")]),
            mock.patch.object(runtime.os, "close") as close,
            self.assertRaises(OSError),
        ):
            runtime.secure_directory(Path("/race"))
        close.assert_called_with(10)
        for project in (
            {"name": "x", "repo": "bad repo"},
            {"name": "x" * 161, "repo": "o/r"},
        ):
            invalid = copy.deepcopy(self.profile)
            invalid["project"] = project
            self.put(PROFILE, json.dumps(invalid))
            with self.subTest(project=project), self.assertRaises(runtime.Invalid):
                runtime.validate_profile(self.root, PROFILE)
        self.save_profile()
        skipped = self.plan("test")
        self.assertEqual(
            runtime.execute_plan(self.root, skipped, trust_repo=False)["status"],
            "SKIPPED",
        )

    def test_cli_plan_output_and_execute(self):
        output_name = runtime.ARTIFACT_ROOT + "/cli.json"
        with (
            mock.patch.object(runtime.time, "time", return_value=1000),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            code = runtime.main(
                [
                    "plan",
                    "--repo",
                    str(self.root),
                    "--profile",
                    PROFILE,
                    "--target",
                    "target",
                    "--stage",
                    "validate",
                    "--output",
                    output_name,
                ]
            )
        self.assertEqual(code, 0)
        self.assertTrue((self.root / output_name).is_file())
        self.assertEqual(
            json.loads(output.getvalue())["intention"]["status"], "PLANNED"
        )
        with (
            mock.patch.object(
                runtime, "execute_plan", return_value={"status": "COMPLETED"}
            ),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            code = runtime.main(
                [
                    "plan",
                    "--repo",
                    str(self.root),
                    "--profile",
                    PROFILE,
                    "--target",
                    "target",
                    "--stage",
                    "validate",
                    "--execute",
                    "--trust-repo",
                ]
            )
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(output.getvalue())["execution"]["status"], "COMPLETED"
        )

    def test_extracted_input_predicates_reject_unsafe_boundaries(self):
        with mock.patch.object(Path, "resolve", return_value=Path("/outside")):
            with self.assertRaises(runtime.Invalid):
                runtime.contained(self.root, "safe", must_exist=False)
        oversized = self.put("large.json", "{}")
        with (
            mock.patch.object(runtime, "MAX_FILE_BYTES", 1),
            self.assertRaises(runtime.Invalid),
        ):
            runtime.load_json(oversized)
        link = self.root / "walk-link"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(runtime.Invalid):
            list(runtime.bounded_files(link))
        file_link = self.root / "file-link"
        file_link.symlink_to(self.root / "README.md")
        self.assertFalse(runtime.regular_discovery_file(file_link))
        self.assertNotIn(file_link, list(runtime.bounded_files(self.root)))
        values = self.profile["targets"][0]["environments"]["dev"].copy()
        values["backend"] = "s3://state/../escape"
        with self.assertRaises(runtime.Invalid):
            runtime.environment_config(values)
        runtime.validate_argument_path("s3://state/path", expanded=True)
        runtime.validate_argument_path("https://state/../path", expanded=True)
        with self.assertRaises(runtime.Invalid):
            runtime.validate_argument_path("/tmp/path", expanded=True)
        self.assertFalse(runtime.allowed_ruff([]))
        invalid = copy.deepcopy(self.profile)
        invalid["targets"][0]["stack_type"] = "unknown"
        self.put(PROFILE, json.dumps(invalid))
        with self.assertRaises(runtime.Invalid):
            runtime.validate_profile(self.root, PROFILE)
        invalid = copy.deepcopy(self.profile)
        invalid["targets"][0]["root"] = "README.md"
        self.put(PROFILE, json.dumps(invalid))
        with self.assertRaises(runtime.Invalid):
            runtime.validate_profile(self.root, PROFILE)
        self.save_profile()

    def test_missing_source_and_confined_output_paths(self):
        valid_sha = b"b" * 40 + b"\n"
        with mock.patch.object(
            runtime, "git_output", side_effect=[valid_sha, b"missing-source\0", b""]
        ):
            source = runtime.source_identity(self.root, PROFILE)
        self.assertEqual(len(source["source_sha256"]), 64)
        result = mock.Mock(returncode=1, stdout=b"ignored-secret")
        with mock.patch.object(runtime.subprocess, "run", return_value=result):
            with self.assertRaises(runtime.Invalid):
                runtime.git_output(self.root, ["rev-parse", "HEAD"])
        (self.root / "tests").mkdir()
        self.put("tests/test_safe.py", "pass\n")
        target = self.profile["targets"][0]
        command = {
            "argv": ["uv", "run", "pytest", "tests/test_safe.py"],
            "requires_credentials": False,
        }
        self.assertEqual(
            runtime.command_argv(self.root, target, command, "test", None, None),
            command["argv"],
        )
        runtime.bind_output_path(self.root, target, ["make", "test-pulumi"])
        runtime.bind_make_selectors(
            ["make", "test-pulumi", "stack=org/project/dev"],
            target,
            "dev",
            target["environments"]["dev"],
        )
        runtime.bind_output_path(
            self.root,
            target,
            ["make", "test-pulumi", "env=dev"],
        )
        runtime.bind_output_path(
            self.root,
            target,
            [
                "make",
                "test-pulumi",
                "out=.artifacts/devops-sdlc/engine-plans/new.json",
            ],
        )
        validate = self.plan("validate", "dev")
        name = runtime.ARTIFACT_ROOT + "/validate.json"
        runtime.write_plan(self.root, name, validate)
        self.assertEqual(
            runtime.verify_plan(self.root, name, now=1001)["status"], "VERIFIED"
        )

    def test_pulumi_up_destroy_and_import_are_refused_through_the_cli(self):
        for verb in ("up", "destroy", "import"):
            self.profile["targets"][0]["commands"]["validate"] = {
                "argv": ["pulumi", verb, "--stack", "org/project/dev"],
                "requires_credentials": False,
            }
            self.save_profile()
            for extra in ([], ["--execute", "--trust-repo"]):
                with (
                    self.subTest(verb=verb, extra=extra),
                    contextlib.redirect_stdout(io.StringIO()) as output,
                    contextlib.redirect_stderr(io.StringIO()) as errors,
                ):
                    code = runtime.main(
                        [
                            "plan",
                            "--repo",
                            str(self.root),
                            "--profile",
                            PROFILE,
                            "--target",
                            "target",
                            "--stage",
                            "validate",
                            "--environment",
                            "dev",
                            *extra,
                        ]
                    )
                self.assertEqual(code, 2)
                self.assertEqual(output.getvalue(), "")
                record = json.loads(errors.getvalue())
                self.assertEqual(record["status"], "BLOCKED")
                self.assertFalse(record["executed"])
            with self.assertRaises(runtime.Invalid):
                runtime.validate_profile(self.root, PROFILE)

    def test_removed_credential_flags_are_not_accepted_by_the_cli(self):
        for flag in ("--read-only-credentials", "--preview-" + "authorization=x"):
            with (
                self.subTest(flag=flag),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as stopped,
            ):
                runtime.main(
                    [
                        "plan",
                        "--repo",
                        ".",
                        "--profile",
                        PROFILE,
                        "--target",
                        "t",
                        "--stage",
                        "validate",
                        flag,
                    ]
                )
            self.assertEqual(stopped.exception.code, 2)
        for stage in ("validate", "test", "check", "security", "preview"):
            self.assertIn(stage, runtime.STAGES)

    def test_whole_argument_placeholders_and_missing_values(self):
        runtime.validate_placeholder("{stack}", expanded=False)
        with self.assertRaises(runtime.Invalid):
            runtime.validate_placeholder("{stack}", expanded=True)
        target = self.profile["targets"][0]
        command = {"argv": ["make", "{environment}"], "requires_credentials": False}
        with self.assertRaisesRegex(runtime.Invalid, "explicit environment"):
            runtime.command_argv(self.root, target, command, "validate", None, None)

    def test_protected_path_checks_fail_closed(self):
        for path in (Path("relative/path"), Path("/")):
            with self.subTest(path=path), self.assertRaises(runtime.Invalid):
                runtime.check_protected(path)
        with self.assertRaises(OSError):
            runtime.check_protected(Path("/nonexistent-devops-root/file"))
        regular = mock.Mock(st_mode=0o100644, st_nlink=1, st_uid=0)
        runtime.protected_metadata(regular, directory=False)
        for metadata in (
            mock.Mock(st_mode=0o100644, st_nlink=1, st_uid=1000),
            mock.Mock(st_mode=0o100666, st_nlink=1, st_uid=0),
            mock.Mock(st_mode=0o100644, st_nlink=2, st_uid=0),
            mock.Mock(st_mode=0o040755, st_nlink=1, st_uid=0),
        ):
            with (
                self.subTest(mode=metadata.st_mode),
                self.assertRaises(runtime.Invalid),
            ):
                runtime.protected_metadata(metadata, directory=False)

    def test_non_posix_git_metadata_uses_the_host_search_path(self):
        with mock.patch.object(runtime.os, "name", "nt"):
            with mock.patch.dict(os.environ, {"SYSTEMROOT": "C:/Win"}):
                env = runtime.git_environment()
            self.assertEqual(env["SYSTEMROOT"], "C:/Win")
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertNotIn("SYSTEMROOT", runtime.git_environment())
            result = mock.Mock(returncode=0, stdout=b"ok")
            with mock.patch.object(
                runtime.subprocess, "run", return_value=result
            ) as run:
                self.assertEqual(runtime.git_output(self.root, ["status"]), b"ok")
            self.assertEqual(run.call_args.args[0][0], "git")


if __name__ == "__main__":
    unittest.main()
