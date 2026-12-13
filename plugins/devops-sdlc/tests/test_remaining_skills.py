"""Statement tests of the four adapted skills (Story 5.3, FR-6, FR-15, FR-34, FR-35)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def skill(name: str) -> str:
    return " ".join((SKILLS / name / "SKILL.md").read_text().split())


class CostOptimizationTests(unittest.TestCase):
    def test_cap_vat_and_resource_values(self):
        text = skill("cost-optimization")
        for needle in (
            "125 USD a month",
            "20% VAT",
            "cost_check.py",
            "Requests, limits and replica counts",
            "grow rule",
            "`not run`, never `PASSED`",
        ):
            self.assertIn(needle, text)


class EnvironmentLifecycleTests(unittest.TestCase):
    def test_local_onboarding_and_ephemeral_namespaces(self):
        text = skill("environment-lifecycle")
        for needle in (
            "k3d",
            "Tilt",
            "Onboarding a service to the platform repository",
            "`qa-<run>`",
            "vilna.io/qa-run=<run>",
            "never creates or deletes anything on a hosted cluster",
        ):
            self.assertIn(needle, text)


class EvidenceAndCoverageTests(unittest.TestCase):
    def test_row_families_and_honesty_rules(self):
        text = skill("evidence-and-coverage")
        raw = (SKILLS / "evidence-and-coverage" / "SKILL.md").read_text()
        families = re.findall(r"^\| `([a-z-]+)` \|", raw, re.M)
        self.assertEqual(len(families), len(set(families)), "a family row is repeated")
        self.assertEqual(
            set(families),
            {
                "chart-change",
                "rollout-and-flag",
                "migration",
                "contract-change",
                "platform-addon",
                "hosting-change",
                "observability-change",
                "incident-handling",
                "local-environment",
                "cost-check",
            },
        )
        for needle in (
            "`observed`",
            "`simulated`",
            "`blocked`",
            "only observed rows count toward the rate",
            "A zero denominator is undefined, not 100%",
            "externally_verified: false",
        ):
            self.assertIn(needle, text)


class PlanningTests(unittest.TestCase):
    def test_scale_selection_and_artifacts(self):
        text = skill("bmad-autonomous-planning")
        for needle in (
            "scale_select.py",
            "scale-decision.json",
            "bundle-check",
            "rollout-plan.md",
            "flag-plan.md",
            "migration-plan.md",
            "contract-table.md",
        ):
            self.assertIn(needle, text)

    def test_constraints_rule_order_and_bound(self):
        text = (SKILLS / "bmad-autonomous-planning" / "SKILL.md").read_text()
        self.assertIn("at most 4,500 characters", text)
        commit = text.index("Commit convention:")
        verification = text.index("Story verification rule:")
        self.assertLess(commit, verification)
        self.assertIn(
            "starts with the commit convention, then the story verification", text
        )


if __name__ == "__main__":
    unittest.main()
