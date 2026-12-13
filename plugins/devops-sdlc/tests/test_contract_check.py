"""Tests of the platform contract validator and manifest lint (Stories 2.1-2.4)."""

from __future__ import annotations

import contextlib
import copy
import errno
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
CATALOG = PLUGIN / "contract" / "component-catalog.yml"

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


def drop_main_failure(docs: list) -> None:
    del template_metrics(docs)[1]["failureCondition"]


def drop_main_success(docs: list) -> None:
    del template_metrics(docs)[1]["successCondition"]


def drop_failure_condition(docs: list) -> None:
    del template_metrics(docs)[0]["failureCondition"]


def old_style_inconclusive(docs: list) -> None:
    guard = template_metrics(docs)[0]
    del guard["successCondition"], guard["failureCondition"]
    guard["inconclusiveCondition"] = "result[0] < 1"


def share_main_metric_name(docs: list) -> None:
    template_metrics(docs, "restarts")[1]["name"] = "error-rate"


def share_guard_name(docs: list) -> None:
    for name in ("error-rate", "latency-p95", "restarts"):
        template_metrics(docs, name)[0]["name"] = "min-traffic"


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
    "failure condition missing": ("minimum traffic", drop_failure_condition),
    "main metric without failureCondition": ("analysis template", drop_main_failure),
    "main metric without successCondition": ("analysis template", drop_main_success),
    "inconclusiveCondition only": ("minimum traffic", old_style_inconclusive),
    "metric name shared by two templates": (
        "analysis metric names",
        share_main_metric_name,
    ),
    "guard name shared by all templates": (
        "analysis metric names",
        share_guard_name,
    ),
    "template reads other rule": ("analysis template", other_query),
    "service label": (
        "label",
        lambda docs: find(docs, "Service")["metadata"].pop("labels"),
    ),
    "no containers": ("containers", lambda docs: pod(docs).update(containers=[])),
}


def without_components(out: str) -> str:
    """Drop the COMPONENT lines that lint-deploy-diff prints before its verdict."""
    return "".join(
        line
        for line in out.splitlines(keepends=True)
        if not line.startswith("COMPONENT:")
    )


def lint(docs: list) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        text = "---\n".join(miniyaml.dumps(doc) for doc in docs)
        (Path(tmp) / "rendered.yaml").write_text(text, encoding="utf-8")
        code, out, _ = run_cli("lint-manifests", tmp, "--env", "test")
    return code, out


class GoodFixtureTests(unittest.TestCase):
    def test_good_fixture_exits_zero(self):
        code, out, _ = run_cli("lint-manifests", str(GOOD), "--env", "test")
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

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
                self.assertIn(
                    f"VIOLATION: workload: {kind} 'extra' must be an Argo Rollout", out
                )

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
            "analysis metric names",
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

    def test_a_template_name_that_is_not_text_is_a_finding_not_a_crash(self):
        for bad in (["error-rate"], {"a": 1}, None, 5):
            docs = copy.deepcopy(PRISTINE)
            listed = canary(docs)["analysis"]["templates"]
            listed.append({"templateName": bad})
            with self.subTest(bad=bad):
                code, out = lint(docs)
                self.assertEqual(code, 0, out)
            listed[:] = [{"templateName": bad}]
            with self.subTest(only=bad):
                code, out = lint(docs)
                self.assertEqual(code, 1)
                self.assertIn("does not reference error-rate", out)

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
        self.assertIn("no PodDisruptionBudget named 'ledger' for that service", out)

    def test_rollout_without_name_label_uses_its_name_for_companions(self):
        docs = copy.deepcopy(PRISTINE)
        del find(docs, "Rollout")["metadata"]["labels"]["app.kubernetes.io/name"]
        code, out = lint(docs)
        self.assertEqual(code, 1)
        self.assertNotIn("no PodDisruptionBudget", out)
        self.assertIn("VIOLATION: label:", out)


