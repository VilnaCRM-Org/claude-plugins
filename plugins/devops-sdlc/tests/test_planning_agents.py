"""Story 5.8: planner, implementer, QA tester and retained fixers (FR-22, FR-23)."""

from __future__ import annotations

import pathlib
import re
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
AGENTS = PLUGIN / "agents"
MODELS = {
    "platform-planner": "sonnet",
    "platform-implementer": "sonnet",
    "k8s-qa-tester": "opus",
    "ci-fixer": "sonnet",
    "pr-comment-resolver": "sonnet",
}


def parse(name: str) -> tuple[dict[str, str], str]:
    text = (AGENTS / f"{name}.md").read_text(encoding="utf-8")
    head, body = text.split("\n---\n", 1)
    meta = dict(line.split(": ", 1) for line in head.splitlines()[1:] if ": " in line)
    return meta, body


class PlanningAgentTests(unittest.TestCase):
    def test_model_and_identity_per_agent(self):
        for name, model in MODELS.items():
            meta, body = parse(name)
            self.assertEqual(meta["name"], name)
            self.assertEqual(meta["model"], model)
            self.assertTrue(body.lstrip().startswith(f"# {name}"))

    def test_descriptions_are_one_sentence_starting_use_when(self):
        for name in MODELS:
            description = parse(name)[0]["description"].strip('"')
            self.assertTrue(description.startswith("Use when "), name)
            self.assertEqual(description.count(". "), 0, name)
            self.assertTrue(description.endswith("."), name)

    def test_the_description_names_the_role(self):
        roles = {
            "platform-planner": "platform planner role",
            "k8s-qa-tester": "QA tester role",
            "platform-implementer": "platform implementer role",
            "ci-fixer": "CI fixer role",
            "pr-comment-resolver": "PR comment resolver role",
        }
        for name, role in roles.items():
            self.assertIn(role, parse(name)[0]["description"], name)

    def test_the_qa_tester_cannot_write(self):
        tools = parse("k8s-qa-tester")[0]["tools"].split(", ")
        self.assertNotIn("Write", tools)
        self.assertNotIn("Edit", tools)

    def test_the_implementer_rules(self):
        body = parse("platform-implementer")[1]
        self.assertIn("Implement approved stories only", body)
        self.assertIn("Never commit", body)
        self.assertIn("only through the `make.*` targets", body)

    def test_the_planner_produces_the_platform_artifacts(self):
        body = " ".join(parse("platform-planner")[1].split())
        for needle in (
            "rollout plan",
            "flag plan",
            "migration plan",
            "N/N-1 contract table",
            "shadow e2e step",
            "`models.plan`",
            "`quick-flow`, `bmad-method` or `enterprise`",
        ):
            self.assertIn(needle, body)

    def test_the_fixers_keep_their_contracts_and_read_the_new_keys(self):
        for name in ("ci-fixer", "pr-comment-resolver"):
            body = parse(name)[1]
            self.assertIn("MAX_ITERATIONS=5", body)
            self.assertIn("`make.*`", body)
            self.assertIsNotNone(re.search(r"^## Iteration discipline$", body, re.M))


class ReviewerRowOwnershipTests(unittest.TestCase):
    """The staging and principle rows have one raiser per file class (FR-78)."""

    def _flat(self, name: str) -> str:
        text = (PLUGIN / "agents" / f"{name}.md").read_text(encoding="utf-8")
        return " ".join(text.split())

    def test_each_reviewer_names_its_file_classes_and_the_other_one(self) -> None:
        quality = self._flat("k8s-quality-reviewer")
        rollout = self._flat("rollout-safety-reviewer")
        for text in (quality, rollout):
            self.assertNotIn("is not raised twice", text)
            self.assertIn("one raiser per file class", text)
        self.assertIn("you are the fallback owner", quality)
        for needle in ("hosting-layer", "add-on pin", "static-site"):
            self.assertIn(needle, quality)
            self.assertIn(needle, rollout)
        self.assertIn("outside the flag, rollout and migration files", quality)
        self.assertIn(
            "you raise them only for flag, rollout and migration files", rollout
        )
        self.assertIn("the quality reviewer is the fallback owner", rollout)

    def test_reviewers_name_the_hash_verified_helper_form(self):
        for name in (
            "security-reviewer",
            "rollout-safety-reviewer",
            "k8s-quality-reviewer",
            "platform-planner",
        ):
            body = " ".join(parse(name)[1].split())
            self.assertIn(
                '"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/<module>.py"', body
            )
            self.assertIn("never as a bare `python3`", body)


REVIEWERS = {
    "security-reviewer": ("SEC-n", ("RBAC", "NetworkPolicy", "Pod Security")),
    "k8s-quality-reviewer": (
        "CQ-n",
        ("PodDisruptionBudget", "digest-pinned", "maxUnavailable"),
    ),
    "rollout-safety-reviewer": ("RS-n", ("defaults off", "expand", "N/N-1")),
}


class ReviewerContractTests(unittest.TestCase):
    """Story 5.7 AC1-AC5 for the three reviewers."""

    def test_model_tools_ids_and_blocking_flag(self) -> None:
        for name, (ident, _) in REVIEWERS.items():
            meta, body = parse(name)
            flat = " ".join(body.split())
            tools = meta["tools"].split(", ")
            self.assertEqual(meta["model"], "opus", name)
            self.assertNotIn("Write", tools, name)
            self.assertNotIn("Edit", tools, name)
            self.assertIn(ident, flat, name)
            self.assertIn("`blocking` flag", flat, name)

    def test_lens_terms(self) -> None:
        for name, (_, terms) in REVIEWERS.items():
            flat = " ".join(parse(name)[1].split())
            for term in terms:
                self.assertIn(term, flat, f"{name}: {term}")

    def test_staging_and_principle_rows_in_both_owners(self) -> None:
        for name in ("k8s-quality-reviewer", "rollout-safety-reviewer"):
            flat = " ".join(parse(name)[1].split())
            self.assertIn("Infrastructure staging rule (blocking)", flat, name)
            self.assertIn("(FR-28)", flat, name)
            self.assertIn("Owner principles (FR-40)", flat, name)
            self.assertIn("shadow e2e step", flat, name)


if __name__ == "__main__":
    unittest.main()
