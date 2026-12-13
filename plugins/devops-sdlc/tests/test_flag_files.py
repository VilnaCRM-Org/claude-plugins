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


LADDER_DIR = FIXTURES / "ladder"
SOAK = "Soak note: 30 minutes clean at 1 percent.\n"


def ladder(base, head, flag, rules="rules.yml", body=None, *extra):
    args = [
        "ladder",
        "--base",
        str(LADDER_DIR / base),
        "--head",
        str(LADDER_DIR / head),
        "--flag",
        flag,
        "--rules",
        str(LADDER_DIR / rules),
    ]
    holder = None
    if body is not None:
        holder = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
        holder.write(body)
        holder.close()
        args += ["--pr-body", holder.name]
    try:
        return run_cli(*args, *extra)
    finally:
        if holder:
            os.unlink(holder.name)


FLAG = "billing.new-invoice-view"
AB = "user.checkout-copy"


class LadderStepTests(NoNetworkCase):
    def test_one_to_five_with_a_soak_note_passes(self):
        code, out, _ = ladder("step-1.yaml", "step-5.yaml", FLAG, body=SOAK)
        self.assertEqual((code, out.endswith("OK\n")), (0, True))

    def test_one_to_twenty_five_skips_a_step(self):
        code, out, _ = ladder("step-1.yaml", "step-25.yaml", FLAG, body=SOAK)
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: ladder skip: billing.new-invoice-view", out)

    def test_two_steps_in_one_pull_request_are_refused_as_a_skip(self):
        for old, new in (("1", "25"), ("5", "50-ab"), ("qa-cohort", "5")):
            with self.subTest(old=old, new=new):
                found = flag_files.ladder_findings(
                    {FLAG: {"ladderStep": old}},
                    {FLAG: {"ladderStep": new}},
                    FLAG,
                    [],
                    SOAK,
                )
                self.assertEqual([rule for rule, _, _ in found][:1], ["ladder skip"])
                self.assertIn("skips a step", found[0][2])

    def test_unquoted_integer_ladder_step_is_the_step_of_that_name(self):
        found = flag_files.ladder_findings(
            {FLAG: {"ladderStep": 1}}, {FLAG: {"ladderStep": 5}}, FLAG, [], SOAK
        )
        self.assertNotIn("ladder step", [rule for rule, _, _ in found])
        self.assertNotIn("ladder skip", [rule for rule, _, _ in found])
        self.assertEqual(flag_files._step_of({"ladderStep": True}), True)

    def test_step_backwards_without_a_kill_is_refused(self):
        code, out, _ = ladder("step-25.yaml", "step-5.yaml", FLAG, body=SOAK)
        self.assertEqual(code, 1)
        self.assertIn("ladder backward", out)

    def test_same_step_needs_no_soak_note(self):
        code, _, _ = ladder("step-5.yaml", "step-5.yaml", FLAG)
        self.assertEqual(code, 0)

    def test_new_flag_starts_at_the_qa_cohort_without_a_note(self):
        code, _, _ = ladder("step-qa.yaml", "step-qa.yaml", AB.replace(AB, FLAG))
        self.assertEqual(code, 0)
        self.assertEqual(
            flag_files.ladder_findings(
                {}, {FLAG: {"ladderStep": "qa-cohort"}}, FLAG, [], ""
            ),
            [],
        )
        self.assertEqual(
            [
                r
                for r, _, _ in flag_files.ladder_findings(
                    None, {FLAG: {"ladderStep": "5"}}, FLAG, [], SOAK
                )
            ],
            ["ladder skip"],
        )

    def test_step_after_the_qa_cohort_needs_a_soak_note(self):
        for body in (None, "", "no note here\n", "Soak note:\n"):
            with self.subTest(body=body):
                code, out, _ = ladder("step-qa.yaml", "step-1.yaml", FLAG, body=body)
                self.assertEqual(code, 1)
                self.assertIn("VIOLATION: missing soak note: " + FLAG, out)

    def test_body_path_that_is_a_directory_counts_as_missing(self):
        code, out, _ = ladder(
            "step-qa.yaml",
            "step-1.yaml",
            FLAG,
            "rules.yml",
            None,
            "--pr-body",
            str(LADDER_DIR),
        )
        self.assertEqual(code, 1)
        self.assertIn("missing soak note", out)

    def test_soak_note_with_markup_is_accepted(self):
        for body in ("- **Soak note** 30m\n", "> Soak note: 30m\n", "SOAK NOTE: ok"):
            with self.subTest(body=body):
                code, _, _ = ladder("step-qa.yaml", "step-1.yaml", FLAG, body=body)
                self.assertEqual(code, 0)

    def test_a_flag_removed_after_its_last_step_passes(self):
        for step in ("100", 100, "kill"):
            with self.subTest(step=step):
                base = {FLAG: {"ladderStep": step}}
                for head in ({}, {"other.flag": {"ladderStep": "1"}}):
                    self.assertEqual(
                        flag_files.ladder_findings(base, head, FLAG, [], ""), []
                    )

    def test_a_flag_removed_mid_ladder_or_never_present_is_refused(self):
        for base in ({FLAG: {"ladderStep": "25"}}, {FLAG: "text"}, {}, [], None):
            with self.subTest(base=base):
                found = flag_files.ladder_findings(base, {}, FLAG, [], "")
                self.assertEqual(
                    found, [("ladder", FLAG, "flag is not in the head file")]
                )

    def test_flag_missing_from_the_head_is_refused(self):
        code, out, _ = ladder("step-1.yaml", "step-5.yaml", "billing.absent", body=SOAK)
        self.assertEqual(code, 1)
        self.assertIn("ladder: billing.absent: flag is not in the head file", out)
        self.assertEqual(
            flag_files.ladder_findings({}, [], FLAG, [], "")[0][0], "ladder"
        )
        self.assertEqual(
            flag_files.ladder_findings({}, {FLAG: 1}, FLAG, [], "")[0][0], "ladder"
        )

    def test_unknown_step_is_refused(self):
        out = flag_files.ladder_findings(
            {}, {FLAG: {"ladderStep": "7"}}, FLAG, [], SOAK
        )
        self.assertEqual([r for r, _, _ in out], ["ladder step"])

    def test_leaving_a_kill_restarts_at_the_qa_cohort(self):
        base = {FLAG: {"ladderStep": "kill"}}
        up = {FLAG: {"ladderStep": "qa-cohort"}}
        self.assertEqual(flag_files.ladder_findings(base, up, FLAG, [], ""), [])
        two = {FLAG: {"ladderStep": "1"}}
        self.assertEqual(
            [r for r, _, _ in flag_files.ladder_findings(base, two, FLAG, [], SOAK)],
            ["ladder skip"],
        )


