"""Tests for the 0.1.0 to version 2 profile migration (Story 1.6)."""

from __future__ import annotations

import copy
import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import migrate_profile as mp  # noqa: E402
import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

V1 = PLUGIN / "tests" / "fixtures" / "profiles" / "v1"
FULL = json.loads((V1 / "full.json").read_text(encoding="utf-8"))


def cmd(*argv: str, creds: bool = False) -> dict:
    return {"argv": list(argv), "requires_credentials": creds}


def profile_with(**commands: dict | None) -> dict:
    """A one-target pulumi profile whose commands are the given stages."""
    stages = dict.fromkeys(mp.STAGES)
    stages.update(commands)
    target = {
        "id": "t",
        "stack_type": "pulumi",
        "root": ".",
        "environments": {},
        "commands": stages,
    }
    return {
        "schema_version": 1,
        "project": {"name": "n", "repo": "o/r"},
        "targets": [target],
    }


class Run:
    """Run the CLI in a temporary directory."""

    def __init__(self, test: unittest.TestCase, data: object) -> None:
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.src = self.dir / "in.json"
        self.out = self.dir / "out.yml"
        self.src.write_text(json.dumps(data), encoding="utf-8")

    def go(self, *extra: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = ["--json", str(self.src), "--out", str(self.out), *extra]
        with redirect_stdout(out), redirect_stderr(err):
            code = mp.main(argv)
        return code, out.getvalue(), err.getvalue()


class FixtureMigrationTests(unittest.TestCase):
    def test_output_validates_and_matches_expected(self):
        run = Run(self, FULL)
        code, out, _ = run.go()
        self.assertEqual(code, 0)
        self.assertIn(f"MIGRATED: {run.out}", out)
        expected = (V1 / "full.expected.yml").read_text(encoding="utf-8")
        self.assertEqual(run.out.read_text(encoding="utf-8"), expected)
        self.assertEqual(validate_profile.validate(miniyaml.loads(expected)), [])

    def test_every_value_is_present_or_noted(self):
        run = Run(self, FULL)
        _, out, _ = run.go()
        written = run.out.read_text(encoding="utf-8")
        notes = [ln for ln in out.splitlines() if ln.startswith("degrade_notes: ")]
        self.assertTrue(notes)
        text = "\n".join(notes)
        for target in FULL["targets"]:
            for env in target["environments"].values():
                for value in env.values():
                    self.assertIn(value, text)
            for command in target["commands"].values():
                if command is None:
                    continue
                token = command["argv"][-1]
                self.assertTrue(token in written or token in text, token)

    def test_credentialed_preview_is_noted_not_copied(self):
        run = Run(self, FULL)
        _, out, _ = run.go()
        self.assertIn("requires credentials, not migrated", out)
        self.assertNotIn("pulumi-preview", run.out.read_text(encoding="utf-8"))

    def test_second_run_is_byte_identical(self):
        run = Run(self, FULL)
        _, first_out, _ = run.go()
        first = run.out.read_bytes()
        _, second_out, _ = run.go()
        self.assertEqual(run.out.read_bytes(), first)
        self.assertEqual(first_out, second_out)

    def test_removed_engines_are_dropped_with_notes(self):
        profile, notes = mp.migrate(FULL)
        self.assertEqual([t["id"] for t in profile["targets"]], ["platform", "edge"])
        self.assertIn(
            "target legacy: engine terraform no longer exists, dropped", notes
        )
        self.assertIn(
            "target stacks: engine terraspace no longer exists, dropped", notes
        )


class CommandMappingTests(unittest.TestCase):
    def mapped(self, **commands):
        profile, notes = mp.migrate(profile_with(**commands))
        self.assertEqual(validate_profile.validate(profile), [])
        return profile["make"], notes

    def test_validate_of_pulumi_maps(self):
        make, notes = self.mapped(validate=cmd("make", "pulumi-validate"))
        self.assertEqual(make["pulumi_validate"], "pulumi-validate")
        self.assertEqual(notes, [])

    def test_same_value_twice_is_not_a_conflict(self):
        profile = profile_with(validate=cmd("make", "check-it"))
        second = copy.deepcopy(profile["targets"][0])
        second["id"] = "u"
        profile["targets"].append(second)
        migrated, notes = mp.migrate(profile)
        self.assertEqual(migrated["make"]["pulumi_validate"], "check-it")
        self.assertEqual(notes, [])

    def test_conflicting_value_is_noted(self):
        profile = profile_with(validate=cmd("make", "one"))
        second = copy.deepcopy(profile["targets"][0])
        second["id"] = "u"
        second["commands"]["validate"] = cmd("make", "two")
        profile["targets"].append(second)
        migrated, notes = mp.migrate(profile)
        self.assertEqual(migrated["make"]["pulumi_validate"], "one")
        self.assertEqual(len(notes), 1)
        self.assertIn("already one", notes[0])

    def test_unit_test_is_not_mapped_to_stack_test(self):
        make, notes = self.mapped(test=cmd("make", "test-unit"))
        self.assertIsNone(make["stack_test"])
        self.assertIn("unit-test command has no make key", notes[0])

    def test_e2e_test_maps_to_stack_test(self):
        make, _ = self.mapped(test=cmd("make", "End-To-End"))
        self.assertEqual(make["stack_test"], "End-To-End")
        make, _ = self.mapped(test=cmd("make", "test-e2e"))
        self.assertEqual(make["stack_test"], "test-e2e")

    def test_other_stages_have_no_key(self):
        for stage in ("check", "security"):
            make, notes = self.mapped(**{stage: cmd("make", "thing")})
            self.assertTrue(all(value is None for value in make.values()))
            self.assertIn(f"the {stage} stage has no make key", notes[0])

    def test_non_bare_commands_are_noted_never_copied(self):
        for argv in (
            ["uv", "run", "pytest"],
            ["make", "a", "ENV=x"],
            ["make"],
            ["make", ".hidden"],
        ):
            make, notes = self.mapped(validate=cmd(*argv))
            self.assertIsNone(make["pulumi_validate"])
            self.assertEqual(len(notes), 1)
            self.assertIn(json.dumps(argv), notes[0])
            self.assertIn("bare make target", notes[0])

    def test_validate_of_non_pulumi_engine_would_be_noted(self):
        reason = mp._why_unmapped("validate", "other", ["make", "x"])
        self.assertIn("other validation has no make key", reason)

    def test_credentialed_command_is_noted_in_any_stage(self):
        make, notes = self.mapped(validate=cmd("make", "v", creds=True))
        self.assertIsNone(make["pulumi_validate"])
        self.assertIn("requires credentials", notes[0])


class InputShapeTests(unittest.TestCase):
    def rejects(self, data):
        with self.assertRaises(mp.MigrationError):
            mp.migrate(data)

    def test_rejected_shapes(self):
        base = profile_with()
        cases = [[], {"schema_version": 2}, {"schema_version": 1}]
        cases.append({"schema_version": 1, "project": {}, "targets": {}})
        cases.append({**base, "targets": ["x"]})
        for key in ("id", "stack_type", "root"):
            broken = copy.deepcopy(base)
            broken["targets"][0][key] = 1
            cases.append(broken)
        for key in ("environments", "commands"):
            broken = copy.deepcopy(base)
            broken["targets"][0][key] = []
            cases.append(broken)
        broken = copy.deepcopy(base)
        broken["targets"][0]["environments"] = {"a": {"stack": "s"}}
        cases.append(broken)
        broken = copy.deepcopy(base)
        broken["targets"][0]["environments"] = {"a": "s"}
        cases.append(broken)
        broken = copy.deepcopy(base)
        del broken["targets"][0]["commands"]["check"]
        cases.append(broken)
        for bad in (
            "make",
            {"argv": "make", "requires_credentials": False},
            {"argv": [1], "requires_credentials": False},
            {"argv": [], "requires_credentials": False},
            {"argv": ["make", "x"], "requires_credentials": "no"},
        ):
            broken = copy.deepcopy(base)
            broken["targets"][0]["commands"]["check"] = bad
            cases.append(broken)
        for data in cases:
            with self.subTest(data=data):
                self.rejects(data)


class CliTests(unittest.TestCase):
    def test_unreadable_and_invalid_json(self):
        run = Run(self, {})
        run.src.write_text("{not json", encoding="utf-8")
        code, _, err = run.go()
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        run.src.unlink()
        code, _, err = run.go()
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        self.assertFalse(run.out.exists())

    def test_not_a_v1_profile_is_usage_error(self):
        run = Run(self, {"schema_version": 2})
        code, _, err = run.go()
        self.assertEqual(code, 2)
        self.assertIn("schema_version must be 1", err)

    def test_terraform_only_writes_nothing_and_exits_1(self):
        data = json.loads((V1 / "terraform-only.json").read_text(encoding="utf-8"))
        run = Run(self, data)
        code, out, err = run.go()
        self.assertEqual(code, 1)
        self.assertIn("degrade_notes: target legacy: engine terraform", out)
        self.assertIn("VIOLATION: targets: must be a list of 1 to 100 targets", err)
        self.assertFalse(run.out.exists())

    def test_invalid_result_is_reported_and_not_written(self):
        data = profile_with()
        data["project"]["name"] = "x" * 161
        data["targets"][0]["id"] = "bad id"
        run = Run(self, data)
        code, _, err = run.go()
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: project.name", err)
        self.assertIn("VIOLATION: targets[0].id", err)
        self.assertFalse(run.out.exists())

    def test_unwritable_output_is_usage_error(self):
        run = Run(self, FULL)
        run.out = run.dir / "missing" / "out.yml"
        code, _, err = run.go()
        self.assertEqual(code, 2)
        self.assertIn("cannot write", err)

    def test_failed_replace_removes_the_temporary_file(self):
        run = Run(self, FULL)
        with mock.patch.object(mp.os, "replace", side_effect=OSError(5, "boom")):
            code, _, err = run.go()
        self.assertEqual(code, 2)
        self.assertIn("cannot write", err)
        self.assertEqual([p.name for p in run.dir.iterdir()], ["in.json"])

    def test_missing_arguments_exit_2(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            mp.main([])
        self.assertEqual(caught.exception.code, 2)

    def test_entrypoint(self):
        run = Run(self, FULL)
        argv = ["migrate_profile.py", "--json", str(run.src), "--out", str(run.out)]
        with mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                runpy.run_path(
                    str(PLUGIN / "scripts" / "migrate_profile.py"), run_name="__main__"
                )
        self.assertEqual(caught.exception.code, 0)
        self.assertTrue(run.out.exists())


if __name__ == "__main__":
    unittest.main()
