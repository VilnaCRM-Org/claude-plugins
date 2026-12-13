"""Statements of the Epic 8 hosting skills, one table (Stories 8.27, 8.36, 8.41, 8.42).

Each row names a skill and the phrases that its text must keep: the pin rule and the
cost cap of C-01, the undecided-choice escalation, the human-dispatched kill path of
C-24, the Perses kinds of C-27 and the file-read numbers of C-23. The skills of Stories
8.43 and 8.44 keep their own files because their statements are longer.

These three test modules (this one, ``test_messaging_and_cache_skill.py`` and
``test_postgres_platform_skill.py``) are needed additions of wave W20: each skill story
lists only its ``SKILL.md`` in its Files list, and the statement rows that its criteria
assign to ``test_skill_apply_rules.py`` live here so that a table of phrases does not
grow that module past what one reader can hold.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"

STATEMENTS: dict[str, tuple[str, ...]] = {
    "contabo-hosting": (
        "A pin is read from `platform/versions.yaml` through `pin_versions.py`",
        "A size change passes the cost cap",
        "`cost_check.py money --profile FILE`",
        "an `after_spike` entry",
        "ends `ESCALATED`, names the spike and names the maintainer as owner",
        "The agent applies nothing on a hosted target.",
        "Verdict: ADAPT (FR-84)",
        "Bodies read at commit 973a156dcf5b67e4647ddbeeb52656ab6ab73652",
    ),
    "observability-stack": (
        "C-27 is skipped as `not applicable (phase)`",
        "Perses, PersesDashboard and PersesDatasource stay in the G2 perses family",
        "Verdict: ADAPT (FR-84)",
        "Bodies read at commit b179e2e86f3c701823050b9b82ca006cafc0afa7",
    ),
    "alert-path": (
        "The kill path is human-dispatchable",
        "it never dispatches",
        "Never run `gh workflow run` and never dispatch `flag-kill.yml`",
        "Verdict: ADAPT (FR-84)",
        "Bodies read at commit 8fb72a527961f05e708f53d2a0500709e12d7970",
    ),
    "feature-flags": (
        "`P0-flag-relay`",
        "ends `ESCALATED`",
        "the poll interval set in that file",
        "`flag-relay-alerts.yml` sets",
        "Verdict: ADAPT (FR-84)",
        "Bodies read at commit 9785703996cf8fb9f78f80c7d78c0ac51fa1e75e",
    ),
    "infrastructure-best-practices": ("contract/best-practices.yml",),
}


SOURCE_SKILLS = (
    "contabo-hosting",
    "observability-stack",
    "alert-path",
    "feature-flags",
)


DURATION = re.compile(
    r"\b\d+(?:\.\d+)?[\s-]*(?:ms|s|sec|secs|seconds?|min|mins|minutes?|h|hrs?|hours?"
    r"|d|days?)\b",
    re.I,
)


def read(skill: str) -> str:
    return " ".join((SKILLS / skill / "SKILL.md").read_text(encoding="utf-8").split())


class HostingSkillStatementTests(unittest.TestCase):
    def test_every_skill_keeps_its_statements(self) -> None:
        for skill, needles in STATEMENTS.items():
            text = read(skill)
            for needle in needles:
                with self.subTest(skill=skill, needle=needle):
                    self.assertIn(needle, text)

    def test_each_adapted_source_record_holds_one_verdict_and_a_pinned_commit(
        self,
    ) -> None:
        for skill in SOURCE_SKILLS:
            text = read(skill)
            with self.subTest(skill=skill):
                self.assertEqual(text.count("Verdict:"), 1)
                for stale in ("was not read", "not readable", "REFERENCE (FR-84)"):
                    self.assertNotIn(stale, text)
                self.assertRegex(text, r"Bodies read at commit [0-9a-f]{40}")

    def test_numbers_of_the_relay_are_read_from_a_file_and_not_written(self) -> None:
        raw = (SKILLS / "feature-flags" / "SKILL.md").read_text(encoding="utf-8")
        start = raw.index("## Flag relay")
        end = raw.find("\n## ", start + 1)
        section = raw[start : end if end != -1 else len(raw)]
        durations = DURATION.findall(section)
        self.assertEqual(durations, [], f"hardcoded duration in the relay: {durations}")

    def test_the_duration_check_catches_a_new_literal(self) -> None:
        for text in ("every 30 seconds", "poll 5 minutes", "a 2-hour window", "10s"):
            with self.subTest(text=text):
                self.assertTrue(DURATION.search(text))
        self.assertIsNone(DURATION.search("the interval that the values file sets"))

    def test_no_prose_line_is_longer_than_400_characters(self) -> None:
        for skill in STATEMENTS:
            path = SKILLS / skill / "SKILL.md"
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                with self.subTest(skill=skill, line=number):
                    self.assertLessEqual(len(line), 400)


if __name__ == "__main__":
    unittest.main()