class LadderExposureTests(NoNetworkCase):
    def test_one_to_five_percent_passes(self):
        code, out, _ = ladder("pct-1.yaml", "pct-5.yaml", FLAG, body=SOAK)
        self.assertEqual((code, out), (0, "OK\n"))

    def test_one_to_twenty_five_percent_fails(self):
        code, out, _ = ladder("pct-1.yaml", "pct-25.yaml", FLAG, body=SOAK)
        self.assertEqual(code, 1)
        self.assertIn("ladder skip", out)

    def test_raised_percentage_under_an_unchanged_step_fails(self):
        code, out, _ = ladder("pct-1.yaml", "pct-25-declared-1.yaml", FLAG)
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: ladder step mismatch: " + FLAG, out)

    def test_qa_rules_do_not_count_and_qa_cohort_serves_zero(self):
        code, out, _ = ladder("pct-qa.yaml", "pct-qa.yaml", FLAG)
        self.assertEqual((code, out), (0, "OK\n"))

    def test_exposure_edge_cases(self):
        def found(flag):
            return [
                r
                for r, _, _ in flag_files.ladder_findings(
                    {}, {FLAG: flag}, FLAG, [], SOAK
                )
            ]

        base = {"ladderStep": "1", "defaultRule": {"variation": "off"}}
        self.assertNotIn("ladder step mismatch", found(base))
        self.assertIn(
            "ladder step mismatch",
            found({**base, "defaultRule": {"variation": "on"}}),
        )
        odd = {**base, "targeting": ["x", {"percentage": {"on": "7", "off": True}}]}
        self.assertIn("ladder step mismatch", found(odd))
        self.assertNotIn("ladder step mismatch", found({**odd, "targeting": "no"}))
        self.assertEqual(flag_files._exposure({"targeting": [{"name": "r"}]}), None)
        cohort = {"query": "beta eq true", "variation": "on"}
        self.assertNotIn("ladder step mismatch", found({**base, "targeting": [cohort]}))
        rollout = {"query": "beta eq true", "percentage": {"on": 25, "off": 75}}
        self.assertIn("ladder step mismatch", found({**base, "targeting": [rollout]}))
        self.assertIn(
            "ladder step mismatch",
            found({**base, "targeting": [{"variation": "on"}]}),
        )
        exp = {"experiment": {"variants": ["c", "t"], "control": "c"}}
        self.assertEqual(
            flag_files._exposure(
                {**exp, "defaultRule": {"percentage": {"t": 5, "c": 95}}}
            ),
            5,
        )

    def test_env_defaults_from_the_head_file_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            head = Path(tmp) / "test.yaml"
            head.write_text(
                f"{FLAG}:\n  variations: {{on: true, off: false}}\n"
                "  defaultRule: {variation: off}\n  codeDefault: false\n"
                "  ladderStep: kill\n  targeting:\n"
                "    - {name: qa-forced-a, variation: on}\n"
            )
            code, out, _ = run_cli(
                "ladder",
                "--base",
                str(LADDER_DIR / "step-5.yaml"),
                "--head",
                str(head),
                "--flag",
                FLAG,
                "--rules",
                str(LADDER_DIR / "rules.yml"),
            )
        self.assertEqual((code, out), (0, "OK\n"))


