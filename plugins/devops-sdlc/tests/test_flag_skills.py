"""Statements of the skills progressive-delivery and feature-flags (Story 4.3)."""

import pathlib
import re
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parent.parent
SKILLS = PLUGIN / "skills"


def read(name):
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


class ProgressiveDeliveryTests(unittest.TestCase):
    def test_states_the_path_templates_rollback_and_kill_switch(self):
        text = read("progressive-delivery")
        for needle in (
            "GitOps pull request",
            "canary",
            "`error-rate`",
            "`latency-p95`",
            "`restarts`",
            "minimum-traffic",
            "aborts the Rollout",
            "pauses the Rollout",
            "flag-kill.yml",
        ):
            self.assertIn(needle, text)

    def test_states_the_infrastructure_staging_rule(self):
        text = read("progressive-delivery")
        for needle in (
            "Argo CD, Argo Rollouts, the policy-controller, the edge controller",
            "cert-manager, Sealed Secrets, the observability charts, the flag service",
            "`platform/versions.yaml`",
            "one per pull request",
            "reaches prod only in a later pull request",
            "`vilna-service`",
            "one consumer service first",
            "`infra-rehearsal` or `infra-main`",
            "never by an agent",
        ):
            self.assertIn(needle, text)


class FeatureFlagsTests(unittest.TestCase):
    def test_states_the_flag_rules(self):
        text = read("feature-flags")
        for needle in (
            "created disabled in every environment",
            "^[a-z][a-z0-9-]*\\.[a-z][a-z0-9-]*$",
            "fails closed",
            "OpenFeature",
            "soak",
            "guardrails",
            "0%",
            "one flag service instance per environment",
            "scoped key",
            "`202`",
            "`gates`",
            "blockers",
        ):
            self.assertIn(needle, text)

    def test_states_the_offline_checker_the_kill_and_the_experiment(self):
        text = read("feature-flags")
        for needle in (
            "`flag_files.py`",
            "vmalert",
            "`flag-kill.yml`",
            "org GitHub App",
            "never dispatches",
            "`50-ab`",
            "control and a treatment variant",
            "tracking key",
        ):
            self.assertIn(needle, text)


class ForbiddenKeyTests(unittest.TestCase):
    def test_forbidden_keys_occur_only_on_prohibition_lines(self):
        pattern = re.compile(r"ignoreWarnings|skipChecklist")
        found = 0
        for path in SKILLS.glob("*/SKILL.md"):
            for line in path.read_text(encoding="utf-8").splitlines():
                if pattern.search(line):
                    found += 1
                    self.assertRegex(line, r"\b[Nn]ever\b|\b[Nn]o\b|\bnot\b", path.name)
        self.assertGreater(found, 0)


if __name__ == "__main__":
    unittest.main()
