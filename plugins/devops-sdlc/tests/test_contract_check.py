"""Tests of the platform contract validator (Story 2.1)."""

from __future__ import annotations

import contextlib
import copy
import io
import runpy
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import contract_check  # noqa: E402
import miniyaml  # noqa: E402

CONTRACT = PLUGIN / "contract" / "platform-contract.yml"
FIXTURES = PLUGIN / "tests" / "fixtures" / "contracts"
SCRIPT = PLUGIN / "scripts" / "contract_check.py"

# Each mutated fixture and the rule its violation line must name.
MUTATIONS = {
    "unknown-key.yml": "unknown key",
    "missing-key.yml": "missing key",
    "flag-example-violates.yml": "flag key",
    "rollout-name-rule.yml": "rollout name",
    "metric-outside-set.yml": "metric",
    "ladder-out-of-order.yml": "ladder",
    "exit-code-removed.yml": "exit code",
    "stack-command-removed.yml": "stack command",
    "recording-rule-missing.yml": "recording rule",
    "recording-rule-source-swapped.yml": "recording rule",
    "template-query-outside.yml": "analysis template",
    "unreadable-yaml.yml": "unreadable",
}


def shipped() -> dict:
    return miniyaml.loads(CONTRACT.read_text(encoding="utf-8"))


def rules(doc) -> list[str]:
    return [rule for rule, _ in contract_check.validate(doc)]