class AbAndFinalStepTests(NoNetworkCase):
    def test_fifty_ab_with_a_proper_block_passes(self):
        code, out, _ = ladder("ab-prev.yaml", "ab-good.yaml", AB, body=SOAK)
        self.assertEqual((code, out), (0, "OK\n"))

    def test_each_fifty_ab_rule_is_enforced(self):
        good = miniyaml.loads((LADDER_DIR / "ab-good.yaml").read_text())[AB]
        base = {AB: {"ladderStep": "25"}}

        def run(**changes):
            block = {**good["experiment"], **changes}
            head = {AB: {**good, "experiment": block}}
            return flag_files.ladder_findings(base, head, AB, [], SOAK)

        self.assertEqual(run(), [])
        self.assertIn("two variants", run(variants=["a"])[0][2])
        self.assertIn("two variants", run(variants="x")[0][2])
        self.assertIn(
            "weights 50 and 50", run(weights={"control": 50, "treatment": 40})[0][2]
        )
        self.assertIn("weights 50 and 50", run(weights={"a": 50, "b": 50})[0][2])
        self.assertIn("weights 50 and 50", run(weights=None)[0][2])
        self.assertIn("tracking_key", run(tracking_key="other.key")[0][2])
        for block in (None, [good["experiment"], good["experiment"]]):
            head = {AB: {**good, "experiment": block}}
            out = flag_files.ladder_findings(base, head, AB, [], SOAK)
            self.assertIn("exactly one experiment block", out[0][2])

    def test_hundred_requires_the_treatment_as_default(self):
        ab = miniyaml.loads((LADDER_DIR / "ab-good.yaml").read_text())[AB]
        base = {AB: ab}
        done = {
            AB: {**ab, "ladderStep": "100", "defaultRule": {"variation": "treatment"}}
        }
        self.assertEqual(flag_files.ladder_findings(base, done, AB, [], SOAK), [])
        stay = {AB: {**ab, "ladderStep": "100"}}
        self.assertEqual(
            flag_files.ladder_findings(base, stay, AB, [], SOAK)[0][0], "final step"
        )
        no_list = {"experiment": {"variants": "x", "control": "c"}}
        stay_list = {
            AB: {**ab, "ladderStep": "100", "experiment": no_list["experiment"]}
        }
        self.assertEqual(
            flag_files.ladder_findings(base, stay_list, AB, [], SOAK)[0][0],
            "final step",
        )

    def test_hundred_without_an_experiment_requires_on(self):
        base = {FLAG: {"ladderStep": "50-ab"}}
        on = {FLAG: {"ladderStep": "100", "defaultRule": {"variation": "on"}}}
        off = {FLAG: {"ladderStep": "100", "defaultRule": {"variation": "off"}}}
        self.assertEqual(flag_files.ladder_findings(base, on, FLAG, [], SOAK), [])
        self.assertEqual(
            flag_files.ladder_findings(base, off, FLAG, [], SOAK)[0][0], "final step"
        )
        self.assertEqual(
            flag_files.ladder_findings([], off, FLAG, [], SOAK)[0][0], "ladder skip"
        )

    def test_kill_step_requires_the_kill_shape(self):
        code, out, _ = ladder("ab-prev.yaml", "kill-ok.yaml", AB, body="")
        self.assertEqual(code, 1)
        self.assertIn("forced-variant rule in prod", out)
        code, out, _ = ladder(
            "ab-prev.yaml", "kill-ok.yaml", AB, "rules.yml", "", "--env", "test"
        )
        self.assertEqual((code, out), (0, "OK\n"))
        code, out, _ = ladder("ab-prev.yaml", "kill-bad.yaml", AB, body="")
        self.assertEqual(code, 1)
        self.assertIn("ladder backward", out)


