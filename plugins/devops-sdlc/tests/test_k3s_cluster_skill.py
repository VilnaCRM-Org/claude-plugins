"""Statements of the ``k3s-cluster`` skill (Story 8.37).

Needed addition of wave W21, like the hosting statement table: the skill story lists
only its ``SKILL.md``, and the phrases that its criteria assign to
``test_skill_apply_rules.py`` live here so that a table of phrases does not grow that
module.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "k3s-cluster" / "SKILL.md"

STATEMENTS = (
    "the policy `drop`",
    "WireGuard peer set",
    "G7-host",
    "three servers with embedded etcd",
    "`host_check.py flags` enforces secrets encryption on",
    "R5-cluster",
    "`node-loss`",
    "one node in the second region, the same k3s pin as the main cluster",
    "edge replica counts are read from the chart values and are not stated here",
    "`destroy-and-recreate`",
    "The agent applies nothing on a hosted target.",
)
NUMBERS = ("replicas: ", "replicaCount", "replica count of")
WORDS = r"(?:\d+|one|two|three|four|five|six|single|double|a pair of)"
COUNT_STATEMENTS = (
    rf"\b{WORDS}\s+(?:\w+\s+){{0,2}}replicas?\b",
    rf"\breplicas?\b[^.;]{{0,40}}\b(?:is|are|of|at|to|=|:)\s+{WORDS}\b",
)


def read() -> str:
    return " ".join(SKILL.read_text(encoding="utf-8").split())


class K3sClusterSkillTests(unittest.TestCase):
    def test_the_skill_keeps_its_statements(self) -> None:
        text = read()
        for needle in STATEMENTS:
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

    def test_edge_replica_numbers_are_read_from_chart_values(self) -> None:
        text = read()
        for needle in NUMBERS:
            with self.subTest(needle=needle):
                self.assertNotIn(needle, text)

    def test_no_replica_count_is_stated_in_prose(self) -> None:
        text = read().lower()
        for pattern in COUNT_STATEMENTS:
            with self.subTest(pattern=pattern):
                self.assertIsNone(re.search(pattern, text))

    def test_the_count_patterns_catch_natural_language_counts(self) -> None:
        for sentence in (
            "edge components use three replicas",
            "edge components have 3 replicas",
            "a pair of replicas runs",
            "the replica count is two",
            "replicas: 2",
        ):
            with self.subTest(sentence=sentence):
                self.assertTrue(
                    any(re.search(p, sentence) for p in COUNT_STATEMENTS), sentence
                )

    def test_no_prose_line_is_longer_than_400_characters(self) -> None:
        for number, line in enumerate(SKILL.read_text("utf-8").splitlines(), 1):
            with self.subTest(line=number):
                self.assertLessEqual(len(line), 400)


if __name__ == "__main__":
    unittest.main()
