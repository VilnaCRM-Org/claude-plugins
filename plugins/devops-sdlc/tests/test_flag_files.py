"""Tests of the offline flag-file checker (Story 2.8)."""

from __future__ import annotations

import contextlib
import io
import os
import re
import runpy
import shutil
import socket
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import flag_files  # noqa: E402
import miniyaml  # noqa: E402

FIXTURES = PLUGIN / "tests" / "fixtures" / "flags"
SCRIPT = PLUGIN / "scripts" / "flag_files.py"
SECRETS = {
    "GH_TOKEN": "ghp_" + "0123456789abcdefghijklmnopqrstuvwxyz",
    "PULUMI_ACCESS_TOKEN": "pul-" + "0123456789abcdef" * 2 + "01234567",
    "CLOUDFLARE_API_TOKEN": "cf-token-0123456789abcdefghijklmnop",
    "FLAG_ADMIN_KEY": "flag-admin-key-0123456789abcdef",
}


def run_cli(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = flag_files.main(list(arguments))
    return code, out.getvalue(), err.getvalue()


def check_self(name: str) -> tuple[int, str, str]:
    path = str(FIXTURES / name)
    return run_cli("check", path, "--env", "test", "--peer", path)


def rules(name: str) -> list[str]:
    return re.findall(r"^VIOLATION: ([^:]+):", check_self(name)[1], re.M)


class NoNetworkCase(unittest.TestCase):
    """Every test runs with a socket guard and the child secrets set."""

    def setUp(self) -> None:
        guard = unittest.mock.patch.object(
            socket.socket, "connect", side_effect=AssertionError("network")
        )
        guard.start()
        self.addCleanup(guard.stop)
        env = unittest.mock.patch.dict(os.environ, SECRETS)
        env.start()
        self.addCleanup(env.stop)


class ValidFileTests(NoNetworkCase):
    def test_shipped_pair_passes_with_the_sibling_peer(self):
        code, out, err = run_cli("check", str(FIXTURES / "test.yaml"), "--env", "test")
        self.assertEqual((code, out, err), (0, "OK\n", ""))

    def test_prod_resolves_the_test_sibling(self):
        code, out, _ = run_cli("check", str(FIXTURES / "prod.yaml"), "--env", "prod")
        self.assertEqual((code, out), (0, "OK\n"))

    def test_default_on_is_allowed_after_the_hundred_step(self):
        doc = miniyaml.loads((FIXTURES / "test.yaml").read_text(encoding="utf-8"))
        self.assertEqual(doc["user.two-factor-login"]["defaultRule"]["variation"], "on")
        self.assertEqual(flag_files.check_flags(doc, doc), [])


class KeyAndDefaultTests(NoNetworkCase):
    def test_bad_key_is_refused_and_named(self):
        code, out, _ = check_self("bad-key.yaml")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: flag key: Billing.New:", out)

    def test_code_default_on_is_refused(self):
        code, out, _ = check_self("code-default-on.yaml")
        self.assertEqual(code, 1)
        self.assertIn("code default: billing.new-invoice-view", out)

    def test_default_on_before_the_hundred_step_is_refused(self):
        code, out, _ = check_self("default-on-early.yaml")
        self.assertEqual(code, 1)
        self.assertIn("default variation: billing.new-invoice-view", out)

    def test_off_variation_that_evaluates_true_is_refused(self):
        flags = {
            "billing.new-invoice-view": {
                "variations": {"on": False, "off": True},
                "defaultRule": {"variation": "off"},
                "codeDefault": False,
            }
        }
        out = flag_files.check_flags(flags)
        self.assertEqual(
            out,
            [
                (
                    "default variation",
                    "billing.new-invoice-view",
                    "the off variation does not evaluate off",
                )
            ],
        )

    def test_default_rule_with_a_split_before_the_hundred_step_is_refused(self):
        for field, value in (
            ("percentage", {"on": 100, "off": 0}),
            ("progressiveRollout", {"initial": {}}),
        ):
            flags = {
                "billing.new-invoice-view": {
                    "variations": {"on": True, "off": False},
                    "defaultRule": {"variation": "off", field: value},
                    "codeDefault": False,
                }
            }
            with self.subTest(field=field):
                self.assertEqual(
                    flag_files.check_flags(flags),
                    [
                        (
                            "default variation",
                            "billing.new-invoice-view",
                            f"defaultRule holds {field}",
                        )
                    ],
                )

    def test_value_problems_name_their_flag(self):
        self.assertEqual(
            rules("bad-values.yaml"),
            [
                "flag schema",
                "code default",
                "default variation",
                "ladder step",
                "experiment",
                "default variation",
            ],
        )

    def test_flag_without_a_peer_entry_is_refused_both_ways(self):
        code, out, _ = run_cli(
            "check",
            str(FIXTURES / "only-here.yaml"),
            "--env",
            "test",
            "--peer",
            str(FIXTURES / "test.yaml"),
        )
        self.assertEqual(code, 1)
        self.assertIn("flag coverage: billing.only-here: no entry in the other", out)
        self.assertIn("flag coverage: user.two-factor-login: no entry in this", out)

    def test_peer_that_is_not_a_mapping_skips_coverage(self):
        self.assertEqual(flag_files.check_flags({}, ["x"]), [])


class ExperimentTests(NoNetworkCase):
    def test_default_that_is_not_the_control_is_refused(self):
        code, out, _ = check_self("experiment-default-not-control.yaml")
        self.assertEqual(code, 1)
        self.assertIn("default is not the control", out)

    def test_each_missing_field_is_named(self):
        _, out, _ = check_self("experiment-missing.yaml")
        for name in flag_files.EXPERIMENT_KEYS[1:]:
            self.assertIn(f"missing field {name}", out)
        self.assertNotIn("missing field id", out)

    def test_invalid_values_are_named(self):
        _, out, _ = check_self("experiment-values.yaml")
        for name in (
            "id",
            "guardrail_metrics",
            "control",
            "start_date",
            "max_duration",
            "min_sample_size",
        ):
            self.assertIn(f"user.a-one: invalid field {name}", out)
        self.assertIn("unknown experiment key extra", out)
        self.assertIn("user.a-two: invalid field start_date", out)
        self.assertIn("user.a-two: invalid field min_sample_size", out)
        self.assertNotIn("user.a-two: invalid field control", out)

    def test_valid_experiment_passes(self):
        doc = miniyaml.loads((FIXTURES / "test.yaml").read_text(encoding="utf-8"))
        self.assertEqual(
            flag_files.check_flags({"user.checkout-copy": doc["user.checkout-copy"]}),
            [],
        )


class SchemaTests(NoNetworkCase):
    def test_forbidden_and_unknown_keys_are_blockers(self):
        code, out, _ = check_self("forbidden.yaml")
        self.assertEqual(code, 1)
        self.assertIn("forbidden key: billing.new-invoice-view: ignoreWarnings", out)
        self.assertIn("forbidden key: billing.new-invoice-view: skipChecklist", out)
        self.assertIn(
            "flag schema: billing.new-invoice-view: unknown key surprise", out
        )

    def test_forbidden_key_inside_a_list_is_found(self):
        doc = {
            "billing.a-b": {
                "defaultRule": {"variation": "off"},
                "codeDefault": False,
                "targeting": [{"skipChecklist": True}],
            }
        }
        self.assertEqual(
            [rule for rule, _, _ in flag_files.check_flags(doc)], ["forbidden key"]
        )

    def test_file_that_is_not_a_mapping_is_refused(self):
        self.assertEqual(rules("not-mapping.yaml"), ["flag schema"])


class CliTests(NoNetworkCase):
    def test_unreadable_yaml_is_a_violation(self):
        code, out, _ = run_cli(
            "check",
            str(FIXTURES / "unreadable.yaml"),
            "--env",
            "test",
            "--peer",
            str(FIXTURES / "test.yaml"),
        )
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: unreadable:", out)

    def test_missing_file_exits_two(self):
        code, out, err = run_cli(
            "check", str(FIXTURES / "absent.yaml"), "--env", "test"
        )
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot read the flag files", err)

    def test_binary_file_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.yaml"
            path.write_bytes(b"\xff\xfe\x00")
            code, _, _ = run_cli(
                "check", str(path), "--env", "test", "--peer", str(path)
            )
        self.assertEqual(code, 2)

    def test_output_never_carries_a_credential(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.yaml"
            shutil.copy(FIXTURES / "forbidden.yaml", path)
            text = path.read_text(encoding="utf-8") + (
                f"billing.{'x' * 3}-{SECRETS['GH_TOKEN']}:\n  surprise: 1\n"
            )
            path.write_text(text, encoding="utf-8")
            code, out, err = run_cli(
                "check", str(path), "--env", "test", "--peer", str(path)
            )
        self.assertEqual(code, 1)
        for value in SECRETS.values():
            self.assertNotIn(value, out + err)

    def test_module_reads_no_environment_and_opens_no_connection(self):
        source = SCRIPT.read_text(encoding="utf-8")
        for needle in ("os.environ", "getenv", "import socket", "urllib", "subprocess"):
            self.assertNotIn(needle, source)

    def test_entrypoint_runs_as_a_script(self):
        argv = ["flag_files.py", "check", str(FIXTURES / "test.yaml"), "--env", "test"]
        with (
            unittest.mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(io.StringIO()) as out,
            self.assertRaises(SystemExit) as raised,
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual((raised.exception.code, out.getvalue()), (0, "OK\n"))


if __name__ == "__main__":
    unittest.main()