class GuardrailTests(NoNetworkCase):
    def test_every_profile_guardrail_must_be_a_metric(self):
        code, out, _ = ladder("ab-prev.yaml", "ab-good.yaml", AB, body=SOAK)
        self.assertEqual(code, 0)
        text = (LADDER_DIR / "ab-good.yaml").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            head = Path(tmp) / "head.yaml"
            head.write_text(text.replace(", payment_failure_ratio", ""))
            code, out, _ = run_cli(
                "ladder",
                "--base",
                str(LADDER_DIR / "ab-prev.yaml"),
                "--head",
                str(head),
                "--flag",
                AB,
                "--rules",
                str(LADDER_DIR / "rules.yml"),
            )
        self.assertEqual(code, 1)
        self.assertIn(
            "business guardrail: user.checkout-copy: payment_failure_ratio", out
        )

    def test_empty_list_prints_the_degrade_note(self):
        code, out, _ = ladder(
            "ab-prev.yaml", "ab-good.yaml", AB, "rules-empty.yml", SOAK
        )
        self.assertEqual(code, 0)
        self.assertIn("NOTE: no business guardrails declared", out)
        self.assertTrue(out.endswith("OK\n"))

    def test_malformed_rules_are_findings(self):
        for name, text in (
            ("rules-bad.yml", "has no name"),
            ("rules-not-list.yml", "not a list"),
        ):
            with self.subTest(name=name):
                code, out, _ = ladder("step-1.yaml", "step-5.yaml", FLAG, name, SOAK)
                self.assertEqual(code, 1)
                self.assertIn(text, out)

    def test_rules_file_that_is_not_a_mapping_is_refused(self):
        self.assertEqual(flag_files._guardrail_names(["x"])[1][0][0], "rules")

    def test_unreadable_yaml_is_a_violation_and_missing_file_exits_two(self):
        code, out, _ = run_cli(
            "ladder",
            "--base",
            str(FIXTURES / "unreadable.yaml"),
            "--head",
            str(LADDER_DIR / "step-5.yaml"),
            "--flag",
            FLAG,
            "--rules",
            str(LADDER_DIR / "rules.yml"),
        )
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: unreadable", out)
        code, out, err = ladder("absent.yaml", "step-5.yaml", FLAG)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot read the ladder files", err)


