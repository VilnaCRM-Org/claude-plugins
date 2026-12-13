"""Statements of the ``cluster-operations`` skill (Story 8.38).

Needed addition of wave W22, like the k3s-cluster statement table: the skill story lists
only its ``SKILL.md``, and the phrases that its criteria assign to
``test_skill_apply_rules.py`` live here so that a table of phrases does not grow that
module.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SKILL = (
    Path(__file__).resolve().parents[1] / "skills" / "cluster-operations" / "SKILL.md"
)

STATEMENTS = (
    "system-upgrade-controller `Plan` objects, one minor at a time",
    "Rehearsal cluster first, main later",
    "from the previous pin by one minor at most",
    "with a snapshot before the upgrade",
    "Operating-system upgrade gap (DA-6)",
    "`docs/org-plan-findings.md`",
    "Never propose unattended-upgrade, reboot automation or a node-level patch job.",
    "to the R2 bucket `backups-etcd`",
    "the cluster-reset restore is a human step",
    "`etcd-restore`",
    "node loss",
    "the grow rule fires",
    "capacity telemetry reports",
    "resource quota",
    "priority classes",
    "The agent applies nothing on a hosted target.",
)
NUMBERS = ("replicas: ", "replicaCount", "replica count of")
WORDS = "zero|one|two|three|four|five|six|seven|eight|nine|ten|a single|single"
REPLICA_COUNT = re.compile(
    rf"\b(?:\d+|{WORDS})\s+(?:\w+\s+)?replicas?\b"
    rf"|\breplicas?\s*(?:[:=]|of|to|at)\s*(?:\d+|{WORDS})\b",
    re.I,
)


def read() -> str:
    return " ".join(SKILL.read_text(encoding="utf-8").split())


class ClusterOperationsSkillTests(unittest.TestCase):
    def test_the_skill_keeps_its_statements(self) -> None:
        text = read()
        for needle in STATEMENTS:
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

    def test_no_replica_number_is_stated(self) -> None:
        text = read()
        for needle in NUMBERS:
            with self.subTest(needle=needle):
                self.assertNotIn(needle, text)
        self.assertEqual(REPLICA_COUNT.findall(text), [])

    def test_the_replica_pattern_catches_numeric_and_word_quantities(self) -> None:
        for sample in ("2 replicas", "replicas = 2", "three replicas", "replicas: 3"):
            with self.subTest(sample=sample):
                self.assertTrue(REPLICA_COUNT.search(sample))
        self.assertIsNone(REPLICA_COUNT.search("the replica count comes from values"))

    def test_the_skill_stays_within_its_byte_bound(self) -> None:
        self.assertLessEqual(len(SKILL.read_bytes()), 22_000)

    def test_no_prose_line_is_longer_than_400_characters(self) -> None:
        for number, line in enumerate(SKILL.read_text("utf-8").splitlines(), 1):
            with self.subTest(line=number):
                self.assertLessEqual(len(line), 400)


if __name__ == "__main__":
    unittest.main()
