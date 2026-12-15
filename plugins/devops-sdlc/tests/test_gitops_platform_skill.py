"""Statements of the skill gitops-platform (Story 8.40, FR-45, FR-56).

This module is a needed addition of wave W21: the story lists only the SKILL.md files in
its Files list, and the statement rows that its criteria assign to
``test_skill_apply_rules.py`` live in this file with the size bound of the skill.
"""

from __future__ import annotations

import pathlib
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parent.parent
SKILL = PLUGIN / "skills" / "gitops-platform" / "SKILL.md"
BOUND = 14_000


def read() -> str:
    return " ".join(SKILL.read_text(encoding="utf-8").split())


class GitopsPlatformTests(unittest.TestCase):
    def test_file_is_within_its_bound_and_starts_with_the_profile_keys(self) -> None:
        raw = SKILL.read_text(encoding="utf-8")
        self.assertLessEqual(len(raw.encode("utf-8")), BOUND)
        first_h2 = next(ln for ln in raw.splitlines() if ln.startswith("## "))
        self.assertEqual(first_h2, "## Profile keys consumed")

    def test_description_follows_the_trigger_pattern(self) -> None:
        head = SKILL.read_text(encoding="utf-8").split("---")[1]
        for needle in ("Use when", "(C-16, C-17)", "NOT for", "(use "):
            self.assertIn(needle, head)

    def test_states_the_argo_cd_and_umbrella_chart_rules(self) -> None:
        text = read()
        for needle in (
            "Argo CD runs in core mode with no UI, no Dex and no API server",
            "AppProject",
            "app-of-apps",
            "ApplicationSet",
            "is the one pin file, one add-on pin changes in each pull request",
            "the rehearsal cluster takes a pin before prod",
            "R5 is selected by the pin key",
            "An OCI chart pin carries a digest, or the PreSync digest check is on",
        ):
            self.assertIn(needle, text)

    def test_neither_component_has_an_open_spike(self) -> None:
        self.assertIn(
            "Neither component of this skill has an `after_spike` entry", read()
        )

    def test_skip_path_and_human_steps_are_documented(self) -> None:
        text = read()
        self.assertIn("Skip path:", text)
        self.assertIn("ends in a pull request plus the human step", text)
        self.assertIn("never applies, never seals, never merges", text)

    def test_no_line_is_longer_than_400_characters(self) -> None:
        for number, line in enumerate(SKILL.read_text("utf-8").splitlines(), 1):
            with self.subTest(line=number):
                self.assertLessEqual(len(line), 400)


if __name__ == "__main__":
    unittest.main()