class KillShapeTests(NoNetworkCase):
    def kill(self, name, *extra):
        return run_cli("kill-shape", str(LADDER_DIR / name), *extra)

    def test_kill_shape_passes_in_test_with_a_forced_rule(self):
        self.assertEqual(self.kill("kill-ok.yaml", "--env", "test")[:2], (0, "OK\n"))

    def test_environment_is_inferred_from_the_flag_file_name(self):
        source = (LADDER_DIR / "kill-ok.yaml").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            for name, expected in (
                ("test.yaml", 0),
                ("prod.yaml", 1),
                ("other.yaml", 1),
            ):
                path = Path(tmp) / name
                path.write_text(source, encoding="utf-8")
                self.assertEqual(run_cli("kill-shape", str(path))[0], expected, name)

    def test_forced_rule_is_refused_in_prod_by_default(self):
        code, out, _ = self.kill("kill-ok.yaml")
        self.assertEqual(code, 1)
        self.assertIn("rule qa-forced-treatment is a forced-variant rule in prod", out)
        self.assertEqual(self.kill("kill-ok.yaml", "--env", "prod")[0], 1)

    def test_each_violation_names_its_rule(self):
        code, out, _ = self.kill("kill-bad.yaml", "--env", "test")
        self.assertEqual(code, 1)
        for text in (
            "default is not the control",
            "defaultRule gives control 80 percent"
            if False
            else "defaultRule gives treatment 20 percent",
            "flag still holds scheduledRollout",
            "rule half still serves treatment",
            "rule split gives treatment 10 percent",
            "rule 2 is not a mapping",
        ):
            self.assertIn(text, out)

    def test_flag_option_and_non_experiment_flags(self):
        self.assertEqual(self.kill("step-5.yaml")[:2], (0, "OK\n"))
        code, out, _ = self.kill("step-5.yaml", "--flag", FLAG)
        self.assertEqual(code, 0)
        code, out, _ = self.kill("step-5.yaml", "--flag", "x.y")
        self.assertIn("kill shape: x.y: flag is not in the file", out)

    def test_a_live_boolean_flag_is_not_killed_without_the_flag_option(self):
        code, out, _ = self.kill("live-boolean.yaml")
        self.assertEqual(code, 1)
        self.assertIn(f"VIOLATION: kill shape: {FLAG}: default is not the control", out)
        self.assertEqual(self.kill("live-boolean.yaml", "--flag", FLAG)[0], 1)

    def test_shape_edge_cases(self):
        find = flag_files.kill_shape_findings
        self.assertEqual(find([], "test")[0][0], "flag schema")
        self.assertEqual(find({"a.b": 1}, "test", "a.b")[0][2], "flag is not a mapping")
        flag = {
            "defaultRule": {
                "variation": "off",
                "percentage": 5,
                "progressiveRollout": {},
            },
            "targeting": "x",
        }
        details = [d for _, _, d in find({"a.b": flag}, "test", "a.b")]
        self.assertEqual(
            details,
            [
                "defaultRule percentage is not a mapping",
                "defaultRule still holds progressiveRollout",
                "targeting is not a list",
            ],
        )
        bare = {
            "defaultRule": "x",
            "targeting": [{"percentage": {"off": 100, "on": 0}}],
        }
        self.assertEqual(
            [d for _, _, d in find({"a.b": bare}, "test", "a.b")],
            ["default is not the control"],
        )
        self.assertEqual(
            find({"a.b": {"experiment": {"control": 5}}}, "test")[0][2],
            "default is not the control",
        )

    def test_rule_level_rollout_steps_are_refused_in_every_rule(self):
        find = flag_files.kill_shape_findings
        for name in flag_files.ROLLOUT_STEPS:
            flag = {
                "defaultRule": {"variation": "off"},
                "targeting": [
                    {"name": "cohort", "variation": "off", name: {"end": "on"}},
                    {"name": "qa-forced-a", "variation": "on", name: {}},
                ],
            }
            details = [d for _, _, d in find({"a.b": flag}, "test", "a.b")]
            self.assertEqual(
                details,
                [
                    f"rule cohort still holds {name}",
                    f"rule qa-forced-a still holds {name}",
                ],
            )

    def test_forced_rule_in_test_holds_no_percentage(self):
        flag = {
            "defaultRule": {"variation": "off"},
            "targeting": [
                {"name": "qa-forced-a", "variation": "on"},
                {"name": "qa-forced-b", "percentage": {"on": 50, "off": 50}},
            ],
        }
        details = [
            d for _, _, d in flag_files.kill_shape_findings({"a.b": flag}, "test")
        ]
        self.assertEqual(details, ["rule qa-forced-b holds a percentage"])

    def test_unreadable_flag_file(self):
        code, out, err = self.kill("absent.yaml")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot read the flag file", err)
        code, out, _ = run_cli("kill-shape", str(FIXTURES / "unreadable.yaml"))
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: unreadable", out)

    def test_kill_step_is_accepted_by_check_and_weights_are_validated(self):
        doc = miniyaml.loads((LADDER_DIR / "kill-ok.yaml").read_text())
        self.assertEqual(flag_files.check_flags(doc), [])
        block = doc[AB]["experiment"]
        block["weights"] = {"control": "x"}
        out = flag_files.check_flags(doc)
        self.assertIn("invalid field weights", out[0][2])
        block["weights"] = {"control": True}
        self.assertIn("invalid field weights", flag_files.check_flags(doc)[0][2])
        block["weights"] = [1]
        self.assertIn("invalid field weights", flag_files.check_flags(doc)[0][2])


if __name__ == "__main__":
    unittest.main()