class UnsupportedInputTests(unittest.TestCase):
    def test_anchor_is_not_run_and_exits_one(self):
        code, out, _ = run_cli("lint-manifests", str(ANCHOR), "--env", "test")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("not run (unsupported input): "))
        self.assertNotIn("OK", out)

    def write_and_lint(self, name: str, data: bytes) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / name).write_bytes(data)
            code, out, _ = run_cli("lint-manifests", tmp, "--env", "test")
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
            code, out, _ = run_cli("lint-manifests", tmp, "--env", "test")
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

    def test_missing_directory_exits_two(self):
        code, _, err = run_cli("lint-manifests", str(GOOD / "absent"), "--env", "test")
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_env_option_rejects_an_unknown_environment(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run_cli("lint-manifests", str(GOOD), "--env", "staging")


# --- Story 2.3 -------------------------------------------------------------------

DIFFS = PLUGIN / "tests" / "fixtures" / "diffs"
BODY = DIFFS / "body.txt"
GOOD_IMAGE = "ghcr.io/vilnacrm/billing@sha256:" + "0" * 64


def lint_env(docs: list, env: str, profile: str | None = None) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        text = "---\n".join(miniyaml.dumps(doc) for doc in docs)
        (Path(tmp) / "rendered.yaml").write_text(text, encoding="utf-8")
        extra = ("--profile", profile) if profile else ()
        code, out, _ = run_cli("lint-manifests", tmp, "--env", env, *extra)
    return code, out


def with_image(image: str):
    def change(docs: list) -> None:
        container(docs)["image"] = image

    return change


def add_resource(resource: dict):
    def change(docs: list) -> None:
        docs.append(resource)

    return change


def opaque_kind(labels: dict | None = None, **fields) -> dict:
    metadata: dict = {"name": "db"}
    if labels is not None:
        metadata["labels"] = labels
    return {"apiVersion": "v1", "kind": "Secret", "metadata": metadata, **fields}


def mutated(change) -> list:
    docs = copy.deepcopy(PRISTINE)
    change(docs)
    return docs


class ImageRuleTests(unittest.TestCase):
    def assert_blocked(self, change, env: str, rule: str):
        code, out = lint_env(mutated(change), env)
        self.assertEqual(code, 1)
        self.assertIn(f"VIOLATION: {rule}:", out)

    def test_digest_pinned_ghcr_image_passes_everywhere(self):
        for env in ("local", "test", "prod"):
            with self.subTest(env=env):
                self.assertEqual(lint_env(PRISTINE, env), (0, "OK\n"))

    def test_registry_other_than_ghcr_is_blocked_in_test_and_prod(self):
        other = "docker.io/library/nginx@sha256:" + "1" * 64
        for env in ("test", "prod"):
            self.assert_blocked(with_image(other), env, "image registry")
        self.assert_blocked(with_image("nginx"), "test", "image registry")

    def test_image_by_tag_only_is_blocked_in_test_and_prod(self):
        for env in ("test", "prod"):
            self.assert_blocked(
                with_image("ghcr.io/vilnacrm/billing:1.2"), env, "image digest"
            )

    def test_short_digest_is_not_a_digest(self):
        self.assert_blocked(
            with_image("ghcr.io/vilnacrm/billing@sha256:abc"), "prod", "image digest"
        )

    def test_local_registry_image_by_tag_passes_only_in_local(self):
        image = "k3d-registry.localhost:5000/billing:dev"
        self.assertEqual(lint_env(mutated(with_image(image)), "local"), (0, "OK\n"))
        for env in ("test", "prod"):
            self.assert_blocked(with_image(image), env, "image registry")

    def test_local_still_blocks_unlisted_registries_and_ghcr_tags(self):
        self.assert_blocked(
            with_image("quay.io/x/y@sha256:" + "2" * 64), "local", "image registry"
        )
        self.assert_blocked(
            with_image("ghcr.io/vilnacrm/billing:1"), "local", "image digest"
        )

    def test_init_containers_and_odd_shapes_are_checked(self):
        def init(docs: list) -> None:
            pod(docs)["initContainers"] = [
                {"name": "wait", "image": "busybox"},
                {"name": "bare"},
                "text",
            ]
            pod(docs)["ephemeralContainers"] = [
                {"name": "debug", "image": "busybox:latest"}
            ]
            pod(docs)["extra"] = [[{"containers": "no"}], 3]

        code, out = lint_env(mutated(init), "test")
        self.assertEqual(code, 1)
        self.assertEqual(out.count("VIOLATION: image registry:"), 4)

    def test_profile_local_registry_pattern_replaces_the_default(self):
        image = "localhost:5001/billing:dev"
        docs = mutated(with_image(image))
        self.assertEqual(lint_env(docs, "local")[0], 1)
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile.yml"
            profile.write_text(
                'images:\n  local_registry_pattern: "localhost:*/*"\n', encoding="utf-8"
            )
            code, out = lint_env(docs, "local", str(profile))
            self.assertEqual((code, without_components(out)), (0, "OK\n"))
            profile.write_text("images: {}\n", encoding="utf-8")
            self.assertEqual(lint_env(docs, "local", str(profile))[0], 1)
            profile.write_text(
                "images: {local_registry_pattern: 3}\n", encoding="utf-8"
            )
            self.assertEqual(lint_env(docs, "local", str(profile))[0], 2)
            self.assertEqual(lint_env(docs, "local", str(Path(tmp) / "none"))[0], 2)

    def test_profile_pattern_must_be_a_local_registry(self):
        docs = mutated(with_image("evil.example/billing:dev"))
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile.yml"
            for pattern in ("*", "evil.example/*", "localhost.evil.example/*"):
                profile.write_text(
                    f'images:\n  local_registry_pattern: "{pattern}"\n',
                    encoding="utf-8",
                )
                self.assertEqual(lint_env(docs, "local", str(profile))[0], 2, pattern)

    def test_local_pattern_star_does_not_cross_the_host_slash(self):
        match = contract_check._local_image
        self.assertTrue(
            match("k3d-registry.localhost:5000/a/b:1", "k3d-registry.localhost:*/*")
        )
        self.assertFalse(
            match("k3d-registry.localhost:5000", "k3d-registry.localhost:*/*")
        )
        self.assertFalse(match("localhost:5000/x", "localhost*"))
        self.assertFalse(match("localhost.evil/x/y", "localhost:*/*"))
        self.assertFalse(
            match("k3d-registry.localhost:x.evil.com/img", "k3d-registry.localhost:*/*")
        )
        self.assertTrue(
            match("k3d-registry.localhost:/img", "k3d-registry.localhost:*/*")
        )

    def test_image_finding_names_the_resource(self):
        _, out = lint_env(mutated(with_image("nginx")), "test")
        self.assertIn("(in Rollout 'billing')", out)


class SecretRuleTests(unittest.TestCase):
    def blocked(self, resource: dict, env: str) -> bool:
        code, out = lint_env(mutated(add_resource(resource)), env)
        return code == 1 and "VIOLATION: secret:" in out

    def test_secret_with_data_is_blocked_in_test_and_prod(self):
        for env in ("test", "prod"):
            self.assertTrue(self.blocked(opaque_kind(data={"k": "dg=="}), env))
            self.assertTrue(self.blocked(opaque_kind(stringData={"k": "v"}), env))

    def test_labelled_dev_secret_passes_only_in_local(self):
        label = {"vilna.io/dev-secret": "true"}
        resource = opaque_kind(labels=label, data={"k": "dg=="})
        self.assertEqual(
            lint_env(mutated(add_resource(resource)), "local"), (0, "OK\n")
        )
        for env in ("test", "prod"):
            self.assertTrue(self.blocked(resource, env))

    def test_unlabelled_or_falsely_labelled_secret_fails_in_local(self):
        self.assertTrue(self.blocked(opaque_kind(data={"k": "dg=="}), "local"))
        wrong = opaque_kind(labels={"vilna.io/dev-secret": "false"}, data={"k": "x"})
        self.assertTrue(self.blocked(wrong, "local"))

    def test_sealed_secret_and_empty_secret_pass(self):
        sealed = {
            "apiVersion": "bitnami.com/v1alpha1",
            "kind": "SealedSecret",
            "metadata": {"name": "db"},
            "spec": {"encryptedData": {"k": "AgB"}},
        }
        for env in ("local", "test", "prod"):
            self.assertEqual(lint_env(mutated(add_resource(sealed)), env), (0, "OK\n"))
        for empty in (opaque_kind(), opaque_kind(data={})):
            self.assertEqual(
                lint_env(mutated(add_resource(empty)), "test"), (0, "OK\n")
            )


class PolicyKindTests(unittest.TestCase):
    def test_kyverno_kinds_are_blocked_in_every_environment(self):
        for version, kind in (
            ("kyverno.io/v1", "ClusterPolicy"),
            ("policies.kyverno.io/v1alpha1", "ValidatingPolicy"),
            ("wgpolicyk8s.kyverno.io/v1", "Policy"),
        ):
            resource = {"apiVersion": version, "kind": kind, "metadata": {"name": "p"}}
            for env in ("local", "test", "prod"):
                with self.subTest(version=version, env=env):
                    code, out = lint_env(mutated(add_resource(resource)), env)
                    self.assertEqual(code, 1)
                    self.assertIn("VIOLATION: policy kind:", out)

    def test_other_policy_kinds_and_missing_api_version_pass(self):
        for resource in (
            {
                "apiVersion": "admissionregistration.k8s.io/v1",
                "kind": "ValidatingAdmissionPolicy",
                "metadata": {"name": "p"},
            },
            {"kind": "ConfigMap", "metadata": {"name": "c"}},
            {"apiVersion": 3, "kind": "ConfigMap", "metadata": {"name": "c"}},
        ):
            self.assertEqual(
                lint_env(mutated(add_resource(resource)), "test"), (0, "OK\n")
            )


class ReleaseFileTests(unittest.TestCase):
    def test_release_file_inside_a_render_set_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in GOOD.glob("*.yaml"):
                (root / path.name).write_text(
                    path.read_text(encoding="utf-8"), encoding="utf-8"
                )
            (root / "sub").mkdir()
            (root / "sub" / "release.yaml").write_text(
                "kind: ConfigMap\n", encoding="utf-8"
            )
            code, out, _ = run_cli("lint-manifests", tmp, "--env", "test")
        self.assertEqual(code, 1)
        self.assertIn(
            "VIOLATION: release file: 'sub/release.yaml' is an App-owned release file",
            out,
        )

    def test_findings_without_a_rollout_keep_the_supply_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "s.yaml").write_text(
                miniyaml.dumps(opaque_kind(data={"k": "v"})), encoding="utf-8"
            )
            code, out, _ = run_cli("lint-manifests", tmp, "--env", "test")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: secret:", out)
        self.assertIn("VIOLATION: rollout:", out)


class FindingOutputTests(unittest.TestCase):
    def test_an_opaque_data_finding_names_the_resource_and_never_prints_a_value(self):
        samples = ("c2FtcGxlLXZhbHVl", "sample-plain-value")
        resource = opaque_kind(
            data={"first": samples[0]}, stringData={"second": samples[1]}
        )
        code, out = lint([resource])
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: secret: Secret ", out)
        for value in samples:
            self.assertNotIn(value, out)

    def test_names_that_end_in_a_secret_word_are_printed_unchanged(self):
        # redact() masks "<secret word>: value"; no finding may put ": " after a name.
        def rename(docs):
            find(docs, "Rollout")["metadata"]["name"] = "api-key"
            docs.append(opaque_kind(data={"k": "v"}))
            docs[-1]["metadata"]["name"] = "db-password"
            docs.append(
                {
                    "apiVersion": "v1",
                    "kind": "Deployment",
                    "metadata": {"name": "token"},
                }
            )

        _, out = lint_env(mutated(rename), "test")
        lines = out.splitlines()
        for line in (
            "VIOLATION: secret: Secret 'db-password' carries Secret data in the test"
            " render set",
            "VIOLATION: workload: Deployment 'token' must be an Argo Rollout",
            "VIOLATION: rollout name: Rollout 'api-key' has a name that differs from"
            " service 'billing'",
        ):
            self.assertIn(line, lines)
        self.assertNotIn("REDACTED", out)

    def test_a_rollout_named_api_key_keeps_its_rule_lines(self):
        def rename(docs):
            find(docs, "Rollout")["metadata"]["name"] = "api-key"
            del canary(docs)["maxUnavailable"]

        _, out = lint_env(mutated(rename), "test")
        self.assertIn(
            "VIOLATION: max unavailable: Rollout 'api-key' has maxUnavailable None,"
            " not 0",
            out.splitlines(),
        )
        self.assertNotIn("REDACTED", out)

    def test_findings_pass_through_the_redaction_before_printing(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            unittest.mock.patch.object(
                contract_check, "redact", return_value="MASKED"
            ) as masked,
        ):
            (Path(tmp) / "s.yaml").write_text(
                miniyaml.dumps(opaque_kind(data={"k": "v"})), encoding="utf-8"
            )
            code, out, _ = run_cli("lint-manifests", tmp, "--env", "test")
        self.assertEqual(code, 1)
        self.assertEqual(set(out.splitlines()), {"MASKED"})
        self.assertTrue(masked.called)


