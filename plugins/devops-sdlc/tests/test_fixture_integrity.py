"""The good fixtures are internally consistent: they hold what their consumers need."""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

TESTS = Path(__file__).resolve().parent
PLUGIN = TESTS.parent
FIXTURES = TESTS / "fixtures"
sys.path.insert(0, str(PLUGIN / "scripts"))
import flag_files  # noqa: E402
import state_comment  # noqa: E402

CHART_SETS = {
    "good": ("test", FIXTURES / "charts" / "good"),
    "local": ("local", FIXTURES / "charts" / "render" / "good" / "local"),
    "test": ("test", FIXTURES / "charts" / "render" / "good" / "test"),
    "prod": ("prod", FIXTURES / "charts" / "render" / "good" / "prod"),
}


def _docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text("utf-8")) if d]


def _selectors(query: str) -> list[str]:
    """The label matcher body of every vector selector of a query."""
    found: list[str] = []
    quote, start, escaped = "", -1, False
    for index, char in enumerate(query):
        if quote:
            if escaped:
                escaped = False
            elif char == "\\" and quote != "`":
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'`":
            quote = char
        elif char == "{" and start < 0:
            start = index + 1
        elif char == "}" and start >= 0:
            found.append(query[start:index])
            start = -1
    return found


def _env_matcher(env: str) -> str:
    return rf'(?:^|,)\s*env="{re.escape(env)}"\s*(?:,|$)'


class ChartFixtureTests(unittest.TestCase):
    def test_service_monitor_port_names_a_service_port(self):
        for label, (_, base) in CHART_SETS.items():
            with self.subTest(label):
                docs = _docs(base / "companions.yaml") + _docs(base / "rollout.yaml")
                monitor = next(d for d in docs if d["kind"] == "ServiceMonitor")
                service = next(d for d in docs if d["kind"] == "Service")
                wanted = {e["port"] for e in monitor["spec"]["endpoints"]}
                named = {p.get("name") for p in service["spec"]["ports"]}
                self.assertTrue(wanted, "the ServiceMonitor has no endpoint")
                self.assertTrue(wanted <= named)

    def test_every_analysis_query_is_scoped_to_the_environment(self):
        for label, (env, base) in CHART_SETS.items():
            with self.subTest(label):
                for doc in _docs(base / "analysis.yaml"):
                    for metric in doc["spec"]["metrics"]:
                        query = metric["provider"]["prometheus"]["query"]
                        self.assertTrue(_selectors(query), "no vector selector")
                        for selector in _selectors(query):
                            self.assertRegex(selector, _env_matcher(env))

    def test_the_environment_scope_check_rejects_an_unscoped_selector(self):
        scoped = 'a{service="x",env="test"}'
        mixed = scoped + ' / b{service="x"}'
        self.assertEqual(len(_selectors(mixed)), 2)
        self.assertTrue(
            all(re.search(_env_matcher("test"), s) for s in _selectors(scoped))
        )
        self.assertFalse(
            all(re.search(_env_matcher("test"), s) for s in _selectors(mixed))
        )
        self.assertEqual(_selectors("up"), [])
        quantified = 'a{path=~"x{2,3}",env="test"} + b{env="test",tag=\'y}\'}'
        self.assertEqual(
            _selectors(quantified),
            ['path=~"x{2,3}",env="test"', "env=\"test\",tag='y}'"],
        )
        self.assertEqual(_selectors('a{v="q\\"}",env="t"}'), ['v="q\\"}",env="t"'])
        self.assertEqual(_selectors("a{`}`}"), ["`}`"])

    def test_network_policy_is_default_deny_with_explicit_allows(self):
        for label, (_, base) in CHART_SETS.items():
            with self.subTest(label):
                policy = next(
                    d
                    for d in _docs(base / "companions.yaml")
                    if d["kind"] == "NetworkPolicy"
                )
                spec = policy["spec"]
                self.assertEqual(set(spec["policyTypes"]), {"Ingress", "Egress"})
                self.assertTrue(spec["ingress"])
                self.assertTrue(spec["egress"])
                for rule in spec["ingress"]:
                    self.assertTrue(rule.get("from"), "an ingress rule has no peer")
                for rule in spec["egress"]:
                    self.assertTrue(rule.get("to"), "an egress rule has no peer")
                ports = [
                    p["port"] for rule in spec["egress"] for p in rule.get("ports", [])
                ]
                self.assertIn(53, ports)