def run_cli(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = contract_check.main(list(arguments))
    return code, out.getvalue(), err.getvalue()


class ShippedContractTests(unittest.TestCase):
    def test_shipped_contract_validates_with_exit_zero(self):
        code, out, _ = run_cli("validate", str(CONTRACT))
        self.assertEqual((code, out), (0, "VALID\n"))

    def test_contract_version_is_one(self):
        self.assertEqual(shipped()["contract_version"], 1)

    def test_stack_commands_list_four_targets_with_codes_and_keys(self):
        stack = shipped()["stack"]
        self.assertEqual(
            [c["command"] for c in stack["commands"]],
            [
                "make stack-up",
                "make stack-test",
                "make stack-logs SERVICE=<name>",
                "make stack-down",
            ],
        )
        self.assertEqual([c["code"] for c in stack["exit_codes"]], [0, 1, 2, 3])
        self.assertEqual(stack["last_line_keys"], ["command", "status", "services"])

    def test_environments_url_ladder_and_health(self):
        doc = shipped()
        self.assertEqual(doc["environments"], ["local", "test", "prod"])
        self.assertEqual(doc["urls"]["local"], "<service>.localhost")
        self.assertEqual(doc["urls"]["remote_hosts"], ["app.<domain>", "api.<domain>"])
        self.assertEqual(doc["ladder"], ["qa-cohort", "1", "5", "25", "50-ab", "100"])
        self.assertEqual(doc["health"]["readiness"], "/api/health")

    def test_recording_rules_and_templates_pin_one_rule_each(self):
        doc = shipped()
        self.assertEqual(
            [r["name"] for r in doc["recording_rules"]],
            [
                "service:http_error_ratio:rate5m",
                "service:http_server_request_duration_seconds:p95_5m",
                "service:container_restarts:increase15m",
            ],
        )
        reads = {t["name"]: t["reads"] for t in doc["analysis_templates"]}
        self.assertEqual(reads, contract_check.ANALYSIS_TEMPLATES)
        self.assertEqual(
            set(reads.values()), {r["name"] for r in doc["recording_rules"]}
        )

    def test_labels_and_logs_and_rollout(self):
        doc = shipped()
        self.assertIn("vilna.io/flag-set", doc["labels"]["workload"])
        self.assertEqual(
            doc["logs"]["fields"],
            ["service", "env", "trace_id", "request_id", "level", "message"],
        )
        self.assertEqual(doc["rollout"]["max_unavailable"], 0)


class MutatedFixtureTests(unittest.TestCase):
    def test_every_fixture_is_listed_and_every_listed_fixture_exists(self):
        found = {path.name for path in FIXTURES.glob("*.yml")}
        self.assertEqual(found, set(MUTATIONS))
        self.assertGreaterEqual(len(found), 8)

    def test_each_mutated_copy_exits_one_and_names_its_rule(self):
        for name, rule in MUTATIONS.items():
            with self.subTest(name=name):
                code, out, _ = run_cli("validate", str(FIXTURES / name))
                self.assertEqual(code, 1)
                self.assertIn(f"VIOLATION: {rule}:", out)


class MutatedDocumentTests(unittest.TestCase):
    def mutate(self, change) -> list[str]:
        doc = copy.deepcopy(shipped())
        change(doc)
        return rules(doc)

    def test_non_mapping_document(self):
        self.assertEqual(rules([]), ["type"])

    def test_wrong_scalar_type_and_bool_is_not_int(self):
        self.assertEqual(
            self.mutate(lambda d: d.update(contract_version="1")), ["type"]
        )
        self.assertEqual(
            self.mutate(lambda d: d.update(contract_version=True)), ["type"]
        )

    def test_wrong_list_type(self):
        self.assertEqual(self.mutate(lambda d: d.update(ladder="qa-cohort")), ["type"])

    def test_contract_version_other_than_one(self):
        self.assertEqual(
            self.mutate(lambda d: d.update(contract_version=2)), ["contract version"]
        )

    def test_environment_missing_and_label_and_log_field(self):
        self.assertEqual(
            self.mutate(lambda d: d["environments"].remove("prod")), ["environment"]
        )
        self.assertEqual(
            self.mutate(lambda d: d["labels"]["workload"].pop()), ["label"]
        )
        self.assertEqual(
            self.mutate(lambda d: d["logs"]["fields"].remove("trace_id")), ["log field"]
        )

    def test_health_path_changed(self):
        self.assertEqual(
            self.mutate(lambda d: d["health"].update(liveness="/live")), ["health"]
        )

    def test_names_out_of_order_are_reported(self):
        self.assertEqual(
            self.mutate(lambda d: d["environments"].reverse()), ["environment"]
        )

    def test_names_outside_the_set_are_reported(self):
        self.assertEqual(
            self.mutate(lambda d: d["environments"].append("stage")), ["environment"]
        )

    def test_stack_status_and_last_line_keys(self):
        self.assertEqual(
            self.mutate(lambda d: d["stack"].update(status="soon")), ["stack status"]
        )
        self.assertEqual(
            self.mutate(lambda d: d["stack"]["last_line_keys"].pop()), ["last line"]
        )

    def test_extra_command_removed(self):
        self.assertEqual(
            self.mutate(lambda d: d["stack"]["extra_commands"].pop()), ["stack command"]
        )

    def test_metric_identifier_label_is_rejected(self):
        self.assertEqual(
            self.mutate(lambda d: d["metrics"][0]["labels"].append("user_id")),
            ["metric label"],
        )

    def test_recording_rule_source_must_be_a_standard_metric(self):
        self.assertEqual(
            self.mutate(lambda d: d["recording_rules"][0].update(source="up")),
            ["recording rule"],
        )

    def test_recording_rule_source_is_pinned_per_rule(self):
        self.assertEqual(
            self.mutate(
                lambda d: d["recording_rules"][0].update(
                    source="kube_pod_container_status_restarts_total"
                )
            ),
            ["recording rule"],
        )

    def test_unknown_recording_rule_name_has_no_pinned_source(self):
        self.assertEqual(
            self.mutate(lambda d: d["recording_rules"][0].update(name="x:y:z")),
            ["recording rule"],
        )

    def test_template_with_unknown_name_has_no_pinned_rule(self):
        def rename(doc):
            doc["analysis_templates"][0]["name"] = "custom"

        self.assertEqual(self.mutate(rename), ["analysis template"])

    def test_template_fields_are_pinned(self):
        def change(doc):
            template = doc["analysis_templates"][1]
            template.update(kind="Other", min_traffic=False, no_data="success")

        self.assertEqual(self.mutate(change), ["analysis template"] * 3)

    def test_rollout_rules(self):
        def change(doc):
            doc["rollout"].update(strategy="rolling", max_unavailable=1)
            doc["workload_names"]["hpa"] = "any"

        self.assertEqual(
            self.mutate(change), ["rollout strategy", "rollout surge", "workload name"]
        )

    def test_flag_rules(self):
        def change(doc):
            flags = doc["flags"]
            flags["key_pattern"] = "^.*$"
            flags["invalid_examples"].append("ok.key")
            flags.update(default="on", change_via="direct", evaluation="open")

        self.assertEqual(
            self.mutate(change),
            [
                "flag key",
                "flag key",
                "flag default",
                "flag change",
                "flag evaluation",
            ],
        )

    def test_release_images_and_secrets_rules(self):
        def change(doc):
            doc["release"]["writer"] = "agent"
            doc["images"].update(registry="docker.io", image_digest_compared=True)
            doc["secrets"]["prod"] = "secret"

        self.assertEqual(
            self.mutate(change), ["release", "images", "images", "secrets"]
        )


class FlagKeyTests(unittest.TestCase):
    def test_valid_keys_pass(self):
        for key in ("billing.new-invoice-view", "user.two-factor-login", "a.b"):
            with self.subTest(key=key):
                self.assertTrue(contract_check.flag_key_valid(key))

    def test_invalid_keys_fail(self):
        for key in ("Billing.New", "billing.", ".x", "a.b.c", "a.b\n", "", "a_b.c"):
            with self.subTest(key=key):
                self.assertFalse(contract_check.flag_key_valid(key))


class CommandLineTests(unittest.TestCase):
    def test_missing_file_exits_two(self):
        code, out, err = run_cli("validate", str(FIXTURES / "does-not-exist.yml"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot read", err)

    def test_non_utf8_file_exits_two(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "bad.yml"
            target.write_bytes(b"\xff\xfe\x00")
            code, _, err = run_cli("validate", str(target))
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_unreadable_yaml_reports_the_parser_message(self):
        findings = contract_check.validate_file(FIXTURES / "unreadable-yaml.yml")
        self.assertEqual([rule for rule, _ in findings], ["unreadable"])
        self.assertIn("anchor", findings[0][1])

    def test_script_runs_as_main(self):
        out = io.StringIO()
        argv = [str(SCRIPT), "validate", str(CONTRACT)]
        with (
            contextlib.redirect_stdout(out),
            unittest.mock.patch.object(sys, "argv", argv),
            self.assertRaises(SystemExit) as raised,
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual((raised.exception.code, out.getvalue()), (0, "VALID\n"))


if __name__ == "__main__":
    unittest.main()
