"""Statements of the skill messaging-and-cache (Story 8.44, FR-50, FR-59, FR-70).

This module is a needed addition of wave W20: the story lists only the SKILL.md in its
Files list, and the statement rows that its criteria assign to
``test_skill_apply_rules.py`` live in this file with the size bound of the skill.
"""

from __future__ import annotations

import pathlib
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parent.parent
SKILL = PLUGIN / "skills" / "messaging-and-cache" / "SKILL.md"
BOUND = 12_500


def read() -> str:
    return " ".join(SKILL.read_text(encoding="utf-8").split())


class MessagingAndCacheTests(unittest.TestCase):
    def test_file_is_within_its_bound_and_starts_with_the_profile_keys(self) -> None:
        raw = SKILL.read_text(encoding="utf-8")
        self.assertLessEqual(len(raw.encode("utf-8")), BOUND)
        first_h2 = next(ln for ln in raw.splitlines() if ln.startswith("## "))
        self.assertEqual(first_h2, "## Profile keys consumed")

    def test_description_follows_the_trigger_pattern(self) -> None:
        head = SKILL.read_text(encoding="utf-8").split("---")[1]
        for needle in ("Use when", "(C-32, C-33)", "NOT for", "(use "):
            self.assertIn(needle, head)

    def test_states_the_kafka_and_valkey_rules(self) -> None:
        text = read()
        for needle in (
            "three Kafka brokers in KRaft combined mode",
            "min ISR 2 (org ADR-45 over ADR-6)",
            "`kafka-provision` Job",
            "`valkey` runs standalone with Sentinel",
            "`valkey-history` runs as a one-shard cluster with a scripted promotion",
            "a replica in production (the 2026-12-12 decision over org ADR-7)",
        ):
            self.assertIn(needle, text)

    def test_a_backup_request_is_answered_with_accepted_loss(self) -> None:
        text = read()
        self.assertIn("Accepted loss is the rule for the cache", text)
        self.assertIn("no backup change is opened", text)

    def test_skip_path_and_human_steps_are_documented(self) -> None:
        text = read()
        self.assertIn("Skip path:", text)
        self.assertIn("ends in a pull request plus the human step", text)


if __name__ == "__main__":
    unittest.main()