class EnvOptionTests(unittest.TestCase):
    def exit_code(self, *arguments: str) -> int:
        with (
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as raised,
        ):
            run_cli(*arguments)
        return raised.exception.code

    def test_call_without_env_exits_two(self):
        self.assertEqual(self.exit_code("lint-manifests", str(GOOD)), 2)

    def test_compare_alone_needs_no_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dirs = [write_set(root, n) for n in ("local", "test", "prod")]
            code, out, _ = run_cli("lint-manifests", "--compare", *dirs)
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

    def test_call_without_directory_or_compare_exits_two(self):
        self.assertEqual(self.exit_code("lint-manifests", "--env", "test"), 2)


def write_set(root: Path, name: str, change=None) -> str:
    docs = copy.deepcopy(PRISTINE)
    if change:
        change(docs)
    folder = root / name
    folder.mkdir()
    text = "---\n".join(miniyaml.dumps(doc) for doc in docs)
    (folder / "rendered.yaml").write_text(text, encoding="utf-8")
    return str(folder)


def annotate(**notes):
    def change(docs: list) -> None:
        find(docs, "Rollout")["metadata"]["annotations"].update(notes)

    return change


def set_image(image: str):
    def change(docs: list) -> None:
        container(docs)["image"] = image

    return change


class ChartParityTests(unittest.TestCase):
    def compare(self, local=None, test=None, prod=None) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dirs = [
                write_set(root, n, c)
                for n, c in (("local", local), ("test", test), ("prod", prod))
            ]
            code, out, _ = run_cli(
                "lint-manifests", "--env", "test", "--compare", *dirs
            )
        return code, out

    def test_identical_chart_passes_even_when_the_local_image_digest_differs(self):
        local = set_image("ghcr.io/vilnacrm/billing@sha256:" + "9" * 64)
        self.assertEqual(self.compare(local=local), (0, "OK\n"))

    def test_local_only_chart_fork_names_local(self):
        local = annotate(**{"vilna.io/chart-ref": "oci://ghcr.io/vilnacrm/charts/fork"})
        code, out = self.compare(local=local)
        self.assertEqual(code, 1)
        self.assertIn(
            "VIOLATION: chart parity: local: chart oci://ghcr.io/vilnacrm/charts/fork",
            out,
        )
        self.assertNotIn("parity: prod", out)

    def test_no_readable_chart_gives_no_parity_comparison(self):
        self.assertEqual(contract_check.compare_charts({}), [])

    def test_odd_one_out_test_set_is_named_not_local_and_prod(self):
        test = annotate(**{"vilna.io/chart-digest": "sha256:" + "2" * 64})
        code, out = self.compare(test=test)
        self.assertEqual(code, 1)
        self.assertIn("chart parity: test: chart", out)
        self.assertIn("differs from local", out)
        self.assertNotIn("parity: local", out)
        self.assertNotIn("parity: prod", out)

    def test_three_different_charts_keep_test_as_the_baseline(self):
        local = annotate(**{"vilna.io/chart-digest": "sha256:" + "2" * 64})
        prod = annotate(**{"vilna.io/chart-digest": "sha256:" + "3" * 64})
        code, out = self.compare(local=local, prod=prod)
        self.assertEqual(code, 1)
        self.assertIn("chart parity: local:", out)
        self.assertIn("chart parity: prod:", out)
        self.assertIn("differs from test", out)
        self.assertNotIn("parity: test", out)

    def test_different_chart_digest_names_prod(self):
        prod = annotate(**{"vilna.io/chart-digest": "sha256:" + "2" * 64})
        code, out = self.compare(prod=prod)
        self.assertEqual(code, 1)
        self.assertIn("chart parity: prod:", out)
        self.assertNotIn("parity: local", out)

    def test_missing_annotations_and_two_charts_in_one_set_fail(self):
        def strip(docs: list) -> None:
            del find(docs, "Rollout")["metadata"]["annotations"]

        def second(docs: list) -> None:
            docs.append(
                {
                    "kind": "ConfigMap",
                    "metadata": {
                        "name": "c",
                        "annotations": {
                            "vilna.io/chart-ref": "x",
                            "vilna.io/chart-digest": "y",
                        },
                    },
                }
            )

        code, out = self.compare(test=strip, prod=second)
        self.assertEqual(code, 1)
        self.assertIn("chart parity: test: need one chart", out)
        self.assertIn("chart parity: prod: need one chart", out)
        self.assertNotIn("differs", out)

    def test_half_an_annotation_pair_fails(self):
        def half(docs: list) -> None:
            del find(docs, "Rollout")["metadata"]["annotations"][
                "vilna.io/chart-digest"
            ]

        code, out = self.compare(local=half)
        self.assertEqual(code, 1)
        self.assertIn("chart parity: local: need one chart", out)

    def test_compare_with_a_directory_runs_both_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dirs = [write_set(root, n) for n in ("local", "test", "prod")]
            code, out, _ = run_cli(
                "lint-manifests", str(GOOD), "--env", "prod", "--compare", *dirs
            )
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

    def test_unreadable_set_is_not_run_and_missing_set_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dirs = [write_set(root, n) for n in ("local", "test")]
            code, out, _ = run_cli(
                "lint-manifests", "--env", "test", "--compare", *dirs, str(ANCHOR)
            )
            self.assertEqual(code, 1)
            self.assertIn(NOT_RUN, out)
            code, _, err = run_cli(
                "lint-manifests",
                "--env",
                "test",
                "--compare",
                *dirs,
                str(root / "none"),
            )
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)


NOT_RUN = "not run (unsupported input)"


def run_cli_flag_files(path: Path) -> tuple[int, str, str]:
    import flag_files

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = flag_files.main(["kill-shape", str(path), "--env", "test"])
    return code, out.getvalue(), err.getvalue()


def deploy(name: str, opener: str, body: Path = BODY) -> tuple[int, str, str]:
    code, out, err = run_cli(
        "lint-deploy-diff", str(DIFFS / name), "--opener", opener, "--body", str(body)
    )
    return code, without_components(out), err


TEST_FLAGS_HEADER = "diff --git a/deploy/flags/test.yaml b/deploy/flags/test.yaml\n"


