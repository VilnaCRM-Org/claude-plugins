"""Statements of the skill cloudflare-edge (Story 8.39, FR-44, FR-49, FR-51, FR-55).

This module is a needed addition of wave W21: the story lists only the SKILL.md in its
Files list, and the statement rows that its criteria assign to
``test_skill_apply_rules.py`` live in this file with the size bound of the skill.
"""

from __future__ import annotations

import pathlib
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parent.parent
SKILL = PLUGIN / "skills" / "cloudflare-edge" / "SKILL.md"
BOUND = 23_000


def read() -> str:
    return " ".join(SKILL.read_text(encoding="utf-8").split())


class CloudflareEdgeTests(unittest.TestCase):
    def test_file_is_within_its_bound_and_starts_with_the_profile_keys(self) -> None:
        raw = SKILL.read_text(encoding="utf-8")
        self.assertLessEqual(len(raw.encode("utf-8")), BOUND)
        first_h2 = next(ln for ln in raw.splitlines() if ln.startswith("## "))
        self.assertEqual(first_h2, "## Profile keys consumed")

    def test_description_follows_the_trigger_pattern(self) -> None:
        head = SKILL.read_text(encoding="utf-8").split("---")[1]
        for needle in ("Use when", "(C-10, C-11, C-12, C-13)", "NOT for", "(use "):
            self.assertIn(needle, head)

    def test_states_the_rule_of_each_component(self) -> None:
        text = read()
        for needle in (
            "the agent writes the DNS records and cache rules as code",
            "the Tunnel is the only ingress (org ADR-43 over ADR-5, kept for the edge",
            "the host-level admin tunnel is the only operator route",
            "policies are code, reusable, default-deny",
            "carry a bucket lock",
            "a token is scoped to one bucket and purpose per cluster",
        ):
            self.assertIn(needle, text)

    def test_the_mcp_server_reads_and_never_writes(self) -> None:
        text = read()
        self.assertIn(
            "The Cloudflare MCP server reads the account and never writes it", text
        )
        self.assertIn("read class only (GET)", text)

    def test_skip_path_and_human_steps_are_documented(self) -> None:
        text = read()
        self.assertIn("Skip path:", text)
        self.assertIn("ends in a pull request plus the human step", text)

    def test_the_adapted_sources_are_recorded_with_commit_and_licence(self) -> None:
        text = read()
        self.assertEqual(text.count("Verdict: ADAPT (FR-84)"), 2)
        self.assertIn(
            "commit a1a43d22585ad23bc4e51dc45dd70be030315939, licence Apache-2.0", text
        )
        self.assertIn("commit 973a156dcf5b67e4647ddbeeb52656ab6ab73652", text)

    def test_no_line_is_longer_than_400_characters(self) -> None:
        for number, line in enumerate(SKILL.read_text("utf-8").splitlines(), 1):
            with self.subTest(line=number):
                self.assertLessEqual(len(line), 400)


if __name__ == "__main__":
    unittest.main()
