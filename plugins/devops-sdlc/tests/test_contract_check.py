"""Tests of the platform contract validator and manifest lint (Stories 2.1, 2.2)."""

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


CHARTS = PLUGIN / "tests" / "fixtures" / "charts"
GOOD = CHARTS / "good"
ANCHOR = CHARTS / "anchor"
PRISTINE = [
    doc
    for path in sorted(GOOD.glob("*.yaml"))
    for doc in miniyaml.loads_all(path.read_text(encoding="utf-8"))
]


def find(docs: list, kind: str, name: str | None = None) -> dict:
    return next(
        d
        for d in docs
        if d["kind"] == kind and (name is None or d["metadata"]["name"] == name)
    )


def pod(docs: list) -> dict:
    return find(docs, "Rollout")["spec"]["template"]["spec"]


def container(docs: list) -> dict:
    return pod(docs)["containers"][0]


def canary(docs: list) -> dict:
    return find(docs, "Rollout")["spec"]["strategy"]["canary"]


def drop_kind(kind: str, name: str | None = None):
    def change(docs: list) -> None:
        docs.remove(find(docs, kind, name))

    return change


def drop(path: list, key: str):
    def change(docs: list) -> None:
        node = find(docs, "Rollout")
        for step in path:
            node = node[step]
        del node[key]

    return change


def set_value(getter, key, value):
    def change(docs: list) -> None:
        getter(docs)[key] = value

    return change


def drop_template_reference(name: str):
    def change(docs: list) -> None:
        listed = canary(docs)["analysis"]["templates"]
        listed[:] = [t for t in listed if t["templateName"] != name]

    return change


def template_metrics(docs: list, name: str = "error-rate") -> list:
    return find(docs, "AnalysisTemplate", name)["spec"]["metrics"]


def drop_guard(docs: list) -> None:
    template_metrics(docs).pop(0)


def drop_inconclusive(docs: list) -> None:
    del template_metrics(docs)[0]["inconclusiveCondition"]


def other_query(docs: list) -> None:
    template_metrics(docs)[1]["provider"]["prometheus"]["query"] = "up"


def rename_rollout(docs: list) -> None:
    find(docs, "Rollout")["metadata"]["name"] = "billing-v2"


def drop_label(label: str):
    def change(docs: list) -> None:
        del find(docs, "Rollout")["metadata"]["labels"][label]

    return change


def blue_green(docs: list) -> None:
    spec = find(docs, "Rollout")["spec"]
    spec["strategy"] = {"blueGreen": {"activeService": "billing"}}


def command_without_sleep(docs: list) -> None:
    container(docs)["lifecycle"]["preStop"] = {"exec": {"command": ["true"]}}


def short_grace(docs: list) -> None:
    pod(docs)["terminationGracePeriodSeconds"] = 20


# Each case removes one rule from the good fixture: (rule named, change).
CASES = {
    "label": ("label", drop_label("vilna.io/team")),
    "rollout name": ("rollout name", rename_rollout),
    "canary strategy": ("rollout strategy", blue_green),
    "max unavailable": (
        "max unavailable",
        set_value(canary, "maxUnavailable", 1),
    ),
    "replicas": (
        "replicas",
        lambda docs: find(docs, "Rollout")["spec"].update(replicas=1),
    ),
    "pdb": ("pdb", drop_kind("PodDisruptionBudget")),
    "readiness": (
        "readiness probe",
        lambda docs: container(docs).pop("readinessProbe"),
    ),
    "startup": ("startup probe", lambda docs: container(docs).pop("startupProbe")),
    "prestop": ("prestop", lambda docs: container(docs).pop("lifecycle")),
    "prestop without sleep": ("prestop", command_without_sleep),
    "grace": ("grace period", short_grace),
    "grace missing": (
        "grace period",
        lambda docs: pod(docs).pop("terminationGracePeriodSeconds"),
    ),
    "topology spread": (
        "topology spread",
        lambda docs: pod(docs).pop("topologySpreadConstraints"),
    ),
    "hpa": ("hpa", drop_kind("HorizontalPodAutoscaler")),
    "servicemonitor": ("servicemonitor", drop_kind("ServiceMonitor")),
    "networkpolicy": ("networkpolicy", drop_kind("NetworkPolicy")),
    "template error-rate": (
        "analysis template",
        drop_kind("AnalysisTemplate", "error-rate"),
    ),
    "template latency-p95": (
        "analysis template",
        drop_kind("AnalysisTemplate", "latency-p95"),
    ),
    "template restarts": (
        "analysis template",
        drop_kind("AnalysisTemplate", "restarts"),
    ),
    "reference restarts": ("analysis template", drop_template_reference("restarts")),
    "no analysis block": ("analysis template", lambda d: canary(d).pop("analysis")),
    "minimum traffic": ("minimum traffic", drop_guard),
    "inconclusive condition": ("minimum traffic", drop_inconclusive),
    "template reads other rule": ("analysis template", other_query),
    "service label": (
        "label",
        lambda docs: find(docs, "Service")["metadata"].pop("labels"),
    ),
    "no containers": ("containers", lambda docs: pod(docs).update(containers=[])),
}