class DeployDiffTests(unittest.TestCase):
    def assert_refused(self, name: str, opener: str, rule: str):
        code, out, _ = deploy(name, opener)
        self.assertEqual(code, 1)
        self.assertIn(f"VIOLATION: {rule}:", out)

    def test_agent_diff_touching_the_release_file_is_refused(self):
        self.assert_refused("agent-release.diff", "agent", "release file is App-owned")

    def test_agent_diff_touching_the_prod_ref_is_refused(self):
        self.assert_refused("agent-ref.diff", "agent", "release file is App-owned")

    def test_agent_values_and_flag_diff_passes(self):
        self.assertEqual(deploy("agent-values.diff", "agent")[:2], (0, "OK\n"))

    def test_app_release_only_diff_passes(self):
        self.assertEqual(deploy("app-release.diff", "app")[:2], (0, "OK\n"))

    def test_app_kill_and_ref_diff_passes(self):
        self.assertEqual(deploy("app-kill.diff", "app")[:2], (0, "OK\n"))

    def test_scalar_off_flag_agrees_between_lint_and_kill_shape(self):
        post = "a.b: off\n"
        diff = "@@ -1 +1 @@\n-a.b: on\n+a.b: off\n"
        findings = contract_check.lint_deploy_diff(
            (TEST_FLAGS_HEADER + diff).splitlines(), "app", head=None
        )
        self.assertEqual(findings, [])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.yaml"
            path.write_text(post, encoding="utf-8")
            code, out, _ = run_cli_flag_files(path)
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

    def deploy_with_head(self, name: str, post: str) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            flags = Path(tmp) / "deploy" / "flags"
            flags.mkdir(parents=True)
            (flags / "prod.yaml").write_text(post, encoding="utf-8")
            return run_cli(
                "lint-deploy-diff",
                str(DIFFS / name),
                "--opener",
                "app",
                "--body",
                str(BODY),
                "--head",
                tmp,
            )

    def test_app_kill_of_a_flag_mapping_passes_with_the_head(self):
        post = (
            "billing.new-invoice-view:\n  variations: {on: true, off: false}\n"
            "  defaultRule: {variation: off, percentage: {on: 0, off: 100}}\n"
        )
        code, out, _ = self.deploy_with_head("app-kill-mapping.diff", post)
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

    def test_app_kill_beside_a_live_scalar_flag_in_the_context_passes(self):
        diff = "@@ -1,2 +1,2 @@\n a.live: on\n-a.b: on\n+a.b: off\n"
        findings = contract_check.lint_deploy_diff(
            (TEST_FLAGS_HEADER + diff).splitlines(), "app"
        )
        self.assertEqual(findings, [])

    def test_app_kill_still_refuses_a_live_changed_flag_beside_context(self):
        diff = "@@ -1,2 +1,2 @@\n a.live: on\n-a.b: off\n+a.b: on\n"
        findings = contract_check.lint_deploy_diff(
            (TEST_FLAGS_HEADER + diff).splitlines(), "app"
        )
        self.assertEqual(findings[0][0], "app shape")
        self.assertIn("a.b", findings[0][1])
        self.assertNotIn("a.live", findings[0][1])

    def test_app_hunk_that_only_removes_a_flag_needs_the_head(self):
        diff = "@@ -1,2 +1 @@\n a.live: off\n-a.b: on\n"
        findings = contract_check.lint_deploy_diff(
            (TEST_FLAGS_HEADER + diff).splitlines(), "app"
        )
        self.assertIn("cannot tell which flag", findings[0][1])

    def test_app_hunk_of_a_flag_with_a_body_needs_the_head(self):
        for name in ("app-kill-mapping.diff", "app-percentage-raise.diff"):
            code, out, _ = deploy(name, "app")
            self.assertEqual(code, 1)
            self.assertIn("cannot tell which flag changes; pass --head", out)

    def test_app_truncated_hunk_changing_only_the_default_rule_is_refused(self):
        text = (
            TEST_FLAGS_HEADER
            + "@@ -1,4 +1,4 @@\n a.b:\n-  defaultRule: {variation: on}\n"
            + "+  defaultRule: {variation: off}\n"
            + "   variations: {on: true, off: false}\n   codeDefault: false\n"
        )
        findings = contract_check.lint_deploy_diff(text.splitlines(), "app")
        self.assertEqual(findings[0][0], "app shape")
        self.assertIn("cannot tell which flag", findings[0][1])

    def test_app_diff_raising_a_percentage_is_refused(self):
        post = (
            "billing.new-invoice-view:\n  variations: {on: true, off: false}\n"
            "  defaultRule: {variation: off, percentage: {on: 100, off: 0}}\n"
        )
        code, out, _ = self.deploy_with_head("app-percentage-raise.diff", post)
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: app shape: deploy/flags/prod.yaml: billing", out)
        self.assertIn("gives on 100 percent", out)

    def test_app_hunk_inside_a_flag_cannot_be_judged_without_the_head(self):
        self.assert_refused("app-partial-hunk.diff", "app", "app shape")

    def test_app_hunk_without_a_changed_flag_line_cannot_be_judged(self):
        head = TEST_FLAGS_HEADER
        for hunk in ("@@ -1 +1 @@\n", "@@ -1 +1 @@\n+\n", "@@ -1 +1 @@\n a.b: off\n"):
            findings = contract_check.lint_deploy_diff(
                (head + hunk).splitlines(), "app"
            )
            self.assertIn("cannot tell which flag", findings[0][1])

    def test_app_diff_of_a_flag_file_that_does_not_parse_is_refused(self):
        text = TEST_FLAGS_HEADER + "@@ -1 +1 @@\n+a.b: [\n"
        findings = contract_check.lint_deploy_diff(text.splitlines(), "app")
        self.assertIn("cannot read the flag file", findings[0][1])

    def test_app_hunk_that_is_not_a_mapping_cannot_be_judged(self):
        text = TEST_FLAGS_HEADER + "@@ -1 +1 @@\n+- a\n"
        findings = contract_check.lint_deploy_diff(text.splitlines(), "app")
        self.assertIn("cannot tell which flag", findings[0][1])

    def test_app_hunk_of_a_plain_scalar_cannot_be_judged(self):
        text = TEST_FLAGS_HEADER + "@@ -1 +1 @@\n+just text\n"
        findings = contract_check.lint_deploy_diff(text.splitlines(), "app")
        self.assertIn("cannot tell which flag", findings[0][1])

    def test_app_diff_with_the_head_judges_the_whole_flag(self):
        head = (
            "billing.a:\n  variations: {on: true, off: false}\n"
            "  defaultRule: {variation: off, percentage: {on: 100, off: 0}}\n"
            "billing.b:\n  defaultRule: {variation: off}\n"
        )

        def diff(line: int) -> str:
            return (
                "diff --git a/deploy/flags/prod.yaml b/deploy/flags/prod.yaml\n"
                f"@@ -{line} +{line} @@\n-x\n+y\n"
            )

        with tempfile.TemporaryDirectory() as tmp:
            flags = Path(tmp) / "deploy" / "flags"
            flags.mkdir(parents=True)
            (flags / "prod.yaml").write_text(head, encoding="utf-8")
            for line, expected in ((3, "app shape"), (5, None)):
                found = contract_check.lint_deploy_diff(
                    diff(line).splitlines(), "app", tmp
                )
                self.assertEqual(found[0][0] if found else None, expected)
            (flags / "prod.yaml").write_text("  orphan: 1\n" + head, encoding="utf-8")
            found = contract_check.lint_deploy_diff(diff(1).splitlines(), "app", tmp)
            self.assertIn("cannot tell which flag", found[0][1])
            (flags / "prod.yaml").unlink()
            found = contract_check.lint_deploy_diff(diff(1).splitlines(), "app", tmp)
            self.assertIn("cannot read the flag file", found[0][1])

    def test_app_diff_with_another_file_is_refused_naming_it(self):
        code, out, _ = deploy("app-other.diff", "app")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: app shape: src/main.rs", out)
        self.assertEqual(out.count("app shape"), 1)

    def test_app_diff_of_agent_values_is_refused(self):
        self.assert_refused("agent-values.diff", "app", "app shape")

    def test_empty_app_diff_is_refused_and_empty_agent_diff_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty.diff"
            empty.write_text("", encoding="utf-8")
            args = ("--body", str(BODY))
            code, out, _ = run_cli(
                "lint-deploy-diff", str(empty), "--opener", "app", *args
            )
            self.assertEqual((code, "app shape" in out), (1, True))
            code, out, _ = run_cli(
                "lint-deploy-diff", str(empty), "--opener", "agent", *args
            )
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

    def test_two_add_on_pins_are_refused_naming_both(self):
        code, out, _ = deploy("agent-two-pins.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: staging order:", out)
        self.assertIn("argo-rollouts, cert-manager", out)

    def test_list_form_versions_file_with_two_bumps_is_refused(self):
        code, out, _ = deploy("agent-list-two-bumps.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: staging order:", out)
        self.assertIn("sequence entries", out)

    def test_list_form_versions_file_is_refused_even_for_one_bump(self):
        code, out, _ = deploy("agent-list-one-bump.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("sequence entries", out)

    def test_a_pin_field_without_an_add_on_is_refused(self):
        code, out, _ = deploy("agent-bare-version.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("cannot tell the add-on of a changed version line", out)

    def test_list_form_in_the_head_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            versions = Path(tmp) / "platform"
            versions.mkdir()
            (versions / "versions.yaml").write_text(
                "addons:\n  - name: cert-manager\n    version: 1.19.0\n",
                encoding="utf-8",
            )
            code, out, _ = run_cli(
                "lint-deploy-diff",
                str(DIFFS / "agent-one-pin.diff"),
                "--opener",
                "agent",
                "--body",
                str(BODY),
                "--head",
                tmp,
            )
        self.assertEqual(code, 1)
        self.assertIn("sequence entries", out)

    def test_hunk_header_with_a_list_item_is_refused(self):
        lines = [
            "diff --git a/platform/versions.yaml b/platform/versions.yaml",
            "@@ -5,2 +5,2 @@ - name: cert-manager",
            "-    version: 1.19.0",
            "+    version: 1.19.1",
        ]
        findings = contract_check.lint_deploy_diff(lines, "agent")
        self.assertTrue(any("sequence entries" in detail for _, detail in findings))

    def test_one_add_on_pin_passes(self):
        self.assertEqual(deploy("agent-one-pin.diff", "agent")[:2], (0, "OK\n"))

    def test_nested_pin_fields_count_as_their_add_on(self):
        self.assertEqual(deploy("agent-nested-pin.diff", "agent")[:2], (0, "OK\n"))

    def test_deeply_nested_key_counts_as_its_top_add_on(self):
        self.assertEqual(deploy("agent-nested-deep-pin.diff", "agent")[:2], (0, "OK\n"))
        self.assertEqual(
            contract_check._pin_of(
                [(0, "cert-manager"), (2, "values")], "replicas", True
            ),
            ("cert-manager", None),
        )

    def test_add_on_with_test_and_prod_leaf_pins_is_refused(self):
        code, out, _ = deploy("agent-leaf-scope-pin.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("add-on cert-manager changes in test and prod at once", out)
        self.assertEqual(
            contract_check._pin_of([(0, "cert-manager")], "prod", True),
            ("cert-manager", "prod"),
        )

    def test_wrapper_key_does_not_hide_two_add_on_pins(self):
        code, out, _ = deploy("agent-wrapped-pins.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("argo-rollouts, cert-manager", out)
        self.assertEqual(
            contract_check._pin_of([(0, "addons")], "cert-manager", True),
            ("cert-manager", None),
        )

    def test_app_release_and_flag_file_in_one_diff_is_refused(self):
        code, out, _ = deploy("app-release-and-flag.diff", "app")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: app shape:", out)
        self.assertIn("separate pull requests", out)

    def test_same_add_on_in_test_and_prod_is_refused(self):
        code, out, _ = deploy("agent-pin-test-and-prod.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("add-on cert-manager changes in test and prod at once", out)

    def test_long_versions_diff_names_the_scope_from_the_hunk_header(self):
        code, out, _ = deploy("agent-long-pin-test-and-prod.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("add-on cert-manager changes in test and prod at once", out)

    def test_long_versions_diff_names_the_scope_from_the_head_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            bare = Path(tmp) / "bare.diff"
            bare.write_text(
                "".join(
                    line + "\n"
                    if not line.startswith("@@")
                    else line.split(" @@")[0] + " @@\n"
                    for line in (DIFFS / "agent-long-pin-test-and-prod.diff")
                    .read_text(encoding="utf-8")
                    .splitlines()
                ),
                encoding="utf-8",
            )
            args = ("lint-deploy-diff", str(bare), "--opener", "agent")
            code, out, _ = run_cli(*args, "--body", str(BODY))
            self.assertEqual(code, 1)
            self.assertIn("cannot tell the scope of add-on cert-manager", out)
            code, out, _ = run_cli(
                *args, "--body", str(BODY), "--head", str(DIFFS / "head-long")
            )
            self.assertEqual(code, 1)
            self.assertIn("add-on cert-manager changes in test and prod at once", out)

    def test_one_scope_of_a_long_versions_diff_passes_with_the_head_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp) / "one.diff"
            text = (DIFFS / "agent-long-pin-test-and-prod.diff").read_text(
                encoding="utf-8"
            )
            one.write_text(text.split("@@ -33,4")[0], encoding="utf-8")
            code, out, _ = run_cli(
                "lint-deploy-diff",
                str(one),
                "--opener",
                "agent",
                "--body",
                str(BODY),
                "--head",
                str(DIFFS / "head-long"),
            )
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

    def test_unreadable_head_versions_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run_cli(
                "lint-deploy-diff",
                str(DIFFS / "agent-long-pin-test-and-prod.diff"),
                "--opener",
                "agent",
                "--body",
                str(BODY),
                "--head",
                tmp,
            )
        self.assertEqual(code, 1)
        self.assertIn("staging order: cannot read platform/versions.yaml", out)

    def test_flat_versions_diff_from_the_first_line_needs_no_head(self):
        self.assertEqual(deploy("agent-one-pin.diff", "agent")[:2], (0, "OK\n"))

    def test_a_changed_section_key_is_not_a_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            section = Path(tmp) / "section.diff"
            section.write_text(
                "diff --git a/platform/versions.yaml b/platform/versions.yaml\n"
                "--- a/platform/versions.yaml\n+++ b/platform/versions.yaml\n"
                "@@ -1,2 +1,2 @@\n-cert-manager:\n+cert-manager:\n   version: 1\n",
                encoding="utf-8",
            )
            code, out, _ = run_cli(
                "lint-deploy-diff",
                str(section),
                "--opener",
                "agent",
                "--body",
                str(BODY),
            )
        self.assertEqual((code, without_components(out)), (0, "OK\n"))

    def test_hunk_body_lines_that_look_like_file_headers_are_not_paths(self):
        lines = [
            "diff --git a/deploy/flags/test.yaml b/deploy/flags/test.yaml",
            "--- a/deploy/flags/test.yaml",
            "+++ b/deploy/flags/test.yaml",
            "@@ -1,2 +1,2 @@",
            "--- a/deploy/prod/x",
            "+++ b/deploy/prod/y",
            " keep",
        ]
        self.assertEqual(contract_check._diff_files(lines), ["deploy/flags/test.yaml"])
        again = [*lines, "diff --git a/b b/b", "--- a/b", "+++ b/b"]
        self.assertEqual(
            contract_check._diff_files(again), ["b", "deploy/flags/test.yaml"]
        )

    def test_plain_flag_diff_without_git_headers_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "plain.diff"
            plain.write_text(
                "--- a/deploy/flags/prod.yaml\n+++ b/deploy/flags/prod.yaml\n"
                "@@ -1 +1 @@\n-x: off\n+x: on\n",
                encoding="utf-8",
            )
            code, out, _ = run_cli(
                "lint-deploy-diff", str(plain), "--opener", "app", "--body", str(BODY)
            )
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: diff format:", out)

    def test_quoted_or_spaced_header_is_refused(self):
        for header in (
            'diff --git "a/deploy/x\\303.yaml" "b/deploy/x\\303.yaml"',
            "diff --git a/deploy/x y.yaml b/deploy/x y.yaml",
        ):
            with tempfile.TemporaryDirectory() as tmp:
                odd = Path(tmp) / "odd.diff"
                odd.write_text(
                    "diff --git a/deploy/chart/release.yaml "
                    "b/deploy/chart/release.yaml\n"
                    f"{header}\n@@ -1 +1 @@\n-a: 1\n+a: 2\n",
                    encoding="utf-8",
                )
                code, out, _ = run_cli(
                    "lint-deploy-diff", str(odd), "--opener", "app", "--body", str(BODY)
                )
            self.assertEqual(code, 1)
            self.assertIn("VIOLATION: diff format: a diff --git header", out)

    def test_library_chart_reference_in_test_and_prod_is_refused(self):
        code, out, _ = deploy("agent-library-test-and-prod.diff", "agent")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: staging order: vilna-service chart reference", out)

    def test_library_chart_reference_in_one_environment_passes(self):
        self.assertEqual(
            deploy("agent-library-test-only.diff", "agent")[:2], (0, "OK\n")
        )

    def test_plain_diff_without_git_headers_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "plain.diff"
            plain.write_text(
                "--- a/deploy/chart/release.yaml\n+++ b/deploy/chart/release.yaml\n"
                "@@\n-a\n+b\n",
                encoding="utf-8",
            )
            code, out, _ = run_cli(
                "lint-deploy-diff", str(plain), "--opener", "agent", "--body", str(BODY)
            )
        self.assertEqual(code, 1)
        self.assertIn("release file is App-owned", out)

    def test_unreadable_diff_or_body_exits_two(self):
        code, _, err = run_cli(
            "lint-deploy-diff",
            str(DIFFS / "none.diff"),
            "--opener",
            "agent",
            "--body",
            str(BODY),
        )
        self.assertEqual((code, "cannot read" in err), (2, True))
        code, _, _ = deploy("agent-values.diff", "agent", DIFFS / "none.txt")
        self.assertEqual(code, 2)

    def test_opener_and_body_are_required(self):
        for arguments in (
            ("lint-deploy-diff", str(DIFFS / "agent-values.diff"), "--body", str(BODY)),
            ("lint-deploy-diff", str(DIFFS / "agent-values.diff"), "--opener", "agent"),
            (
                "lint-deploy-diff",
                str(DIFFS / "agent-values.diff"),
                "--opener",
                "bot",
                "--body",
                str(BODY),
            ),
        ):
            with (
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as raised,
            ):
                run_cli(*arguments)
            self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()


MAKEFILES = PLUGIN / "tests" / "fixtures" / "makefiles"


def lint_make(name: str, *flags: str) -> tuple[int, str, str]:
    return run_cli("lint-makefile", str(MAKEFILES / name), *flags)


class StackTargetTests(unittest.TestCase):
    def test_four_targets_with_help_exit_zero(self):
        self.assertEqual(lint_make("good.mk"), (0, "OK\n", ""))

    def test_missing_target_is_named(self):
        code, out, _ = lint_make("missing-stack-down.mk")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: stack target: missing target stack-down", out)

    def test_missing_help_comment_is_named(self):
        code, out, _ = lint_make("missing-help.mk")
        self.assertEqual(code, 1)
        self.assertIn("stack help: target stack-logs has no ## help comment", out)

    def test_targets_may_come_from_an_include_file(self):
        self.assertEqual(lint_make("isolated.mk")[0], 0)

    def test_help_on_a_later_definition_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Makefile"
            path.write_text(
                "stack-up stack-test:\nstack-up: ## up\nstack-test: ## t\n"
                "stack-logs: ## l\nstack-down: ## d\nX := 1\n",
                encoding="utf-8",
            )
            self.assertEqual(contract_check.lint_makefile(path), [])

    def test_redacted_report_keeps_the_exact_findings(self):
        self.assertEqual(
            lint_make("bad-home-kube.mk", "--credentials"),
            (
                1,
                "VIOLATION: kubeconfig: bad-home-kube.mk:10: ~/.kube/config is not"
                " target/do-sdlc/kubeconfig-local.yaml\n"
                "VIOLATION: credential path: bad-home-kube.mk:10: names a kube,"
                " pulumi, aws or credentials file\n",
                "",
            ),
        )

    def test_unreadable_makefile_exits_two(self):
        code, _, err = lint_make("does-not-exist.mk")
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_stack_checks_ignore_credentials_without_the_flag(self):
        self.assertEqual(lint_make("bad-pulumi-up.mk")[0], 0)


class CredentialLintTests(unittest.TestCase):
    CASES = {
        "bad-home-kube.mk": ("kubeconfig", "credential path"),
        "bad-env-kubeconfig.mk": ("kubeconfig",),
        "bad-prod-context.mk": ("context",),
        "bad-pulumi-credentials.mk": ("credential path",),
        "bad-pulumi-up.mk": ("pulumi",),
    }

    def test_each_forbidden_reference_exits_one_with_file_and_line(self):
        for name, rules_named in self.CASES.items():
            with self.subTest(name):
                code, out, _ = lint_make(name, "--credentials")
                self.assertEqual(code, 1)
                for rule in rules_named:
                    self.assertIn(f"VIOLATION: {rule}: {name}:", out)

    def test_line_number_is_reported(self):
        _, out, _ = lint_make("bad-prod-context.mk", "--credentials")
        self.assertIn("bad-prod-context.mk:10:", out)

    def test_include_file_is_scanned(self):
        code, out, _ = lint_make("bad-include.mk", "--credentials")
        self.assertEqual(code, 1)
        self.assertIn("pulumi: inc/bad.mk:", out)

    def test_recipe_script_is_scanned(self):
        code, out, _ = lint_make("bad-script.mk", "--credentials")
        self.assertEqual(code, 1)
        self.assertIn("context: scripts/leak.sh:2:", out)

    def test_k3d_contexts_and_isolated_kubeconfig_pass(self):
        self.assertEqual(lint_make("isolated.mk", "--credentials"), (0, "OK\n", ""))
        self.assertEqual(lint_make("good.mk", "--credentials")[0], 0)

    def test_comment_lines_are_not_scanned(self):
        findings = contract_check._isolation_findings(
            [(Path("/x/Makefile"), ["# pulumi up", "\t@# KUBECONFIG=/a"])],
            Path("/x"),
        )
        self.assertEqual([rule for rule, _ in findings], ["kubeconfig"])

    def test_a_file_outside_the_root_is_named_by_its_file_name(self):
        findings = contract_check._isolation_findings(
            [(Path("/elsewhere/Makefile"), ["\tpulumi up"])], Path("/x")
        )
        self.assertEqual(findings[0][1][:11], "Makefile:1:")

    def lint_tree(self, files: dict[str, str], credentials: bool = True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve() / "repo"
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.root = root
        return contract_check.lint_makefile(root / "Makefile", credentials)

    def credential_rules(self, findings):
        return sorted(
            rule for rule, _ in findings if rule not in contract_check.STACK_RULES
        )

    def test_names_resolve_against_the_makefile_directory_like_make(self):
        findings = self.lint_tree(
            {
                "Makefile": "include parts/stack.mk\n",
                "parts/stack.mk": "a:\n\t./scripts/leak.sh\n",
                "scripts/leak.sh": "pulumi up\n",
            }
        )
        self.assertIn(
            ("pulumi", "scripts/leak.sh:1: runs pulumi up, destroy or login"), findings
        )

    def test_a_script_named_by_a_script_is_followed(self):
        findings = self.lint_tree(
            {
                "Makefile": "a:\n\tsh run.sh\n",
                "run.sh": "echo hi\nbash ./inner.sh\n",
                "inner.sh": "pulumi destroy\n",
            }
        )
        self.assertEqual(self.credential_rules(findings), ["pulumi"])

    def test_scripts_without_an_extension_are_followed_when_they_exist(self):
        findings = self.lint_tree(
            {"Makefile": "a:\n\t./tool arg $(X)\n", "tool": "pulumi login\n"}
        )
        self.assertEqual(self.credential_rules(findings), ["pulumi"])

    def test_pulumi_with_global_flags_is_found(self):
        for command in (
            "pulumi -s prod up",
            "pulumi --cwd infra up",
            "pulumi -C infra up --yes",
            "@pulumi --stack prod destroy",
            "/usr/bin/pulumi login",
            "cd x && pulumi -s p up",
        ):
            with self.subTest(command):
                findings = self.lint_tree({"Makefile": f"a:\n\t{command}\n"})
                self.assertEqual(self.credential_rules(findings), ["pulumi"])
        for command in ("pulumi preview", "echo up | pulumi stack ls", "helm up"):
            with self.subTest(command):
                findings = self.lint_tree({"Makefile": f"a:\n\t{command}\n"})
                self.assertEqual(self.credential_rules(findings), [])

    def test_includes_that_cannot_be_scanned_are_findings(self):
        findings = self.lint_tree(
            {
                "Makefile": "include ../shared.mk\ninclude $(DIR)/x.mk\n"
                "include /abs/*.mk\n",
                "../shared.mk": "pulumi up\n",
            }
        )
        reasons = [detail for rule, detail in findings if rule == "not scanned"]
        self.assertEqual(
            reasons,
            [
                "../shared.mk is outside the Makefile directory",
                "$(DIR)/x.mk names a variable and was not followed",
                "/abs/*.mk is outside the Makefile directory",
            ],
        )

    def test_glob_includes_expand_inside_the_root(self):
        findings = self.lint_tree(
            {
                "Makefile": "include parts/*.mk\n-include none/*.mk\n",
                "parts/a.mk": "x:\n\tpulumi up\n",
                "parts/b.mk": "y:\n\ttrue\n",
            }
        )
        self.assertEqual(self.credential_rules(findings), ["pulumi"])

    def test_a_glob_that_leaves_the_root_is_a_finding(self):
        findings = self.lint_tree({"Makefile": "include ../*.mk\n", "../o.mk": "x:\n"})
        self.assertEqual(self.credential_rules(findings), ["not scanned"])

    def test_a_script_outside_the_root_is_a_finding_but_other_words_are_not(self):
        findings = self.lint_tree(
            {
                "Makefile": "a:\n\t../out.sh\n\t/bin/sh -c true\n",
                "../out.sh": "pulumi up\n",
            }
        )
        reasons = [detail for rule, detail in findings if rule == "not scanned"]
        self.assertEqual(reasons, ["../out.sh is outside the Makefile directory"])

    def test_missing_and_directory_names_are_skipped(self):
        findings = self.lint_tree(
            {
                "Makefile": "include missing.mk\ninclude sub\na:\n\t./gone.sh\n",
                "sub/x": "y",
            }
        )
        self.assertEqual(self.credential_rules(findings), [])

    def test_a_binary_file_is_scanned_as_text(self):
        self.lint_tree({"Makefile": "a:\n\tbash bad.sh\n"})
        (self.root / "bad.sh").write_bytes(b"\xff\xfe pulumi up")
        findings = contract_check.lint_makefile(self.root / "Makefile", True)
        self.assertEqual(self.credential_rules(findings), ["pulumi"])

    def test_an_unreadable_script_is_a_finding(self):
        self.lint_tree({"Makefile": "a:\n\tbash locked.sh\n", "locked.sh": "x\n"})
        real = contract_check._read_source

        def refuse(path):
            if path.name == "locked.sh":
                return None, "cannot be read (denied)"
            return real(path)

        with unittest.mock.patch.object(contract_check, "_read_source", refuse):
            findings = contract_check.lint_makefile(self.root / "Makefile", True)
        self.assertEqual(self.credential_rules(findings), ["not scanned"])
        self.assertIn(("not scanned", "locked.sh cannot be read (denied)"), findings)

    def test_a_file_over_one_megabyte_is_read_in_part_and_reported(self):
        big = "pulumi up\n" + "x" * contract_check.LINT_BYTES
        findings = self.lint_tree({"Makefile": "a:\n\tbash big.sh\n", "big.sh": big})
        self.assertEqual(self.credential_rules(findings), ["not scanned", "pulumi"])
        self.assertIn(
            ("not scanned", "big.sh is larger than 1 MB and was read in part"), findings
        )

    def test_a_word_that_cannot_be_a_file_name_is_skipped(self):
        word = "x" * 5000
        real = Path.resolve

        def refuse(path, *args, **kwargs):
            # Python 3.14 resolves an over-long name without an error, older
            # versions raise; force the error so every version takes this path.
            if path.name == word:
                raise OSError(errno.ENAMETOOLONG, "File name too long")
            return real(path, *args, **kwargs)

        with unittest.mock.patch.object(Path, "resolve", refuse):
            findings = self.lint_tree({"Makefile": f"a:\n\techo {word}\n"})
        self.assertEqual(self.credential_rules(findings), [])

    def test_unreadable_source_reports_the_error(self):
        with unittest.mock.patch.object(
            Path, "open", side_effect=PermissionError(13, "denied")
        ):
            self.assertEqual(
                contract_check._read_source(Path("/x")),
                (None, "cannot be read (denied)"),
            )

    def test_a_symlinked_makefile_is_linted_through_the_link(self):
        self.lint_tree(
            {
                "Makefile": "",
                "real/Makefile": "a:\n\tkubectl --context prod-main delete ns x\n",
            }
        )
        (self.root / "Makefile").unlink()
        (self.root / "Makefile").symlink_to(self.root / "real" / "Makefile")
        findings = contract_check.lint_makefile(self.root / "Makefile", True)
        self.assertEqual(self.credential_rules(findings), ["context"])

    def test_a_kubeconfig_variable_is_the_isolated_file_at_run_time(self):
        findings = self.lint_tree(
            {
                "Makefile": "a:\n\tKUBECONFIG=$KUBECONFIG kubectl get x\n"
                "\tkubectl --kubeconfig $(KUBECONFIG) get y\n"
                "\tKUBECONFIG=/tmp/p.yaml kubectl get z\n"
            }
        )
        self.assertEqual(self.credential_rules(findings), ["kubeconfig"])

    def test_use_context_is_a_context_finding(self):
        findings = self.lint_tree(
            {"Makefile": "a:\n\tkubectl config use-context prod\n"}
        )
        self.assertEqual(self.credential_rules(findings), ["context"])

    def test_a_posix_assignment_is_not_a_target(self):
        sources = [(Path("/x/Makefile"), ["FOO ::= x", "BAR := y", "stack-up:: ## up"])]
        helped = contract_check._stack_findings(sources)
        self.assertNotIn(("stack target", "missing target stack-up"), helped)
        self.assertIn(("stack target", "missing target stack-test"), helped)
        self.assertIsNone(contract_check._TARGET_RE.match("FOO ::= x"))
        self.assertIsNone(contract_check._TARGET_RE.match("FOO := x"))

    def test_non_recipe_lines_name_no_script(self):
        self.assertEqual(contract_check._script_words("run ./x.sh", recipe=True), [])
        self.assertEqual(
            contract_check._script_words("run ./x.sh", recipe=False), ["run", "x.sh"]
        )
        self.assertEqual(contract_check._include_of("X = include"), [])


def write_temp(text: str | bytes) -> Path:
    handle = tempfile.NamedTemporaryFile(delete=False)
    handle.write(text if isinstance(text, bytes) else text.encode("utf-8"))
    handle.close()
    return Path(handle.name)


class LastLineTests(unittest.TestCase):
    GOOD = '{"command": "stack-up", "status": "ok", "services": ["api"]}'

    def run_last(self, text: str | bytes) -> tuple[int, str, str]:
        path = write_temp(text)
        self.addCleanup(path.unlink)
        return run_cli("check-last-line", str(path))

    def test_a_conforming_last_line_exits_zero(self):
        self.assertEqual(self.run_last("noise\n" + self.GOOD + "\n\n"), (0, "OK\n", ""))

    def test_findings_name_the_rule(self):
        cases = {
            "": "no output line to check",
            "plain text": "the last line is not JSON",
            "[1]": "the last line is not a JSON object",
            "{}": "missing key 'command'",
            '{"command": "stack-up", "status": "ok", "services": [], "x": 1}': (
                "unknown key 'x'"
            ),
            '{"command": "stack-sideways", "status": "ok", "services": []}': (
                "command 'stack-sideways' is not in"
            ),
            '{"command": "stack-up", "status": "maybe", "services": []}': (
                "status 'maybe' is not in"
            ),
            '{"command": "stack-up", "status": "ok", "services": "api"}': (
                "services is not a list of strings"
            ),
            '{"command": "stack-up", "status": "ok", "services": [1]}': (
                "services is not a list of strings"
            ),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                code, out, _ = self.run_last(text)
                self.assertEqual(code, 1)
                self.assertIn(f"VIOLATION: last line: {expected}", out)

    def test_unreadable_file_exits_two(self):
        code, _, err = run_cli("check-last-line", "/does/not/exist")
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        code, _, err = self.run_last(b"\xff\xfe")
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)


SUC = "platform/addons/system-upgrade-controller/plan.yaml"


def plan_diff(old: str, new: str, concurrency: int = 1, path: str = SUC) -> list[str]:
    """Return a diff that moves the ``version`` of a Plan and sets its concurrency."""
    return [
        f"diff --git a/{path} b/{path}",
        f"--- a/{path}",
        f"+++ b/{path}",
        "@@ -1,5 +1,5 @@",
        " kind: Plan",
        " spec:",
        f"   concurrency: {concurrency}",
        f"-  version: {old}",
        f"+  version: {new}",
    ]


class PlatformKindTests(unittest.TestCase):
    def run_diff(self, lines: list[str], *extra: str) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            diff = Path(tmp) / "pr.diff"
            diff.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return run_cli(
                "lint-deploy-diff",
                str(diff),
                "--opener",
                "agent",
                "--body",
                str(BODY),
                *extra,
            )

    def test_two_add_on_pins_fail_with_both_pins_named(self):
        code, out, _ = deploy("agent-two-pins.diff", "agent")
        self.assertEqual(code, 1)
        self.assertRegex(out, r"VIOLATION: staging order: more than one add-on pin")

    def test_docs_only_diff_prints_no_component_and_exits_zero(self):
        lines = ["diff --git a/docs/a.md b/docs/a.md", "@@ -1 +1 @@", "-a", "+b"]
        self.assertEqual(self.run_diff(lines, "--catalog")[:2], (0, "OK\n"))

    def test_changed_file_is_classified_by_component_and_kind(self):
        code, out, _ = self.run_diff(plan_diff("v1.30.1", "v1.31.0"), "--catalog")
        self.assertEqual(code, 0)
        self.assertIn(f"COMPONENT: C-07 kinds=Plan files={SUC}\n", out)
        self.assertTrue(out.endswith("OK\n"))

    def test_component_without_kinds_prints_a_dash(self):
        lines = ["diff --git a/platform/versions.yaml b/platform/versions.yaml"]
        code, out, _ = self.run_diff(lines, "--catalog", str(CATALOG))
        self.assertEqual(code, 0)
        self.assertIn("COMPONENT: C-17 kinds=", out)

    def test_unowned_file_is_a_finding(self):
        lines = [
            "diff --git a/mystery/x.bin b/mystery/x.bin",
            "@@ -1 +1 @@",
            "-a",
            "+b",
        ]
        code, out, _ = self.run_diff(lines, "--catalog")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: unowned: mystery/x.bin: no catalog component", out)

    def test_unreadable_catalog_exits_two(self):
        lines = ["diff --git a/docs/a.md b/docs/a.md"]
        code, _, err = self.run_diff(lines, "--catalog", "/nonexistent/catalog.yml")
        self.assertEqual(code, 2)
        self.assertIn("cannot read the catalog", err)

    def test_without_catalog_nothing_is_classified(self):
        lines = [
            "diff --git a/mystery/x.bin b/mystery/x.bin",
            "@@ -1 +1 @@",
            "-a",
            "+b",
        ]
        self.assertEqual(self.run_diff(lines)[:2], (0, "OK\n"))

    def findings(self, lines: list[str], head: str | None = None) -> list:
        return contract_check.lint_deploy_diff(lines, "agent", head)

    def plans(self, lines: list[str], head: str) -> list:
        sections = contract_check._hunk_sections(lines)
        return contract_check._plan_findings(sections, head)

    def test_one_minor_with_concurrency_one_passes(self):
        self.assertEqual(self.findings(plan_diff("v1.30.1+k3s1", "v1.31.0+k3s1")), [])

    def test_patch_move_and_rollback_pass(self):
        self.assertEqual(self.findings(plan_diff("v1.31.0", "v1.31.4")), [])
        self.assertEqual(self.findings(plan_diff("v1.31.0", "v1.30.9")), [])

    def test_skipped_minor_names_the_field_and_both_values(self):
        found = self.findings(plan_diff("v1.29.4", "v1.31.0"))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][0], "upgrade plan")
        self.assertIn(
            "version v1.29.4 to v1.31.0 moves more than one minor", found[0][1]
        )

    def test_platform_diff_is_classified_without_the_catalog_flag(self):
        code, out, _ = run_cli(
            "lint-deploy-diff",
            str(DIFFS / "agent-one-pin.diff"),
            "--opener",
            "agent",
            "--body",
            str(BODY),
        )
        self.assertEqual(code, 0)
        self.assertIn("COMPONENT: C-17", out)

    def test_downgrade_of_several_minors_is_refused(self):
        found = self.findings(plan_diff("v1.32.4+k3s1", "v1.29.1+k3s1"))
        self.assertEqual(len(found), 1)
        self.assertIn("v1.32.4+k3s1 to v1.29.1+k3s1", found[0][1])

    def test_major_change_is_refused(self):
        self.assertEqual(len(self.findings(plan_diff("v1.31.0", "v2.0.0"))), 1)

    def test_concurrency_above_one_names_the_value_and_the_limit(self):
        found = self.findings(plan_diff("v1.30.1", "v1.31.0", concurrency=2))
        self.assertEqual(len(found), 1)
        self.assertIn("concurrency 2 is above the limit 1", found[0][1])

    def test_new_plan_without_a_previous_pin_is_not_compared(self):
        lines = plan_diff("v1.30.1", "v1.31.0")
        del lines[-2]
        self.assertEqual(self.findings(lines), [])

    def test_non_plan_yaml_and_non_yaml_files_are_ignored(self):
        other = plan_diff("v1.0.0", "v3.0.0", 5, "deploy/values-test.yaml")
        other[4] = " kind: ConfigMap"
        self.assertEqual(self.findings(other), [])
        self.assertEqual(
            self.findings(plan_diff("v1.0.0", "v3.0.0", 5, "notes/plan.txt")), []
        )

    def test_headerless_hunk_lines_are_not_read(self):
        lines = ["@@ -1 +1 @@", " kind: Plan", "+  concurrency: 9"]
        self.assertEqual(self.findings(lines), [])

    def test_head_file_supplies_the_whole_plan(self):
        lines = plan_diff("v1.30.1", "v1.31.0")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / SUC
            target.parent.mkdir(parents=True)
            target.write_text(
                "kind: Plan\nspec:\n  concurrency: 3\n  version: v1.31.0\n",
                encoding="utf-8",
            )
            found = self.plans(lines, tmp)
        self.assertEqual(len(found), 1)
        self.assertIn("concurrency 3", found[0][1])

    def test_unreadable_head_file_falls_back_to_the_hunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            found = self.plans(plan_diff("v1.30.1", "v1.31.0", 2), tmp)
        self.assertEqual(len(found), 1)

    def test_concurrency_outside_the_plan_spec_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / SUC
            target.parent.mkdir(parents=True)
            target.write_text(
                "kind: Plan\n# note\nspec:\n  # pinned\n  concurrency: 1\n"
                "  version: v1.31.0\nstatus:\n  concurrency: 7\n---\n"
                "kind: ConfigMap\nspec:\n  concurrency: 9\n---\n"
                "kind: Plan\nspec:\n  concurrency: 4\n",
                encoding="utf-8",
            )
            found = self.plans(plan_diff("v1.30.1", "v1.31.0"), tmp)
        self.assertEqual(len(found), 1)
        self.assertIn("concurrency 4", found[0][1])

    def test_versions_are_paired_inside_one_document(self):
        lines = [
            f"diff --git a/{SUC} b/{SUC}",
            f"--- a/{SUC}",
            f"+++ b/{SUC}",
            "@@ -1,3 +1,8 @@",
            " kind: Plan",
            "+---",
            "+kind: Plan",
            "+spec:",
            "+  version: v1.31.0",
            " ---",
            " kind: Plan",
            " spec:",
            "-  version: v1.29.0",
            "+  version: v1.30.0",
        ]
        self.assertEqual(self.findings(lines), [])

    def test_plan_cli_run_fails_with_exit_one(self):
        code, out, _ = self.run_diff(plan_diff("v1.29.0", "v1.31.0"))
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: upgrade plan:", out)
