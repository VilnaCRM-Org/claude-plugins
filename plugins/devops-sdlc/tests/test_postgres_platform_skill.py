"""Statements of the skill postgres-platform (Story 8.43, FR-59, FR-64, FR-66).

This module is a needed addition of wave W20: the story lists only the SKILL.md in its
Files list, and the statement rows that its criteria assign to
``test_skill_apply_rules.py`` live in this file with the size bound of the skill.
"""

from __future__ import annotations

import pathlib
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parent.parent
SKILL = PLUGIN / "skills" / "postgres-platform" / "SKILL.md"
BOUND = 18_000


def read() -> str:
    return " ".join(SKILL.read_text(encoding="utf-8").split())


class PostgresPlatformTests(unittest.TestCase):
    def test_file_is_within_its_bound_and_starts_with_the_profile_keys(self) -> None:
        raw = SKILL.read_text(encoding="utf-8")
        self.assertLessEqual(len(raw.encode("utf-8")), BOUND)
        first_h2 = next(ln for ln in raw.splitlines() if ln.startswith("## "))
        self.assertEqual(first_h2, "## Profile keys consumed")

    def test_description_follows_the_trigger_pattern(self) -> None:
        head = SKILL.read_text(encoding="utf-8").split("---")[1]
        self.assertIn("Use when", head)
        self.assertIn("(C-29, C-30, C-31)", head)
        self.assertIn("NOT for", head)
        self.assertIn("(use ", head)

    def test_states_the_cluster_pooler_and_backup_rules(self) -> None:
        text = read()
        for needle in (
            "the cluster `pg` runs three instances in production",
            "one synchronous standby",
            "the R6 failover proof passes with a synchronous standby promoted",
            "the kind Pooler passes",
            "transaction mode for the two PHP services",
            "the pgbackrest plugin archives the write-ahead log continuously to r2",
            "point-in-time recovery reaches 14 days in production and 3 in test",
            "the drill `pitr-restore` is a human step at P1",
            "weekly CronJob record from P3",
            "5 minutes",
        ):
            self.assertIn(needle.lower(), text.lower())

    def test_backup_plugin_is_the_e31_entry_and_state_home_is_s39_4(self) -> None:
        text = read()
        self.assertIn("`after_spike` component (E31", text)
        self.assertIn("file name that starts with `E31`", text)
        self.assertIn("The state home is the S39.4 spike", text)
        self.assertIn("ends `ESCALATED`", text)

    def test_capability_gate_documents_its_skip_path(self) -> None:
        text = read()
        self.assertIn("## Capability-gated proofs", text)
        self.assertIn("`not run (capability absent)`", text)
        self.assertIn("`not run (drill evidence missing)`", text)

    def test_no_step_tells_the_agent_to_apply(self) -> None:
        text = read()
        for needle in (
            "The agent never applies, never seals, never merges and never dispatches",
            "ends in a pull request plus the human step",
        ):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