def lint(docs: list) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        text = "---\n".join(miniyaml.dumps(doc) for doc in docs)
        (Path(tmp) / "rendered.yaml").write_text(text, encoding="utf-8")
        code, out, _ = run_cli("lint-manifests", tmp)
    return code, out


class GoodFixtureTests(unittest.TestCase):
    def test_good_fixture_exits_zero(self):
        code, out, _ = run_cli("lint-manifests", str(GOOD))
        self.assertEqual((code, out), (0, "OK\n"))

    def test_other_workload_kinds_are_findings(self):
        for kind in ("Deployment", "StatefulSet", "DaemonSet"):
            with self.subTest(kind=kind):
                docs = copy.deepcopy(PRISTINE)
                docs.append(
                    {
                        "kind": kind,
                        "metadata": {"name": "extra"},
                        "spec": {"replicas": 1},
                    }
                )
                code, out = lint(docs)
                self.assertEqual(code, 1)
                self.assertIn(f"VIOLATION: workload: {kind} extra", out)

    def test_roundtrip_of_untouched_documents_passes(self):
        self.assertEqual(lint(copy.deepcopy(PRISTINE)), (0, "OK\n"))

    def test_sleep_action_and_shell_command_forms_pass(self):
        docs = copy.deepcopy(PRISTINE)
        container(docs)["lifecycle"]["preStop"] = {"sleep": {"seconds": 20}}
        self.assertEqual(lint(docs)[0], 0)
        container(docs)["lifecycle"]["preStop"] = {
            "exec": {"command": ["/bin/sh", "-c", "sleep 20"]}
        }
        self.assertEqual(lint(docs)[0], 0)