class K3dFixtureTests(unittest.TestCase):
    def test_smoke_template_reads_the_recording_rule_the_fixture_defines(self):
        template = (FIXTURES / "k3d" / "templates" / "error-rate.yaml").read_text(
            "utf-8"
        )
        rule = "service:http_error_ratio:rate5m"
        self.assertIn(
            rule + '{service="{{args.service}}",env="{{args.env}}"}', template
        )
        self.assertNotIn("status=~", template)
        config = next(
            d
            for d in _docs(FIXTURES / "k3d" / "prometheus.yaml")
            if d["kind"] == "ConfigMap"
        )["data"]
        self.assertIn("rule_files", yaml.safe_load(config["prometheus.yml"]))
        rules = yaml.safe_load(config["rules.yml"])
        records = [r["record"] for g in rules["groups"] for r in g["rules"]]
        self.assertIn(rule, records)


class DiffFixtureTests(unittest.TestCase):
    def test_hunk_header_counts_match_the_body(self):
        for name in (
            "agent-two-pins.diff",
            "agent-nested-pin.diff",
            "agent-list-one-bump.diff",
        ):
            path = FIXTURES / "diffs" / name
            with self.subTest(path.name):
                lines = path.read_text("utf-8").splitlines()
                at = next(i for i, line in enumerate(lines) if line.startswith("@@"))
                head = re.match(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", lines[at])
                body = lines[at + 1 :]
                old = sum(1 for x in body if x[:1] in (" ", "-"))
                new = sum(1 for x in body if x[:1] in (" ", "+"))
                self.assertEqual((int(head[1] or 1), int(head[2] or 1)), (old, new))


class MakefileFixtureTests(unittest.TestCase):
    def test_up_script_is_executable(self):
        script = FIXTURES / "makefiles" / "scripts" / "up.sh"
        self.assertTrue(os.access(script, os.X_OK))


class BundleFixtureTests(unittest.TestCase):
    def test_enterprise_scale_decision_is_a_complete_decision(self):
        import json

        raw = json.loads(
            (FIXTURES / "bundles" / "enterprise" / "scale-decision.json").read_text(
                "utf-8"
            )
        )
        parsed = state_comment._scale(raw)
        self.assertEqual(parsed["scale"], "enterprise")
        self.assertTrue(parsed["reason"].startswith("enterprise: S1 "))


class FlagFixtureTests(unittest.TestCase):
    def test_ab_fixtures_pass_the_ladder_gate(self):
        flags = FIXTURES / "flags"
        with tempfile.TemporaryDirectory() as tmp:
            body = Path(tmp) / "body.md"
            body.write_text("Soak note: qa cohort held for a day.\n", encoding="utf-8")
            for env in ("test", "prod"):
                with self.subTest(env):
                    code = flag_files.main(
                        [
                            "ladder",
                            "--base",
                            str(flags / "ladder" / "ab-prev.yaml"),
                            "--head",
                            str(flags / f"{env}.yaml"),
                            "--flag",
                            "user.checkout-copy",
                            "--rules",
                            str(flags / "ladder" / "rules.yml"),
                            "--pr-body",
                            str(body),
                        ]
                    )
                    self.assertEqual(code, 0)

    def test_rules_queries_carry_the_env_placeholder(self):
        rules = yaml.safe_load(
            (FIXTURES / "flags" / "ladder" / "rules.yml").read_text("utf-8")
        )
        for entry in rules["rollout"]["business_guardrails"]:
            self.assertIn("{env}", entry["query"])


if __name__ == "__main__":
    unittest.main()