class RuleRemovedTests(unittest.TestCase):
    def test_every_rule_has_a_case(self):
        rules = {rule for rule, _ in CASES.values()}
        expected = {
            "label",
            "rollout name",
            "rollout strategy",
            "max unavailable",
            "replicas",
            "pdb",
            "readiness probe",
            "startup probe",
            "prestop",
            "grace period",
            "topology spread",
            "hpa",
            "servicemonitor",
            "networkpolicy",
            "analysis template",
            "minimum traffic",
            "containers",
        }
        self.assertEqual(rules, expected)

    def test_each_removed_rule_exits_one_and_names_the_rule(self):
        for case, (rule, change) in CASES.items():
            with self.subTest(case=case):
                docs = copy.deepcopy(PRISTINE)
                change(docs)
                code, out = lint(docs)
                self.assertEqual(code, 1)
                self.assertIn(f"VIOLATION: {rule}:", out)

    def test_each_case_changes_the_outcome_alone(self):
        for case in ("pdb", "hpa", "grace", "readiness", "minimum traffic"):
            with self.subTest(case=case):
                docs = copy.deepcopy(PRISTINE)
                CASES[case][1](docs)
                _, out = lint(docs)
                self.assertEqual(len(out.splitlines()), 1)

    def test_grace_equal_to_drain_fails(self):
        docs = copy.deepcopy(PRISTINE)
        pod(docs)["terminationGracePeriodSeconds"] = 20
        self.assertIn("grace period", lint(docs)[1])

    def test_replicas_must_be_an_integer(self):
        docs = copy.deepcopy(PRISTINE)
        find(docs, "Rollout")["spec"]["replicas"] = True
        self.assertIn("replicas", lint(docs)[1])

    def test_max_unavailable_false_is_not_zero(self):
        docs = copy.deepcopy(PRISTINE)
        canary(docs)["maxUnavailable"] = False
        self.assertIn("max unavailable", lint(docs)[1])

    def test_spread_with_wrong_key_or_policy_fails(self):
        for key, value in (
            ("topologyKey", "topology.kubernetes.io/zone"),
            ("whenUnsatisfiable", "DoNotSchedule"),
        ):
            with self.subTest(key=key):
                docs = copy.deepcopy(PRISTINE)
                pod(docs)["topologySpreadConstraints"][0][key] = value
                self.assertIn("topology spread", lint(docs)[1])

    def test_companion_named_otherwise_fails(self):
        docs = copy.deepcopy(PRISTINE)
        find(docs, "PodDisruptionBudget")["metadata"]["name"] = "other"
        self.assertIn("pdb", lint(docs)[1])

    def test_malformed_shapes_fail_without_crashing(self):
        docs = copy.deepcopy(PRISTINE)
        rollout = find(docs, "Rollout")
        rollout["spec"]["template"]["spec"] = "text"
        rollout["metadata"]["labels"] = "text"
        find(docs, "AnalysisTemplate", "restarts")["spec"]["metrics"] = "text"
        canary_value = rollout["spec"]["strategy"]["canary"]
        canary_value["analysis"] = {"templates": ["text", {"templateName": "x"}]}
        code, out = lint(docs)
        self.assertEqual(code, 1)
        for rule in ("label", "containers", "grace period", "minimum traffic"):
            self.assertIn(f"VIOLATION: {rule}:", out)

    def test_container_that_is_not_a_mapping_fails(self):
        docs = copy.deepcopy(PRISTINE)
        pod(docs)["containers"] = ["text"]
        self.assertIn("readiness probe", lint(docs)[1])

    def test_template_without_metric_list_fails(self):
        docs = copy.deepcopy(PRISTINE)
        del find(docs, "AnalysisTemplate", "latency-p95")["spec"]["metrics"]
        self.assertIn("minimum traffic", lint(docs)[1])

    def test_resource_without_a_name_is_ignored_by_the_index(self):
        docs = copy.deepcopy(PRISTINE)
        docs.append({"kind": "ConfigMap"})
        self.assertEqual(lint(docs)[0], 0)

    def test_no_rollout_fails(self):
        docs = [d for d in PRISTINE if d["kind"] != "Rollout"]
        code, out = lint(docs)
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: rollout:", out)

    def test_two_rollouts_are_each_checked(self):
        docs = copy.deepcopy(PRISTINE)
        second = copy.deepcopy(find(docs, "Rollout"))
        second["metadata"]["name"] = "ledger"
        second["metadata"]["labels"]["app.kubernetes.io/name"] = "ledger"
        docs.append(second)
        code, out = lint(docs)
        self.assertEqual(code, 1)
        self.assertIn("ledger: no PodDisruptionBudget named ledger", out)

    def test_rollout_without_name_label_uses_its_name_for_companions(self):
        docs = copy.deepcopy(PRISTINE)
        del find(docs, "Rollout")["metadata"]["labels"]["app.kubernetes.io/name"]
        code, out = lint(docs)
        self.assertEqual(code, 1)
        self.assertNotIn("no PodDisruptionBudget", out)
        self.assertIn("VIOLATION: label:", out)


class UnsupportedInputTests(unittest.TestCase):
    def test_anchor_is_not_run_and_exits_one(self):
        code, out, _ = run_cli("lint-manifests", str(ANCHOR))
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("not run (unsupported input): "))
        self.assertNotIn("OK", out)

    def write_and_lint(self, name: str, data: bytes) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / name).write_bytes(data)
            code, out, _ = run_cli("lint-manifests", tmp)
        return code, out

    def test_document_that_is_not_a_resource_is_not_run(self):
        for text in (b"- a\n- b\n", b"name: x\n", b"kind: 3\n"):
            with self.subTest(text=text):
                code, out = self.write_and_lint("x.yaml", text)
                self.assertEqual(code, 1)
                self.assertIn("not run (unsupported input)", out)

    def test_undecodable_file_is_not_run(self):
        code, out = self.write_and_lint("x.yml", b"\xff\xfe")
        self.assertEqual(code, 1)
        self.assertIn("not run (unsupported input)", out)

    def test_other_suffixes_and_subdirectories(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "notes.txt").write_text("&anchor", encoding="utf-8")
            (root / "sub").mkdir()
            for path in GOOD.glob("*.yaml"):
                (root / "sub" / path.name).write_text(
                    path.read_text(encoding="utf-8"), encoding="utf-8"
                )
            code, out, _ = run_cli("lint-manifests", tmp)
        self.assertEqual((code, out), (0, "OK\n"))

    def test_missing_directory_exits_two(self):
        code, _, err = run_cli("lint-manifests", str(GOOD / "absent"))
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_env_option_is_gone(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run_cli("lint-manifests", str(GOOD), "--env", "staging")


if __name__ == "__main__":
    unittest.main()
